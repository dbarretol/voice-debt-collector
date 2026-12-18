"""El agente dentro de una AgentSession real, en texto y con un LLM simulado."""

import asyncio
from datetime import date, datetime, timedelta

import pytest
from livekit.agents import AgentSession

import main
from src.agent import (
    CLOSING_FAREWELL,
    ESCALATION_FAREWELL,
    UNVERIFIED_FAREWELL,
    CobranzaAgent,
    build_greeting,
)
from src.dates import DIAS, MESES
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
        "propose_payment_plan",
        "confirm_payment_plan",
        "cancel_payment_plan",
        "schedule_callback",
        "escalate_to_human",
        "end_call",
    }


PLAN = {
    "tipo_plan": "3_cuotas",
    "monto_cuota": 283.33,
    "num_cuotas": 3,
    "fecha_primer_pago": date.today().isoformat(),
}


async def test_conversation_reaches_a_saved_agreement(session, config, query):
    day = date.today().isoformat()
    fake = FakeLLM(
        Reply(tool="verify_identity", args={"dni_digits": "4821"}),
        Reply(text="Su deuda es de 850 soles."),
        Reply(tool="propose_payment_plan", args=PLAN),
        Reply(text="Serían 3 cuotas de 283,33 soles desde hoy. ¿Lo confirma?"),
        Reply(tool="confirm_payment_plan"),
        Reply(text="Acuerdo registrado."),
    )
    async with AgentSession(llm=fake, userdata=session) as agent_session:
        await start(agent_session, CobranzaAgent(session, config))

        result = await agent_session.run(user_input="Es el 4821")
        result.expect.contains_function_call(name="verify_identity")
        assert session.identity_verified
        # La deuda vino con la verificación: 2 peticiones tras el DNI, no 3.
        assert len(fake.tool_names) == 2

        result = await agent_session.run(user_input="Acepto 3 cuotas desde hoy")
        result.expect.contains_function_call(name="propose_payment_plan")
        assert query("SELECT * FROM acuerdos") == []

        result = await agent_session.run(user_input="Sí, lo confirmo")
        result.expect.contains_function_call(name="confirm_payment_plan")

    assert query("SELECT tipo_plan, num_cuotas, fecha_primer_pago FROM acuerdos") == [
        ("3_cuotas", 3, day)
    ]


async def test_agreement_is_not_saved_without_the_debtor_answer(session, config, query):
    session.identity_verified = True
    fake = FakeLLM(
        Reply(tool="propose_payment_plan", args=PLAN),
        Reply(tool="confirm_payment_plan"),
        Reply(text="¿Confirma el acuerdo?"),
    )
    async with AgentSession(llm=fake, userdata=session) as agent_session:
        await start(agent_session, CobranzaAgent(session, config))
        result = await agent_session.run(user_input="Quiero 3 cuotas desde hoy")
        result.expect.contains_function_call_output(is_error=False)
    assert query("SELECT * FROM acuerdos") == []
    assert session.pending_plan is not None


@pytest.mark.parametrize("heard", ["Serían 3 cuotas de 283.33 soles, la primera el", ""])
async def test_interrupted_summary_is_repeated_before_saving(session, config, query, heard):
    """En F4 el deudor dijo «Confirmo» a mitad del resumen y el acuerdo quedó registrado."""
    session.identity_verified = True
    fake = FakeLLM(
        Reply(tool="propose_payment_plan", args=PLAN),
        Reply(text="Serían 3 cuotas de 283.33 soles, la primera el lunes. ¿Lo confirma?"),
        Reply(tool="confirm_payment_plan"),
        Reply(tool="confirm_payment_plan"),
        Reply(text="Acuerdo registrado."),
    )
    async with AgentSession(llm=fake, userdata=session) as agent_session:
        agent = CobranzaAgent(session, config)
        await start(agent_session, agent)
        await agent_session.run(user_input="Quiero 3 cuotas desde hoy")

        # Lo que deja LiveKit al interrumpir: solo lo que se oyó, o nada.
        chat_ctx = agent.chat_ctx.copy()
        summary = chat_ctx.items[-1]
        if heard:
            summary.content, summary.interrupted = [heard], True
        else:
            chat_ctx.items.remove(summary)
        await agent.update_chat_ctx(chat_ctx)

        await agent_session.run(user_input="Confirmo")
        if agent_session.current_speech:
            assert not agent_session.current_speech.allow_interruptions
            await agent_session.current_speech.wait_for_playout()
        assert query("SELECT * FROM acuerdos") == []
        assert session.pending_plan is not None
        repeated = agent.chat_ctx.messages()[-1].text_content
        assert "3 cuotas de 283.33 soles cada una" in repeated
        assert repeated.endswith("¿Lo confirma?")
        # La repetición es una frase fija: no gasta otra petición.
        assert len(fake.requests) == 3

        await agent_session.run(user_input="Sí, confirmo")
    assert len(query("SELECT * FROM acuerdos")) == 1


async def talk_until_hang_up(session, config, *replies: Reply, user_input: str):
    """Conversa hasta que el agente cuelga. Devuelve el LLM, lo que dijo y si se cerró."""
    fake = FakeLLM(*replies)
    closed = []
    async with AgentSession(llm=fake, userdata=session) as agent_session:
        agent_session.on("close", closed.append)
        await start(agent_session, CobranzaAgent(session, config))
        await agent_session.run(user_input=user_input)
        if agent_session.current_speech:
            await agent_session.current_speech.wait_for_playout()
        said = [m.text_content for m in agent_session.history.messages() if m.role == "assistant"]
        for _ in range(50):
            if closed:
                break
            await asyncio.sleep(0.01)
    return fake, said, bool(closed)


async def test_escalation_says_goodbye_and_ends_the_call(session, config, query):
    session.identity_verified = True
    fake, said, closed = await talk_until_hang_up(
        session,
        config,
        Reply(tool="escalate_to_human", args={"motivo": "Menciona a su abogado"}),
        user_input="Voy a hablar con mi abogado",
    )
    assert said[-1] == ESCALATION_FAREWELL
    assert len(fake.requests) == 1
    assert closed
    assert query("SELECT motivo FROM derivaciones") == [("Menciona a su abogado",)]


async def test_escalation_after_failed_verification_says_why(session, config):
    session.identity_attempts = 3
    _, said, closed = await talk_until_hang_up(
        session,
        config,
        Reply(tool="escalate_to_human", args={"motivo": "Verificación fallida"}),
        user_input="1111",
    )
    assert said[-1] == UNVERIFIED_FAREWELL
    assert said[-1].startswith("No pude verificar su identidad.")
    assert "deuda" not in said[-1].lower()
    assert closed


async def test_end_call_says_goodbye_and_ends_the_call(session, config, query):
    session.identity_verified = True
    fake, said, closed = await talk_until_hang_up(
        session, config, Reply(tool="end_call"), user_input="No, nada más. Gracias."
    )
    assert said[-1] == CLOSING_FAREWELL
    assert len(fake.requests) == 1
    assert closed
    assert session.call_ended
    assert query("SELECT * FROM derivaciones") == []


async def test_greeting_cannot_be_interrupted(session, config):
    async with AgentSession(llm=FakeLLM(), userdata=session) as agent_session:
        await agent_session.start(CobranzaAgent(session, config))
        greeting = agent_session.current_speech
        assert greeting is not None
        assert not greeting.allow_interruptions
        await greeting.wait_for_playout()


def test_prompt_asks_before_hanging_up(session, config):
    prompt = build_system_prompt(session, config["business"])
    assert "pregunta si necesita algo más" in prompt
    assert "invoca `end_call`" in prompt


def test_prompt_includes_current_date_in_iso(session, config):
    prompt = build_system_prompt(session, config["business"])
    assert date.today().isoformat() in prompt
    for english in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"):
        assert english not in prompt


def test_prompt_has_a_calendar_with_weekday_names(session, config):
    """El LLM dijo «sábado 27» de un domingo: el día de la semana lo lee del calendario."""
    prompt = build_system_prompt(session, config["business"])
    for offset in (1, 7, 15):
        day = date.today() + timedelta(days=offset)
        weekday = DIAS[day.weekday()]
        assert f"{weekday} {day.day} de {MESES[day.month - 1]} ({day.isoformat()})" in prompt
    after = (date.today() + timedelta(days=16)).isoformat()
    assert after not in prompt


def test_prompt_takes_the_debt_from_the_verification(session, config):
    prompt = build_system_prompt(session, config["business"])
    assert "ya trae la deuda" in prompt
    assert "INMEDIATAMENTE `get_debt_info`" not in prompt
    assert "`pago_total_con_descuento_maximo`" in prompt


def test_prompt_gives_the_promise_limit_from_config(session, config):
    config["business"]["promise_max_days"] = 10
    prompt = build_system_prompt(session, config["business"])
    assert "como máximo en 10 días" in prompt
    assert (date.today() + timedelta(days=10)).isoformat() in prompt
    assert "Nunca elijas tú la fecha" in prompt


def test_prompt_gives_the_discount_deadline_from_config(session, config):
    config["business"]["discount_payment_max_days"] = 5
    prompt = build_system_prompt(session, config["business"])
    assert "si paga como máximo en 5 días" in prompt
    assert (date.today() + timedelta(days=5)).isoformat() in prompt


def test_prompt_explains_corrected_amounts_and_hides_the_reason(session, config):
    prompt = build_system_prompt(session, config["business"])
    assert "`monto_corregido`" in prompt
    assert "responde su pregunta y no propongas nada todavía" in prompt
    assert "no tienen intereses ni recargos" in prompt
    assert "no menciones el motivo de la llamada" in prompt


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


def test_release_console_audio_closes_microphone_and_speaker(monkeypatch):
    """Al terminar en la consola se apagan el micrófono y el altavoz de LiveKit."""
    from livekit.agents.cli.cli import AgentsConsole

    calls = []

    class FakeConsole:
        def set_microphone_enabled(self, enable):
            calls.append(("microphone", enable))

        def set_speaker_enabled(self, enable):
            calls.append(("speaker", enable))

    monkeypatch.setattr(AgentsConsole, "_instance", FakeConsole())
    main.release_console_audio()
    assert calls == [("microphone", False), ("speaker", False)]
