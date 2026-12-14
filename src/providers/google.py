"""
providers/google.py — Implementación Google Cloud

Implementa BaseSTT, BaseTTS, BaseLLM usando los plugins oficiales de LiveKit.
STT y TTS se autentican siempre via ADC (Application Default Credentials): no se pasan
credentials_info ni credentials_file, el plugin llama gauth_default() internamente.
El LLM usa API key o Vertex AI, según la configuración.
"""

import os

from livekit.plugins import google

from src.providers.base import BaseLLM, BaseSTT, BaseTTS


class GoogleSTT(BaseSTT):
    def __init__(self, config: dict) -> None:
        google_cfg = config.get("google", {})
        self._language = google_cfg.get("stt_language", "es-419")
        self._model = google_cfg.get("stt_model", "chirp_2")
        self._location = google_cfg.get("stt_location", "global")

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
