from src.providers.base import BaseLLM, BaseSTT, BaseTTS
from src.providers.google import GoogleLLM, GoogleSTT, GoogleTTS


def get_providers(config: dict) -> tuple[BaseSTT, BaseTTS, BaseLLM]:
    """Instancia y retorna (STT, TTS, LLM) según el provider configurado."""
    provider = config["provider"]
    if provider == "google":
        return GoogleSTT(config), GoogleTTS(config), GoogleLLM(config)
    raise ValueError(
        f"Provider no registrado: '{provider}'. "
        f"Providers disponibles: ['google']"
    )
