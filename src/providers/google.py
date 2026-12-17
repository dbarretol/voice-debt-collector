"""
providers/google.py — Implementación Google Cloud

Implementa BaseSTT, BaseTTS, BaseLLM usando los plugins oficiales de LiveKit.
STT y TTS se autentican siempre via ADC (Application Default Credentials): no se pasan
credentials_info ni credentials_file, el plugin llama gauth_default() internamente.
El LLM usa API key o Vertex AI, según la configuración.
"""

import os

from livekit.plugins import google

from src.providers.base import BaseLLM, BaseSTT, BaseTTS, Failure, Problem

ADC_LOGIN = "gcloud auth application-default login"


def _explain_common(failure: Failure, service: str) -> Problem | None:
    """Problemas de credenciales y de proyecto, comunes a todos los servicios de Google."""
    if "DefaultCredentialsError" in failure.names or failure.has(
        "default credentials were not found", "default credentials must be available"
    ):
        return Problem("No hay credenciales ADC de Google Cloud.", f"ejecutar `{ADC_LOGIN}`.")
    if "RefreshError" in failure.names:
        return Problem(
            "Las credenciales ADC caducaron o fueron revocadas.", f"ejecutar `{ADC_LOGIN}`."
        )
    if failure.has("requires a quota project"):
        return Problem(
            "Las credenciales ADC no indican a qué proyecto cargar el uso.",
            "ejecutar `gcloud auth application-default set-quota-project TU_PROYECTO`.",
        )
    if failure.has("BILLING_DISABLED", "billing to be enabled"):
        return Problem(
            "El proyecto de Google Cloud no tiene la facturación activa.",
            "activarla en https://console.cloud.google.com/billing y esperar unos minutos.",
        )
    if failure.has("SERVICE_DISABLED", "it is disabled"):
        return Problem(
            f"La API {service}.googleapis.com no está habilitada en el proyecto.",
            f"ejecutar `gcloud services enable {service}.googleapis.com` y esperar unos minutos.",
        )
    if failure.has("CONSUMER_INVALID"):
        return Problem(
            "El proyecto de Google Cloud no existe o la cuenta no tiene acceso a él.",
            "revisar GOOGLE_CLOUD_PROJECT en .env y el proyecto de cuota de ADC.",
        )
    return None


def _explain_voice(failure: Failure, service: str, config_hint: Problem) -> Problem | None:
    """Errores de Speech-to-Text y Text-to-Speech."""
    if problem := _explain_common(failure, service):
        return problem
    if failure.code in (401, 403):
        return Problem(
            f"La cuenta de Google Cloud no tiene permiso para usar {service}.googleapis.com.",
            f"revisar los roles de la cuenta en el proyecto, o cambiar de cuenta con `{ADC_LOGIN}`.",
        )
    if failure.code == 429:
        return Problem(
            f"Se superó la cuota de {service}.googleapis.com.",
            "esperar y reintentar, o revisar las cuotas del proyecto.",
        )
    if failure.code in (400, 404, 501):
        return config_hint
    return None


class GoogleSTT(BaseSTT):
    def __init__(self, config: dict) -> None:
        google_cfg = config.get("google", {})
        self._language = google_cfg.get("stt_language", "es-419")
        self._model = google_cfg.get("stt_model", "chirp_2")
        self._location = google_cfg.get("stt_location", "global")

    def describe(self) -> str:
        return f"Google Cloud, modelo {self._model}, ubicación {self._location}"

    def explain(self, failure: Failure) -> Problem | None:
        return _explain_voice(
            failure,
            "speech",
            Problem(
                f"Google no admite el modelo {self._model} con el idioma {self._language} "
                f"en la ubicación {self._location}.",
                "revisar google.stt_model, google.stt_language y google.stt_location.",
            ),
        )

    def create(self) -> google.STT:
        """
        Instancia google.STT con parámetros alineados al plugin oficial.

        - languages: fijado a es-419 (español latinoamericano)
        - detect_language=False: no necesitamos detección automática, idioma fijo
        - interim_results=True: resultados parciales para baja latencia en streaming
        - punctuate=True: puntuación automática para mejor comprensión del LLM
        - model: configurable desde config.yaml (default: latest_long)
        - location: configurable desde config.yaml (default: global)
        - use_streaming=True: obligatorio para voz en tiempo real
        - credentials_info/credentials_file NO se pasan → usa ADC automáticamente
        """
        return google.STT(
            languages=self._language,
            detect_language=False,
            interim_results=True,
            punctuate=True,
            model=self._model,
            location=self._location,
            use_streaming=True,
        )


class GoogleTTS(BaseTTS):
    def __init__(self, config: dict) -> None:
        google_cfg = config.get("google", {})
        self._language = google_cfg.get("tts_language", "es-US")
        self._voice_name = google_cfg.get("tts_voice_name", "es-US-Studio-B")
        self._model_name = google_cfg.get("tts_model_name", "gemini-2.5-flash-tts")
        self._gender = google_cfg.get("tts_gender", "male")
        self._speaking_rate = google_cfg.get("tts_speaking_rate", 1.0)
        self._location = google_cfg.get("tts_location", "global")
        self._prompt = google_cfg.get("tts_prompt")  # optional style prompt

    def describe(self) -> str:
        return f"Google Cloud, voz {self._voice_name}, ubicación {self._location}"

    def explain(self, failure: Failure) -> Problem | None:
        return _explain_voice(
            failure,
            "texttospeech",
            Problem(
                f"Google no admite la voz {self._voice_name} con el idioma {self._language} "
                f"en la ubicación {self._location}.",
                "revisar google.tts_voice_name, google.tts_language y google.tts_location.",
            ),
        )

    def create(self) -> google.TTS:
        kwargs: dict = dict(
            language=self._language,
            voice_name=self._voice_name,
            model_name=self._model_name,
            gender=self._gender,
            speaking_rate=self._speaking_rate,
            location=self._location,
        )
        if self._prompt:
            kwargs["prompt"] = self._prompt
        return google.TTS(**kwargs)


class GoogleLLM(BaseLLM):
    """Gemini por API key o por Vertex AI, según `google.llm.auth`.

    El modo no se deduce de las variables de entorno y no hay cambio automático
    al otro modo si el elegido falla.
    """

    REQUIRED_ENV = {
        "api_key": "GOOGLE_API_KEY",
        "vertex": "GOOGLE_CLOUD_PROJECT",
    }

    def __init__(self, config: dict) -> None:
        cfg = config.get("google", {}).get("llm", {})
        self.auth = cfg.get("auth")
        if self.auth not in self.REQUIRED_ENV:
            raise ValueError(
                f"google.llm.auth no válido: {self.auth!r}. "
                f"Valores válidos: {list(self.REQUIRED_ENV)}"
            )
        mode_cfg = cfg.get(self.auth) or {}
        self.model = mode_cfg.get("model")
        if not self.model:
            raise ValueError(f"Falta google.llm.{self.auth}.model en config.yaml")
        self.location = mode_cfg.get("location")
        if self.auth == "vertex" and not self.location:
            raise ValueError("Falta google.llm.vertex.location en config.yaml")
        self._temperature = cfg.get("temperature")
        self._thinking_level = cfg.get("thinking_level")
        self._max_output_tokens = cfg.get("max_output_tokens")

    @property
    def required_env(self) -> list[str]:
        return [self.REQUIRED_ENV[self.auth]]

    def describe(self) -> str:
        """Conexión elegida, para el log. Nunca incluye la clave."""
        if self.auth == "api_key":
            return f"Gemini por API key, modelo {self.model}"
        return (
            f"Gemini por Vertex AI, modelo {self.model}, "
            f"proyecto {os.getenv('GOOGLE_CLOUD_PROJECT')}, ubicación {self.location}"
        )

    def explain(self, failure: Failure) -> Problem | None:
        vertex = self.auth == "vertex"
        service = "aiplatform" if vertex else "generativelanguage"
        if problem := _explain_common(failure, service):
            return problem
        if failure.has("API_KEY_INVALID", "API key not valid"):
            return Problem(
                "Google rechaza la API key.",
                "revisar GOOGLE_API_KEY en .env. Debe ser una clave de la API de Gemini, "
                "no de Vertex AI.",
            )
        if failure.has("thinking_level", "thinking level"):
            return Problem(
                f"El modelo {self.model} no admite el thinking_level configurado.",
                "cambiar o quitar google.llm.thinking_level.",
            )
        if failure.code in (401, 403):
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
        if failure.code == 404:
            if vertex:
                return Problem(
                    f"El modelo {self.model} no existe o no está disponible en "
                    f"la ubicación {self.location}.",
                    "probar con location: global o cambiar google.llm.vertex.model.",
                )
            return Problem(
                f"El modelo {self.model} no existe o no está disponible con API key.",
                "cambiar google.llm.api_key.model.",
            )
        if failure.code == 429:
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
        if failure.code in (500, 502, 503, 504):
            return Problem(
                "Gemini está saturado o no responde a tiempo.",
                "reintentar en unos minutos o cambiar de modelo.",
            )
        return None

    def create(self) -> google.LLM:
        # vertexai se pasa siempre: si no, el plugin lo lee de GOOGLE_GENAI_USE_VERTEXAI.
        kwargs: dict = dict(model=self.model)
        if self.auth == "api_key":
            kwargs |= dict(vertexai=False, api_key=os.environ["GOOGLE_API_KEY"])
        else:
            kwargs |= dict(
                vertexai=True,
                project=os.environ["GOOGLE_CLOUD_PROJECT"],
                location=self.location,
            )
        if self._temperature is not None:
            kwargs["temperature"] = self._temperature
        if self._thinking_level:
            kwargs["thinking_config"] = {"thinking_level": self._thinking_level}
        if self._max_output_tokens is not None:
            kwargs["max_output_tokens"] = self._max_output_tokens
        return google.LLM(**kwargs)
