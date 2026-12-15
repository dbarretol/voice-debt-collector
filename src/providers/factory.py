"""Elige el proveedor de cada componente según la sección `providers` de config.yaml."""

from importlib import import_module

from src.providers.base import BaseLLM, BaseSTT, BaseTTS

# Se importa solo el módulo del proveedor elegido: los demás no hacen falta.
REGISTRY: dict[str, dict[str, str]] = {
    "stt": {
        "livekit": "src.providers.livekit:LiveKitSTT",
        "google": "src.providers.google:GoogleSTT",
    },
    "tts": {
        "livekit": "src.providers.livekit:LiveKitTTS",
        "google": "src.providers.google:GoogleTTS",
    },
    "llm": {
        "google": "src.providers.google:GoogleLLM",
    },
}


def get_provider(component: str, config: dict):
    """Instancia el proveedor de un componente: "stt", "tts" o "llm"."""
    name = (config.get("providers") or {}).get(component)
    available = REGISTRY[component]
    if name not in available:
        detail = "AWS todavía no está disponible" if name == "aws" else f"valor no válido: {name!r}"
        raise ValueError(f"providers.{component}: {detail}. Valores válidos: {list(available)}")
    module, class_name = available[name].split(":")
    return getattr(import_module(module), class_name)(config)


def get_providers(config: dict) -> tuple[BaseSTT, BaseTTS, BaseLLM]:
    """Instancia y retorna (STT, TTS, LLM), cada uno según su selector."""
    return (
        get_provider("stt", config),
        get_provider("tts", config),
        get_provider("llm", config),
    )
