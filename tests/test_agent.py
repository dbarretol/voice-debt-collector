"""El agente dentro de una AgentSession real, en texto y con un LLM simulado."""

from datetime import date, datetime

import pytest
from livekit.agents import AgentSession

import main
from src.agent import CobranzaAgent, build_greeting
from src.prompt import build_system_prompt
from src.providers.factory import get_providers
from tests.fake_llm import FakeLLM, Reply



async def start(agent_session: AgentSession, agent: CobranzaAgent) -> None:
    """Inicia la sesión y espera a que termine el saludo de on_enter."""
    await agent_session.start(agent)
    if agent_session.current_speech:
        await agent_session.current_speech.wait_for_playout()


async def test_agent_greets_without_the_llm(session, config):
    fake = FakeLLM()
    async with AgentSession(llm=fake, userdata=session) as agent_session:
        await start(agent_session, CobranzaAgent(session, config))

        said = [m.text_content for m in agent_session.history.messages()]
    assert said == [build_greeting("Carlos Mendoza")]
    assert fake.requests == []


@pytest.mark.parametrize(
    ("hour", "expected"), [(9, "Buenos días"), (12, "Buenas tardes"), (19, "Buenas noches")]
)
def test_greeting_depends_on_the_time_and_hides_the_reason(hour, expected):
    greeting = build_greeting("Carlos Mendoza", datetime(2026, 12, 16, hour))
    assert greeting.startswith(f"{expected}, Carlos Mendoza.")
    assert "asistente virtual de AnonyBank" in greeting
    assert "DNI" in greeting
    for word in ("deuda", "pago", "monto", "pendiente", "cuenta"):
        assert word not in greeting.lower()


async def test_agent_exposes_its_tools(session, config):
    fake = FakeLLM(Reply(text="¿Me repite los dígitos?"))
    async with AgentSession(llm=fake, userdata=session) as agent_session:
        await start(agent_session, CobranzaAgent(session, config))
        await agent_session.run(user_input="Hola")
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


def test_prompt_includes_current_date_in_iso(session):
    prompt = build_system_prompt(session)
    assert date.today().isoformat() in prompt
    for english in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"):
        assert english not in prompt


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
