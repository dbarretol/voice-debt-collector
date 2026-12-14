"""
providers/livekit.py — Voz con LiveKit Inference

Usa LIVEKIT_API_KEY y LIVEKIT_API_SECRET, que el agente ya necesita. El plan gratuito
tiene un tope mensual de créditos: al agotarse, las peticiones fallan.
"""

from livekit.agents import inference

from src.providers.base import BaseSTT, BaseTTS, Failure, Problem


class _LiveKitVoice:
    """Lo común a STT y TTS."""

    component: str

    def __init__(self, config: dict) -> None:
        cfg = (config.get("livekit") or {}).get(self.component) or {}
        self.model = cfg.get("model")
        if not self.model:
            raise ValueError(f"Falta livekit.{self.component}.model en config.yaml")
        self.language = cfg.get("language")
        if not self.language:
            raise ValueError(f"Falta livekit.{self.component}.language en config.yaml")
        self.voice = cfg.get("voice")

    @property
    def required_env(self) -> list[str]:
        return ["LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"]

    def describe(self) -> str:
        voice = f", voz {self.voice}" if self.voice else ""
        return f"LiveKit Inference, modelo {self.model}{voice}"

    def explain(self, failure: Failure) -> Problem | None:
        section = f"livekit.{self.component}"
        if failure.code in (402, 429) or failure.has("quota", "credit"):
            return Problem(
                "LiveKit Inference rechaza la petición por límite de uso: "
                "es probable que se hayan agotado los créditos del mes.",
                f"poner providers.{self.component}: google en src/config.yaml, o esperar al "
                "día 1, cuando se renuevan. Si acaba de haber muchas llamadas a la vez, "
                "reintentar en un minuto.",
            )
        if failure.code in (401, 403):
            return Problem(
                "LiveKit rechaza las credenciales.",
                "revisar LIVEKIT_API_KEY y LIVEKIT_API_SECRET en .env: "
                "deben ser del mismo proyecto.",
            )
        if failure.has("unknown voice", "without producing audio"):
            return Problem(
                f"La voz {self.voice} no existe o no funciona con {self.model}.",
                f"cambiar {section}.voice.",
            )
        # 2004 y 2006: modelo e idioma no válidos. El STT no envía más detalle.
        if failure.has("model not found", "'code': 2004", "'code': 2006"):
            return Problem(
                f"LiveKit Inference no admite el modelo {self.model} "
                f"con el idioma {self.language}.",
                f"revisar {section}.model y {section}.language.",
            )
        return None


class LiveKitSTT(_LiveKitVoice, BaseSTT):
    component = "stt"

    def create(self) -> inference.STT:
        return inference.STT(model=self.model, language=self.language)


class LiveKitTTS(_LiveKitVoice, BaseTTS):
    component = "tts"

    def __init__(self, config: dict) -> None:
        super().__init__(config)
        if not self.voice:
            raise ValueError("Falta livekit.tts.voice en config.yaml")

    def create(self) -> inference.TTS:
        return inference.TTS(
            model=self.model,
            voice=self.voice,
            language=self.language,
            # Sin esto, LiveKit cambia a otro modelo, y a otra voz, si el elegido falla.
            disable_system_default_fallback=True,
        )
