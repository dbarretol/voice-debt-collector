"""Qué dice el agente cuando el LLM corta una respuesta o no contesta."""

from datetime import date

from livekit.agents import AgentSession, APIStatusError

from src.agent import ASK_TO_REPEAT, CUT_APOLOGY, FALLBACK_GREETING, CobranzaAgent
from tests.fake_llm import FakeLLM, Reply

GREETING = Reply(text="Hola.")


def failure() -> APIStatusError:
    return APIStatusError("saturado", status_code=503, retryable=False)


async def talk(session, config, *replies: Reply, user_input: str | None = "Hola"):
    """Inicia la sesión, envía un turno y devuelve el LLM y lo que dijo el agente."""
    fake = FakeLLM(*replies)
    async with AgentSession(llm=fake, userdata=session) as agent_session:
        await agent_session.start(CobranzaAgent(session, config))
        if agent_session.current_speech:
            await agent_session.current_speech.wait_for_playout()
        if user_input:
            await agent_session.run(user_input=user_input)
        said = [m.text_content for m in agent_session.history.messages() if m.role == "assistant"]
    return fake, said


async def test_cut_answer_is_resumed_in_the_same_turn(session, config):
    fake, said = await talk(
        session,
        config,
        GREETING,
        Reply(text="Su saldo es de 8", error=failure()),
        Reply(text="Su saldo es de 850 soles."),
    )
    assert said[-1] == f"Su saldo es de 8{CUT_APOLOGY}Su saldo es de 850 soles."
    resumed = [m.text_content for m in fake.requests[-1].messages() if m.role == "assistant"]
    assert "Su saldo es de 8" in resumed[-1]


async def test_resuming_stops_after_two_attempts(session, config):
    cut = [Reply(text="Su saldo", error=failure()) for _ in range(3)]
    fake, said = await talk(session, config, GREETING, *cut)
    assert len(fake.requests) == 4
    assert said[-1].endswith(ASK_TO_REPEAT)


async def test_no_answer_uses_a_fixed_sentence(session, config):
    _, said = await talk(session, config, GREETING, Reply(error=failure()))
    assert said[-1].strip() == ASK_TO_REPEAT


async def test_failed_greeting_uses_a_fixed_one_without_mentioning_debt(session, config):
    _, said = await talk(session, config, Reply(error=failure()), user_input=None)
    assert said == [FALLBACK_GREETING]
    assert "deuda" not in FALLBACK_GREETING


async def test_cut_after_a_tool_call_does_not_repeat_it(session, config, query):
    session.identity_verified = True
    plan = {
        "tipo_plan": "3_cuotas",
        "monto_cuota": 283.33,
        "num_cuotas": 3,
        "fecha_primer_pago": date.today().isoformat(),
    }
    fake, said = await talk(
        session,
        config,
        GREETING,
        Reply(tool="register_payment_plan", args=plan, error=failure()),
        Reply(text="Acuerdo registrado."),
    )
    assert query("SELECT COUNT(*) FROM acuerdos") == [(1,)]
    assert said[-1] == "Acuerdo registrado."
    assert len(fake.requests) == 3
