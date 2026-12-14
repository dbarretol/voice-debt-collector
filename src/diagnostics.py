"""
diagnostics.py — Comprobador de la conexión al LLM

Hace una petición mínima con la configuración actual, sin iniciar LiveKit:
    uv run python -m src.diagnostics

También traduce los errores de conexión a una causa y una acción que la corrige.
"""

import asyncio
import logging
import os
import sys
from dataclasses import dataclass

import yaml
from dotenv import load_dotenv
from livekit.agents import APIConnectOptions, llm

from src.providers.factory import get_providers

logger = logging.getLogger("agente-cobranzas")

ADC_LOGIN = "gcloud auth application-default login"


@dataclass(frozen=True)
class Problem:
    cause: str
    action: str

    def __str__(self) -> str:
        return f"{self.cause} Qué hacer: {self.action}"


def missing_env(provider) -> list[str]:
    """Variables que necesita el LLM elegido y no están definidas."""
    return [name for name in provider.required_env if not os.getenv(name)]


def missing_env_problem(name: str) -> Problem:
    if name == "GOOGLE_API_KEY":
        return Problem(
            "Falta GOOGLE_API_KEY.",
            "crear una clave en https://aistudio.google.com/apikey y añadirla a .env, "
            "o usar auth: vertex en src/config.yaml.",
        )
    if name == "GOOGLE_CLOUD_PROJECT":
        return Problem(
            "Falta GOOGLE_CLOUD_PROJECT, el proyecto de Google Cloud.",
            "añadirlo a .env, o usar auth: api_key en src/config.yaml.",
        )
    return Problem(f"Falta la variable de entorno {name}.", "añadirla a .env.")


def explain_error(error: BaseException, provider) -> Problem:
    """Traduce un error del LLM. El plugin de LiveKit envuelve el original en __cause__."""
    chain: list[BaseException] = []
    current: BaseException | None = error
    while current is not None and current not in chain:
        chain.append(current)
        current = current.__cause__

    names = {type(e).__name__ for e in chain}
    codes = [getattr(e, "status_code", None) or getattr(e, "code", None) for e in chain]
    code = next((c for c in codes if isinstance(c, int) and c > 0), None)
    text = " ".join(
        f"{e} {getattr(e, 'body', '') or ''} {getattr(e, 'details', '') or ''}" for e in chain
    )
    vertex = provider.auth == "vertex"

    def has(*fragments: str) -> bool:
        return any(fragment.lower() in text.lower() for fragment in fragments)

    if "DefaultCredentialsError" in names or has("default credentials were not found"):
        return Problem("No hay credenciales ADC de Google Cloud.", f"ejecutar `{ADC_LOGIN}`.")
    if "RefreshError" in names:
        return Problem(
            "Las credenciales ADC caducaron o fueron revocadas.", f"ejecutar `{ADC_LOGIN}`."
        )
    if has("API_KEY_INVALID", "API key not valid"):
        return Problem(
            "Google rechaza la API key.",
            "revisar GOOGLE_API_KEY en .env. Debe ser una clave de la API de Gemini, "
            "no de Vertex AI.",
        )
    if has("thinking_level", "thinking level"):
        return Problem(
            f"El modelo {provider.model} no admite el thinking_level configurado.",
            "cambiar o quitar google.llm.thinking_level.",
        )
    if has("BILLING_DISABLED", "billing to be enabled"):
        return Problem(
            "El proyecto de Google Cloud no tiene la facturación activa.",
            "activarla en https://console.cloud.google.com/billing y esperar unos minutos.",
        )
    if has("SERVICE_DISABLED", "it is disabled"):
        service = "aiplatform" if vertex else "generativelanguage"
        return Problem(
            f"La API {service}.googleapis.com no está habilitada en el proyecto.",
            f"ejecutar `gcloud services enable {service}.googleapis.com` y esperar unos minutos.",
        )
    if has("CONSUMER_INVALID"):
        return Problem(
            "El proyecto de Google Cloud no existe o la cuenta no tiene acceso a él.",
            "revisar GOOGLE_CLOUD_PROJECT en .env.",
        )
    if code in (401, 403):
        if vertex:
            return Problem(
                "La cuenta de Google Cloud no tiene permiso para usar Vertex AI.",
                "asignarle el rol «Vertex AI User» en el proyecto, "
                f"o cambiar de cuenta con `{ADC_LOGIN}`.",
            )
        return Problem(
            "La API key no tiene permiso para usar la API de Gemini.",
            "revisar las restricciones de la clave o crear otra en "
            "https://aistudio.google.com/apikey.",
        )
    if code == 404:
        if vertex:
            return Problem(
                f"El modelo {provider.model} no existe o no está disponible en "
                f"la ubicación {provider.location}.",
                "probar con location: global o cambiar google.llm.vertex.model.",
            )
        return Problem(
            f"El modelo {provider.model} no existe o no está disponible con API key.",
            "cambiar google.llm.api_key.model.",
        )
    if code == 429:
        if vertex:
            return Problem(
                "Se superó la cuota de Vertex AI.",
                "esperar y reintentar, o revisar las cuotas del proyecto.",
            )
        return Problem(
            "Se superó el límite de uso de la API key.",
            "esperar (el límite diario se reinicia a medianoche, hora del Pacífico), "
            "usar un modelo más ligero, activar el plan de pago o cambiar a auth: vertex. "
            "Límites: https://aistudio.google.com/rate-limit.",
        )
    if "ReadTimeout" in names or "TimeoutError" in names or code in (500, 502, 503, 504):
        return Problem(
            "Gemini está saturado o no responde a tiempo.",
            "reintentar en unos minutos o cambiar de modelo.",
        )
    return Problem(f"Error no reconocido: {text.strip()[:300]}", "revisar el mensaje original.")


class LLMMonitor:
    """Cuenta las peticiones de una llamada y explica en el log los errores del LLM."""

    def __init__(self, model: llm.LLM, provider) -> None:
        self.answered = 0
        self.failed = 0
        self._provider = provider
        model.on("metrics_collected", self._on_metrics)
        model.on("error", self._on_error)

    def _on_metrics(self, _metrics) -> None:
        self.answered += 1

    def _on_error(self, event: llm.LLMError) -> None:
        self.failed += 1
        level = logging.WARNING if event.recoverable else logging.ERROR
        logger.log(level, "Fallo del LLM. %s", explain_error(event.error, self._provider))


async def check_llm(provider, timeout: float = 30.0) -> Problem | None:
    """Pide una respuesta mínima. Retorna None si funciona."""
    for name in missing_env(provider):
        return missing_env_problem(name)
    try:
        model = provider.create()
    except Exception as e:
        return explain_error(e, provider)

    context = llm.ChatContext.empty()
    context.add_message(role="user", content="Responde solo: hola")
    try:
        async with asyncio.timeout(timeout):
            async with model.chat(
                chat_ctx=context,
                conn_options=APIConnectOptions(max_retry=0, timeout=timeout),
            ) as stream:
                async for _ in stream:
                    pass
    except Exception as e:
        return explain_error(e, provider)
    finally:
        await model.aclose()
    return None


def main() -> int:
    load_dotenv()
    # El plugin registra el error completo; aquí basta con la explicación.
    logging.getLogger("livekit").setLevel(logging.CRITICAL)
    logging.getLogger("asyncio").setLevel(logging.CRITICAL)
    with open("src/config.yaml", encoding="utf-8") as f:
        config = yaml.safe_load(f)
    try:
        provider = get_providers(config)[2]
    except ValueError as e:
        print(f"[ERROR] Configuración: {e}")
        return 1

    print(f"LLM: {provider.describe()}")
    problem = asyncio.run(check_llm(provider))
    if problem:
        print(f"[ERROR] {problem.cause}\n        Qué hacer: {problem.action}")
        return 1
    print("[OK] El LLM responde.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
