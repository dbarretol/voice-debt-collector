"""
diagnostics.py — Comprobador de la conexión a los proveedores elegidos

Hace una petición mínima de STT, LLM y TTS con la configuración actual, sin iniciar LiveKit:
    uv run python -m src.diagnostics

También traduce los errores de conexión a una causa y una acción que la corrige.
"""

import argparse
import asyncio
import logging
import os
import sys

from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import APIConnectOptions, llm
from livekit.agents.utils import http_context

from src.config import GEMINI_AUTH_ENV, load_config
from src.providers.base import BaseLLM, BaseSTT, BaseTTS, Failure, Problem, Provider
from src.providers.factory import get_provider

logger = logging.getLogger("agente-cobranzas")


def missing_env(provider: Provider) -> list[str]:
    """Variables que necesita el proveedor y no están definidas."""
    return [name for name in provider.required_env if not os.getenv(name)]


def missing_env_problem(name: str) -> Problem:
    if name == "GOOGLE_API_KEY":
        return Problem(
            "Falta GOOGLE_API_KEY.",
            "crear una clave en https://aistudio.google.com/apikey y añadirla a .env, "
            "o usar Vertex AI (--vertex al arrancar, o auth: vertex en src/config.yaml).",
        )
    if name == "GOOGLE_CLOUD_PROJECT":
        return Problem(
            "Falta GOOGLE_CLOUD_PROJECT, el proyecto de Google Cloud.",
            "añadirlo a .env, o usar auth: api_key en src/config.yaml y arrancar sin --vertex.",
        )
    return Problem(f"Falta la variable de entorno {name}.", "añadirla a .env.")


def explain_error(error: BaseException, provider: Provider) -> Problem:
    """Traduce un error: primero el proveedor y, si no lo reconoce, causas generales."""
    failure = Failure(error)
    if problem := provider.explain(failure):
        return problem
    if failure.names & {"ReadTimeout", "TimeoutError", "APITimeoutError"} or failure.code in (
        500,
        502,
        503,
        504,
    ):
        return Problem(
            "El servicio está saturado o no responde a tiempo.", "reintentar en unos minutos."
        )
    return Problem(
        f"Error no reconocido: {failure.text.strip()[:300]}", "revisar el mensaje original."
    )


def original_error(error: BaseException) -> str:
    """El error que dio el proveedor, en una línea: «ServerError 503: The model is overloaded»."""
    root = error
    while root.__cause__ is not None and root.__cause__ is not root:
        root = root.__cause__
    code = Failure(error).code
    text = " ".join(str(root).split())[:200]
    return f"{type(root).__name__}{f' {code}' if code else ''}: {text}"


def log_errors(label: str, model, provider: Provider) -> None:
    """Explica en el log los errores de un componente durante la llamada."""

    def _on_error(event) -> None:
        level = logging.WARNING if event.recoverable else logging.ERROR
        logger.log(
            level,
            "Fallo del %s. %s Error original: %s",
            label,
            explain_error(event.error, provider),
            original_error(event.error),
        )

    model.on("error", _on_error)


class _ShortRetryWarnings(logging.Filter):
    """Deja en una línea los avisos de reintento de LiveKit.

    LiveKit escribe la traza completa en cada reintento («...; retrying»): unas
    80 líneas por un 503. La causa y qué hacer ya las explica log_errors.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info and record.getMessage().endswith("; retrying"):
            record.msg = f"{record.getMessage()}: {record.exc_info[1]}"
            record.args = None
            record.exc_info = None
            record.exc_text = None
        return True


def shorten_retry_warnings() -> None:
    """Instala el filtro en el logger de LiveKit. Se puede llamar varias veces."""
    lk_logger = logging.getLogger("livekit.agents")
    if not any(isinstance(f, _ShortRetryWarnings) for f in lk_logger.filters):
        lk_logger.addFilter(_ShortRetryWarnings())


class LLMMonitor:
    """Cuenta las peticiones de una llamada y explica en el log los errores del LLM."""

    def __init__(self, model: llm.LLM, provider: BaseLLM) -> None:
        self.answered = 0
        self.failed = 0
        model.on("metrics_collected", self._on_metrics)
        model.on("error", self._on_error)
        log_errors("LLM", model, provider)

    def _on_metrics(self, _metrics) -> None:
        self.answered += 1

    def _on_error(self, _event) -> None:
        self.failed += 1


async def _try_llm(model, options: APIConnectOptions) -> None:
    context = llm.ChatContext.empty()
    context.add_message(role="user", content="Responde solo: hola")
    async with model.chat(chat_ctx=context, conn_options=options) as stream:
        async for _ in stream:
            pass


async def _try_tts(model, options: APIConnectOptions) -> None:
    async with model.stream(conn_options=options) as stream:
        stream.push_text("Hola.")
        stream.end_input()
        async for _ in stream:
            pass


async def _try_stt(model, options: APIConnectOptions) -> None:
    """Envía un segundo de silencio: basta para saber si acepta la conexión."""
    silence = rtc.AudioFrame(
        b"\0" * 640, sample_rate=16000, num_channels=1, samples_per_channel=320
    )
    async with model.stream(conn_options=options) as stream:
        for _ in range(50):
            stream.push_frame(silence)
        stream.end_input()
        async for _ in stream:
            pass


async def check(provider: Provider, timeout: float = 30.0) -> Problem | None:
    """Hace una petición mínima. Retorna None si funciona."""
    for name in missing_env(provider):
        return missing_env_problem(name)

    attempt = {BaseSTT: _try_stt, BaseTTS: _try_tts, BaseLLM: _try_llm}
    run = next(function for kind, function in attempt.items() if isinstance(provider, kind))
    model = None
    try:
        async with http_context.open(), asyncio.timeout(timeout):
            model = provider.create()
            await run(model, APIConnectOptions(max_retry=0, timeout=timeout))
    except Exception as e:
        return explain_error(e, provider)
    finally:
        if model is not None:
            await model.aclose()
    return None


async def check_all(config: dict) -> bool:
    """Comprueba los tres componentes elegidos y muestra el resultado de cada uno."""
    ok = True
    for component in ("stt", "llm", "tts"):
        try:
            provider = get_provider(component, config)
        except ValueError as e:
            print(f"{component.upper()}\n  [ERROR] Configuración: {e}")
            ok = False
            continue
        print(f"{component.upper()}: {provider.describe()}")
        if problem := await check(provider):
            print(f"  [ERROR] {problem.cause}\n          Qué hacer: {problem.action}")
            ok = False
        else:
            print("  [OK] Responde.")
    return ok


def main() -> int:
    load_dotenv()
    # El plugin registra el error completo; aquí basta con la explicación.
    logging.getLogger("livekit").setLevel(logging.CRITICAL)
    logging.getLogger("asyncio").setLevel(logging.CRITICAL)
    parser = argparse.ArgumentParser(description="Comprueba el STT, Gemini y el TTS.")
    parser.add_argument("--vertex", action="store_true", help="comprueba Gemini por Vertex AI")
    if parser.parse_args().vertex:
        os.environ[GEMINI_AUTH_ENV] = "vertex"
    return 0 if asyncio.run(check_all(load_config())) else 1


if __name__ == "__main__":
    sys.exit(main())
