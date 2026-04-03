from livekit.plugins import google

from src.providers.base import BaseLLM, BaseSTT, BaseTTS


class GoogleSTT(BaseSTT):
    def __init__(self, config: dict) -> None:
        self._language = config.get("google", {}).get("stt_language", "es-419")

    def create(self) -> google.STT:
        return google.STT(languages=self._language)


class GoogleTTS(BaseTTS):
    def __init__(self, config: dict) -> None:
        self._language = config.get("google", {}).get("tts_language", "es-ES")

    def create(self) -> google.TTS:
        return google.TTS(language=self._language)


class GoogleLLM(BaseLLM):
    def __init__(self, config: dict) -> None:
        google_cfg = config.get("google", {})
        self._model = google_cfg.get("llm_model", "gemini-2.0-flash-001")
        self._location = google_cfg.get("location", "us-central1")

    def create(self) -> google.LLM:
        return google.LLM(model=self._model, vertexai=True, location=self._location)
