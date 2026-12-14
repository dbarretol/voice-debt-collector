"""Selección y construcción de proveedores, sin credenciales ni red."""

import inspect

import pytest
from livekit.plugins import google

from src.providers.factory import get_providers
from src.providers.google import GoogleLLM, GoogleSTT, GoogleTTS


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "clave-demo")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proyecto-demo")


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
    assert created["LLM"]["temperature"] == cfg["llm"]["temperature"]
    assert created["LLM"]["max_output_tokens"] == cfg["llm"]["max_output_tokens"]
    assert created["LLM"]["thinking_config"] == {"thinking_level": cfg["llm"]["thinking_level"]}


@pytest.mark.parametrize("auth", ["api_key", "vertex"])
def test_llm_mode_is_explicit_even_if_the_environment_says_otherwise(
    config, created, monkeypatch, auth
):
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false" if auth == "vertex" else "true")
    config["google"]["llm"]["auth"] = auth
    GoogleLLM(config).create()

    sent = created["LLM"]
    mode_cfg = config["google"]["llm"][auth]
    assert sent["model"] == mode_cfg["model"]
    if auth == "vertex":
        assert sent["vertexai"] is True
        assert (sent["project"], sent["location"]) == ("proyecto-demo", mode_cfg["location"])
        assert "api_key" not in sent
    else:
        assert sent["vertexai"] is False
        assert sent["api_key"] == "clave-demo"
        assert not {"project", "location"} & sent.keys()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"auth": "otro"}, "'otro'.*api_key.*vertex"),
        ({"auth": None}, "None.*api_key.*vertex"),
        ({"auth": "vertex", "vertex": {"model": "m"}}, "vertex.location"),
        ({"auth": "api_key", "api_key": {}}, "api_key.model"),
    ],
)
def test_invalid_llm_config_says_what_to_fix(config, change, message):
    config["google"]["llm"] |= change
    with pytest.raises(ValueError, match=message):
        GoogleLLM(config)


def test_description_never_shows_the_key(config):
    config["google"]["llm"]["auth"] = "api_key"
    assert "clave-demo" not in GoogleLLM(config).describe()


def test_optional_values_are_only_sent_when_set(config, created):
    optional = {"temperature", "thinking_level", "max_output_tokens"}
    config["google"]["llm"] = {
        key: value for key, value in config["google"]["llm"].items() if key not in optional
    }
    _, tts, llm = get_providers(config)
    tts.create()
    llm.create()
    assert "prompt" not in created["TTS"]
    assert not {"temperature", "thinking_config", "max_output_tokens"} & created["LLM"].keys()

    config["google"]["tts_prompt"] = "Habla con calma"
    get_providers(config)[1].create()
    assert created["TTS"]["prompt"] == "Habla con calma"
