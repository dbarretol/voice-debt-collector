"""Traducción de errores y conteo de peticiones, sin credenciales ni red."""

import logging

import pytest
from google.auth.exceptions import DefaultCredentialsError
from google.genai.errors import ClientError, ServerError
from livekit.agents import AgentSession, APIConnectionError, APIError, APIStatusError

from src.agent import CobranzaAgent
from src.diagnostics import LLMMonitor, check, check_all, explain_error, original_error
from src.providers.google import GoogleLLM, GoogleSTT, GoogleTTS
from src.providers.livekit import LiveKitSTT, LiveKitTTS
from tests.fake_llm import FakeLLM, Reply


def provider(config, auth: str) -> GoogleLLM:
    config["google"]["llm"]["auth"] = auth
    return GoogleLLM(config)


def wrapped(original: Exception) -> Exception:
    """Envuelve el error como lo hace el plugin de LiveKit."""
    if isinstance(original, (ClientError, ServerError)):
        error = APIStatusError("gemini llm: client error", status_code=original.code)
    else:
        error = APIConnectionError("gemini llm: error generating content")
    error.__cause__ = original
    return error


def google_error(code: int, status: str, reason: str = "") -> Exception:
    kind = ServerError if code >= 500 else ClientError
    details = [{"reason": reason}] if reason else []
    return kind(code, {"error": {"code": code, "status": status, "details": details}})


@pytest.mark.parametrize(
    ("auth", "original", "cause", "action"),
    [
        ("vertex", DefaultCredentialsError("x"), "credenciales ADC", "application-default login"),
        (
            "api_key",
            google_error(400, "INVALID_ARGUMENT", "API_KEY_INVALID"),
            "rechaza la API key",
            "GOOGLE_API_KEY",
        ),
        (
            "vertex",
            google_error(403, "PERMISSION_DENIED", "BILLING_DISABLED"),
            "facturación",
            "billing",
        ),
        (
            "vertex",
            google_error(403, "PERMISSION_DENIED", "SERVICE_DISABLED"),
            "aiplatform.googleapis.com no está habilitada",
            "gcloud services enable",
        ),
        (
            "vertex",
            google_error(403, "PERMISSION_DENIED", "CONSUMER_INVALID"),
            "no existe",
            "GOOGLE_CLOUD_PROJECT",
        ),
        ("vertex", google_error(403, "PERMISSION_DENIED"), "permiso", "Vertex AI User"),
        ("vertex", google_error(404, "NOT_FOUND"), "ubicación global", "location"),
        ("api_key", google_error(404, "NOT_FOUND"), "no existe", "api_key.model"),
        ("api_key", google_error(429, "RESOURCE_EXHAUSTED"), "límite de uso", "auth: vertex"),
        ("vertex", google_error(429, "RESOURCE_EXHAUSTED"), "cuota de Vertex", "cuotas"),
        ("api_key", google_error(503, "UNAVAILABLE"), "saturado", "reintentar"),
    ],
)
def test_each_error_gives_its_cause_and_action(config, auth, original, cause, action):
    problem = explain_error(wrapped(original), provider(config, auth))
    assert cause in problem.cause
    assert action in problem.action


def test_unknown_error_keeps_the_original_message(config):
    problem = explain_error(RuntimeError("algo raro"), provider(config, "vertex"))
    assert "algo raro" in problem.cause


@pytest.mark.parametrize(
    ("auth", "name"), [("api_key", "GOOGLE_API_KEY"), ("vertex", "GOOGLE_CLOUD_PROJECT")]
)
async def test_check_reports_the_missing_variable(config, monkeypatch, auth, name):
    monkeypatch.delenv(name, raising=False)
    problem = await check(provider(config, auth))
    assert name in problem.cause


async def test_check_explains_an_unsupported_thinking_level(config, monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "clave-demo")
    config["google"]["llm"]["api_key"]["model"] = "gemini-2.5-flash"
    problem = await check(provider(config, "api_key"))
    assert "thinking_level" in problem.cause


async def test_check_reports_success_and_failure(config, monkeypatch):
    chosen = provider(config, "api_key")
    monkeypatch.setenv("GOOGLE_API_KEY", "clave-demo")
    monkeypatch.setattr(chosen, "create", lambda: FakeLLM(Reply(text="hola")))
    assert await check(chosen) is None

    failure = wrapped(google_error(429, "RESOURCE_EXHAUSTED"))
    monkeypatch.setattr(chosen, "create", lambda: FakeLLM(Reply(error=failure)))
    assert "límite de uso" in (await check(chosen)).cause


async def test_monitor_counts_requests_and_explains_errors(session, config, caplog):
    failure = wrapped(google_error(404, "NOT_FOUND"))
    fake = FakeLLM(Reply(text="Hola"), Reply(error=failure))
    monitor = LLMMonitor(fake, provider(config, "vertex"))
    with caplog.at_level(logging.WARNING, logger="agente-cobranzas"):
        async with AgentSession(llm=fake, userdata=session) as agent_session:
            await agent_session.start(CobranzaAgent(session, config))
            if agent_session.current_speech:
                await agent_session.current_speech.wait_for_playout()
            await agent_session.generate_reply(user_input="Hola")
            await agent_session.generate_reply(user_input="¿Me oye?")
    assert (monitor.answered, monitor.failed) == (1, 1)
    assert "no está disponible en la ubicación global" in caplog.text


def gateway_error(data: str) -> APIError:
    """Error del TTS de LiveKit Inference, como llegó en las pruebas reales."""
    return APIError(f'LiveKit Inference TTS returned error: {{"type":"error","data":"{data}"}}')


@pytest.mark.parametrize(
    ("kind", "error", "cause", "action"),
    [
        (
            LiveKitTTS,
            APIStatusError("Too Many Requests", status_code=429, retryable=False),
            "créditos",
            "providers.tts: google",
        ),
        (
            LiveKitSTT,
            APIError("rechazado", body={"category": "credits"}),
            "créditos",
            "providers.stt: google",
        ),
        (
            LiveKitSTT,
            APIStatusError("Unauthorized", status_code=401),
            "credenciales",
            "LIVEKIT_API_KEY",
        ),
        (LiveKitTTS, gateway_error("Unknown voice: X not found!"), "voz", "livekit.tts.voice"),
        (
            LiveKitTTS,
            gateway_error("TTS provider completed without producing audio"),
            "voz",
            "livekit.tts.voice",
        ),
        (LiveKitTTS, gateway_error("x: model not found"), "modelo", "livekit.tts.model"),
        (LiveKitSTT, APIError("x", body={"code": 2004}), "modelo", "livekit.stt.model"),
        (LiveKitSTT, APIError("x", body={"code": 2006}), "idioma", "livekit.stt.language"),
        (
            GoogleSTT,
            ValueError("Application default credentials must be available when using Google STT"),
            "credenciales ADC",
            "application-default login",
        ),
        (
            GoogleSTT,
            APIStatusError('The model "chirp_2" does not exist in "global"', status_code=400),
            "chirp_2",
            "google.stt_location",
        ),
        (
            GoogleTTS,
            APIStatusError("Voice `X` not found.", status_code=404),
            "voz",
            "google.tts_voice_name",
        ),
        (
            GoogleTTS,
            APIStatusError("SERVICE_DISABLED", status_code=403),
            "texttospeech.googleapis.com no está habilitada",
            "gcloud services enable",
        ),
    ],
)
def test_voice_errors_give_their_cause_and_action(config, kind, error, cause, action):
    problem = explain_error(error, kind(config))
    assert cause in problem.cause
    assert action in problem.action


@pytest.mark.parametrize("kind", [LiveKitSTT, LiveKitTTS])
async def test_check_reports_missing_livekit_keys(config, monkeypatch, kind):
    monkeypatch.delenv("LIVEKIT_API_KEY", raising=False)
    assert "LIVEKIT_API_KEY" in (await check(kind(config))).cause


async def test_check_all_continues_after_a_wrong_selector(config, monkeypatch, capsys):
    """Un componente mal configurado no impide ver el estado de los demás."""
    for name in ("LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    config["providers"] = {"stt": "otro", "llm": "google", "tts": "livekit"}
    # Fijo, para no depender del modo que tenga config.yaml.
    config["google"]["llm"]["auth"] = "api_key"
    assert await check_all(config) is False
    output = capsys.readouterr().out
    assert "providers.stt" in output
    assert "Falta GOOGLE_API_KEY" in output
    assert "LIVEKIT_API_KEY" in output


def test_retry_warnings_are_one_line(caplog):
    from src.diagnostics import shorten_retry_warnings

    shorten_retry_warnings()
    shorten_retry_warnings()
    lk_logger = logging.getLogger("livekit.agents")
    try:
        raise RuntimeError("503 UNAVAILABLE")
    except RuntimeError as error:
        with caplog.at_level(logging.WARNING, logger="livekit.agents"):
            lk_logger.warning("failed to generate LLM completion; retrying", exc_info=error)
            lk_logger.warning("otro aviso", exc_info=error)
    retry, other = caplog.records
    assert retry.getMessage() == "failed to generate LLM completion; retrying: 503 UNAVAILABLE"
    assert retry.exc_info is None
    assert other.exc_info is not None
    assert len(lk_logger.filters) == 1


def test_original_error_names_the_root_cause():
    try:
        try:
            raise ValueError("The model is   overloaded.\nTry later")
        except ValueError as cause:
            raise RuntimeError("llm failed") from cause
    except RuntimeError as error:
        assert original_error(error) == "ValueError: The model is overloaded. Try later"
