"""
providers/google.py — Implementación Google Cloud

Implementa BaseSTT, BaseTTS, BaseLLM usando los plugins oficiales de LiveKit.
La autenticación se realiza via ADC (Application Default Credentials).
No se pasan credentials_info ni credentials_file — el plugin llama gauth_default() internamente.
"""

from livekit.plugins import google

from src.providers.base import BaseLLM, BaseSTT, BaseTTS


class GoogleSTT(BaseSTT):
    def __init__(self, config: dict) -> None:
        google_cfg = config.get("google", {})
        self._language = google_cfg.get("stt_language", "es-419")
        self._model = google_cfg.get("stt_model", "latest_long")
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
    def __init__(self, config: dict) -> None:
        google_cfg = config.get("google", {})
        self._model = google_cfg.get("llm_model", "gemini-2.0-flash-001")
        self._location = google_cfg.get("llm_location", "us-central1")
        self._project = google_cfg.get("llm_project") or None
        self._temperature = google_cfg.get("llm_temperature")
        self._max_output_tokens = google_cfg.get("llm_max_output_tokens")

    def create(self) -> google.LLM:
        kwargs: dict = dict(
            model=self._model,
            vertexai=True,
            location=self._location,
        )
        if self._project:
            kwargs["project"] = self._project
        if self._temperature is not None:
            kwargs["temperature"] = self._temperature
        if self._max_output_tokens is not None:
            kwargs["max_output_tokens"] = self._max_output_tokens
        return google.LLM(**kwargs)
