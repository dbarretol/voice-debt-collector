"""El agente dentro de una AgentSession real, en texto y con un LLM simulado."""

from datetime import date

import pytest
from livekit.agents import AgentSession

import main
from src.agent import CobranzaAgent
from src.prompt import build_system_prompt
from src.providers.factory import get_providers
from tests.fake_llm import FakeLLM, Reply

GREETING = Reply(text="Hola, ¿me indica los últimos 4 dígitos de su DNI?")


async def start(agent_session: AgentSession, agent: CobranzaAgent) -> None:
    """Inicia la sesión y espera a que termine el saludo de on_enter."""
    await agent_session.start(agent)
    if agent_session.current_speech:
        await agent_session.current_speech.wait_for_playout()


async def test_agent_greets_and_exposes_its_tools(session, config):
    fake = FakeLLM(GREETING)
    async with AgentSession(llm=fake, userdata=session) as agent_session:
        await start(agent_session, CobranzaAgent(session, config))

        assert [m.text_content for m in agent_session.history.messages()] == [GREETING.text]
    assert fake.tool_names[0] == {
        "verify_identity",
        "get_debt_info",
        "calculate_discount",
        "register_payment_plan",
        "schedule_callback",
        "escalate_to_human",
    }


async def test_conversation_reaches_a_saved_agreement(session, config, query):
    day = date.today().isoformat()
    fake = FakeLLM(
        GREETING,
        Reply(tool="verify_identity", args={"dni_digits": "4821"}),
        Reply(tool="get_debt_info"),
        Reply(text="Su deuda es de 850 soles."),
        Reply(
            tool="register_payment_plan",
            args={
                "tipo_plan": "3_cuotas",
                "monto_cuota": 283.33,
                "num_cuotas": 3,
                "fecha_primer_pago": day,
            },
        ),
        Reply(text="Acuerdo registrado."),
    )
    async with AgentSession(llm=fake, userdata=session) as agent_session:
        await start(agent_session, CobranzaAgent(session, config))

        result = await agent_session.run(user_input="Es el 4821")
        result.expect.contains_function_call(name="verify_identity")
        result.expect.contains_function_call(name="get_debt_info")
        assert session.identity_verified

        result = await agent_session.run(user_input="Acepto 3 cuotas desde hoy")
        result.expect.contains_function_call(name="register_payment_plan")

    assert query("SELECT tipo_plan, num_cuotas, fecha_primer_pago FROM acuerdos") == [
        ("3_cuotas", 3, day)
    ]


@pytest.mark.xfail(
    reason="El saludo menciona la deuda antes de verificar la identidad",
    raises=AssertionError,
    strict=True,
)
async def test_greeting_instructions_do_not_mention_debt(session, config, monkeypatch):
    instructions = []
    monkeypatch.setattr(
        AgentSession,
        "generate_reply",
        lambda self, **kwargs: instructions.append(kwargs["instructions"]),
    )
    async with AgentSession(llm=FakeLLM(), userdata=session) as agent_session:
        await agent_session.start(CobranzaAgent(session, config))
    if not instructions:
        pytest.fail("El agente no pidió generar el saludo")
    assert "una deuda" not in instructions[0]


@pytest.mark.xfail(
    reason="La fecha del prompt no está en formato ISO", raises=AssertionError, strict=True
)
def test_prompt_includes_current_date_in_iso(session):
    assert date.today().isoformat() in build_system_prompt(session)


@pytest.mark.parametrize(
    ("auth", "needed", "other"),
    [
        ("api_key", "GOOGLE_API_KEY", "GOOGLE_CLOUD_PROJECT"),
        ("vertex", "GOOGLE_CLOUD_PROJECT", "GOOGLE_API_KEY"),
    ],
)
def test_startup_only_requires_variables_of_the_chosen_mode(
    config, monkeypatch, auth, needed, other
):
    config["google"]["llm"]["auth"] = auth
    providers = get_providers(config)
    for name in [*main.REQUIRED_ENV_VARS, needed]:
        monkeypatch.setenv(name, "valor")
    monkeypatch.delenv(other, raising=False)
    assert main.validate_env_vars(providers) is True

    monkeypatch.delenv(needed)
    assert main.validate_env_vars(providers) is False

    monkeypatch.setenv(needed, "valor")
    monkeypatch.delenv("LIVEKIT_URL")
    assert main.validate_env_vars(providers) is False
