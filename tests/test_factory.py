"""Selección y construcción de proveedores, sin credenciales ni red."""

import inspect

import pytest
from livekit.plugins import google

from src.providers.factory import get_providers
from src.providers.google import GoogleLLM, GoogleSTT, GoogleTTS


@pytest.fixture
def created(monkeypatch) -> dict[str, dict]:
    """Sustituye STT, TTS y LLM del plugin y guarda los argumentos que reciben.

    Cada llamada se comprueba contra la firma real del plugin: si una versión
    nueva retira o renombra un parámetro, la prueba falla.
    """
    calls: dict[str, dict] = {}

    def recorder(name: str):
        signature = inspect.signature(getattr(google, name))

        def create(**kwargs):
            signature.bind(**kwargs)
            calls[name] = kwargs
            return name

        return create

    for name in ("STT", "TTS", "LLM"):
        monkeypatch.setattr(google, name, recorder(name))
    return calls


def test_google_provider_returns_stt_tts_llm(config):
    stt, tts, llm = get_providers(config)
    assert isinstance(stt, GoogleSTT)
    assert isinstance(tts, GoogleTTS)
    assert isinstance(llm, GoogleLLM)


def test_unknown_provider_error_lists_valid_ones(config):
    config["provider"] = "desconocido"
    with pytest.raises(ValueError, match="'desconocido'.*google"):
        get_providers(config)


def test_providers_use_values_from_config(config, created):
    for provider in get_providers(config):
        provider.create()

    cfg = config["google"]
    assert created["STT"]["model"] == cfg["stt_model"]
    assert created["STT"]["languages"] == cfg["stt_language"]
    assert created["STT"]["location"] == cfg["stt_location"]
    assert created["TTS"]["voice_name"] == cfg["tts_voice_name"]
    assert created["TTS"]["location"] == cfg["tts_location"]
    assert created["LLM"]["model"] == cfg["llm_model"]
    assert created["LLM"]["location"] == cfg["llm_location"]
    assert created["LLM"]["temperature"] == cfg["llm_temperature"]
    assert created["LLM"]["vertexai"] is True


def test_optional_values_are_only_sent_when_set(config, created):
    _, tts, llm = get_providers(config)
    tts.create()
    llm.create()
    assert "prompt" not in created["TTS"]
    assert "project" not in created["LLM"]

    config["google"] |= {"tts_prompt": "Habla con calma", "llm_project": "proyecto-demo"}
    _, tts, llm = get_providers(config)
    tts.create()
    llm.create()
    assert created["TTS"]["prompt"] == "Habla con calma"
    assert created["LLM"]["project"] == "proyecto-demo"
