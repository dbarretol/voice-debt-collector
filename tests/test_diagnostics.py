"""Traducción de errores y conteo de peticiones, sin credenciales ni red."""

import logging

import pytest
from google.auth.exceptions import DefaultCredentialsError
from google.genai.errors import ClientError, ServerError
from livekit.agents import AgentSession, APIConnectionError, APIStatusError

from src.agent import CobranzaAgent
from src.diagnostics import LLMMonitor, check_llm, explain_error
from src.providers.google import GoogleLLM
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
    problem = await check_llm(provider(config, auth))
    assert name in problem.cause


async def test_check_explains_an_unsupported_thinking_level(config, monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "clave-demo")
    config["google"]["llm"]["api_key"]["model"] = "gemini-2.5-flash"
    problem = await check_llm(provider(config, "api_key"))
    assert "thinking_level" in problem.cause


async def test_check_reports_success_and_failure(config, monkeypatch):
    chosen = provider(config, "api_key")
    monkeypatch.setenv("GOOGLE_API_KEY", "clave-demo")
    monkeypatch.setattr(chosen, "create", lambda: FakeLLM(Reply(text="hola")))
    assert await check_llm(chosen) is None

    failure = wrapped(google_error(429, "RESOURCE_EXHAUSTED"))
    monkeypatch.setattr(chosen, "create", lambda: FakeLLM(Reply(error=failure)))
    assert "límite de uso" in (await check_llm(chosen)).cause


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
    assert (monitor.answered, monitor.failed) == (1, 1)
    assert "no está disponible en la ubicación global" in caplog.text
