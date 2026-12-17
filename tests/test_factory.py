"""Selección y construcción de proveedores, sin credenciales ni red."""

import inspect
import subprocess
import sys

import pytest
from livekit.plugins import google

from src.diagnostics import explain_error
from src.providers.base import BaseTTS
from src.providers.factory import REGISTRY, get_providers
from src.providers.google import GoogleLLM, GoogleSTT, GoogleTTS
from src.providers.livekit import LiveKitSTT, LiveKitTTS
from tests.conftest import ROOT


class SimulatedTTS(BaseTTS):
    def __init__(self, config: dict) -> None:
        pass

    def describe(self) -> str:
        return "simulado"

    def explain(self, failure):
        return None

    def create(self) -> str:
        return "voz simulada"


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


@pytest.mark.parametrize(
    ("stt", "tts", "expected"),
    [
        ("livekit", "livekit", (LiveKitSTT, LiveKitTTS, GoogleLLM)),
        ("google", "google", (GoogleSTT, GoogleTTS, GoogleLLM)),
        ("livekit", "google", (LiveKitSTT, GoogleTTS, GoogleLLM)),
        ("google", "livekit", (GoogleSTT, LiveKitTTS, GoogleLLM)),
    ],
)
def test_each_component_is_chosen_separately(config, stt, tts, expected):
    config["providers"] = {"stt": stt, "tts": tts, "llm": "google"}
    assert tuple(type(provider) for provider in get_providers(config)) == expected


@pytest.mark.parametrize("component", ["stt", "tts", "llm"])
@pytest.mark.parametrize("value", ["desconocido", None])
def test_unknown_provider_error_lists_valid_ones(config, component, value):
    config["providers"][component] = value
    with pytest.raises(ValueError, match=f"providers.{component}.*{value}.*google"):
        get_providers(config)


def test_aws_says_it_is_not_available_yet(config):
    config["providers"]["tts"] = "aws"
    with pytest.raises(ValueError, match="AWS todavía no está disponible"):
        get_providers(config)


def test_a_new_provider_only_needs_the_registry(config, monkeypatch):
    """Un proveedor que no es de Google entra sin tocar la factory ni el agente."""
    monkeypatch.setitem(REGISTRY["tts"], "simulado", f"{__name__}:SimulatedTTS")
    config["providers"]["tts"] = "simulado"
    _, tts, _ = get_providers(config)
    assert tts.create() == "voz simulada"
    assert tts.required_env == []
    assert "Error no reconocido" in explain_error(RuntimeError("x"), tts).cause


def test_livekit_voice_does_not_load_google_modules():
    """Con voz de LiveKit no se importan el plugin ni las credenciales de Google."""
    code = (
        "import sys, yaml\n"
        "from src.providers.factory import get_provider\n"
        "config = yaml.safe_load(open('src/config.yaml', encoding='utf-8'))\n"
        "config['providers'] = {'stt': 'livekit', 'tts': 'livekit'}\n"
        "get_provider('stt', config), get_provider('tts', config)\n"
        "assert 'livekit.plugins.google' not in sys.modules\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True, cwd=ROOT)


def test_livekit_providers_use_values_from_config(config, monkeypatch):
    monkeypatch.setenv("LIVEKIT_API_KEY", "clave")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "secreto")
    stt, tts = LiveKitSTT(config).create(), LiveKitTTS(config).create()
    cfg = config["livekit"]
    assert (stt._opts.model, stt._opts.language) == (cfg["stt"]["model"], cfg["stt"]["language"])
    assert (tts._opts.model, tts._opts.voice) == (cfg["tts"]["model"], cfg["tts"]["voice"])
    # La voz no puede cambiar sola a mitad de una llamada.
    assert tts._opts.disable_system_default_fallback is True


@pytest.mark.parametrize("key", ["model", "voice", "language"])
def test_incomplete_livekit_config_says_what_is_missing(config, key):
    del config["livekit"]["tts"][key]
    with pytest.raises(ValueError, match=f"livekit.tts.{key}"):
        LiveKitTTS(config)


def test_providers_use_values_from_config(config, created):
    for provider in (GoogleSTT(config), GoogleTTS(config), GoogleLLM(config)):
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
    GoogleTTS(config).create()
    GoogleLLM(config).create()
    assert "prompt" not in created["TTS"]
    assert not {"temperature", "thinking_config", "max_output_tokens"} & created["LLM"].keys()

    config["google"]["tts_prompt"] = "Habla con calma"
    GoogleTTS(config).create()
    assert created["TTS"]["prompt"] == "Habla con calma"
