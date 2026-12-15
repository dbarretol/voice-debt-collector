"""
voice_samples.py — Muestras de voz para elegir la del agente

Genera docs/voces/: un MP3 por voz y frase, la página escuchar.html y un README.
Usa los mismos proveedores y la misma conversión de montos que el agente.

    uv run python scripts/voice_samples.py                # todas las voces
    uv run python scripts/voice_samples.py inworld-diego  # solo las indicadas

Necesita las credenciales de LiveKit en .env y, para las voces de Google, ADC.
También ffmpeg, para guardar el audio en MP3.
"""

import asyncio
import copy
import html
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from livekit import rtc  # noqa: E402
from livekit.agents import APIConnectOptions  # noqa: E402
from livekit.agents.utils import http_context  # noqa: E402

from src.providers.factory import get_provider  # noqa: E402
from src.speech import amounts_to_words  # noqa: E402

OUTPUT = ROOT / "docs" / "voces"

PHRASES = {
    "conversacion": (
        "Buenas tardes, le saluda el asistente virtual de AnonyBank. ¿Me indica los últimos "
        "cuatro dígitos de su DNI, por favor? Gracias. Su deuda es de S/ 850.00. Puede "
        "pagarla hoy con un descuento, o dividirla en tres cuotas. ¿Cuál le conviene más?"
    ),
    "montos": (
        "Su deuda es de S/ 1,250.50. Con el 15% de descuento pagaría S/ 1,062.93. "
        "La primera cuota vence el 15 de enero de 2027."
    ),
}


@dataclass(frozen=True)
class Voice:
    id: str
    provider: str  # livekit | google
    description: str
    settings: dict  # se copia en la sección del proveedor en config.yaml

    def config_snippet(self) -> str:
        if self.provider == "livekit":
            section = {"livekit": {"tts": self.settings}}
        else:
            section = {"google": self.settings}
        selector = {"providers": {"tts": self.provider}}
        return (
            yaml.safe_dump(selector, allow_unicode=True, sort_keys=False)
            + yaml.safe_dump(section, allow_unicode=True, sort_keys=False)
        ).strip()


def livekit(id: str, description: str, model: str, voice: str) -> Voice:
    return Voice(id, "livekit", description, {"model": model, "voice": voice, "language": "es"})


def google(id: str, description: str, name: str) -> Voice:
    return Voice(
        id,
        "google",
        description,
        {
            "tts_language": "es-US",
            "tts_voice_name": f"es-US-Chirp3-HD-{name}",
            "tts_model_name": "chirp_3",
            "tts_location": "us",
        },
    )


VOICES = [
    livekit(
        "inworld-diego",
        "Hombre, español de México. La voz por defecto.",
        "inworld/inworld-tts-2",
        "Diego",
    ),
    livekit(
        "cartesia-daniela", "Mujer, español de México.", "cartesia/sonic-3.5",
        "5c5ad5e7-1020-476b-8b91-fdcbe9cc313c",
    ),
    livekit("deepgram-aquila", "Hombre, español latino neutro.", "deepgram/aura-2", "aquila"),
    livekit("deepgram-selena", "Mujer, español latino neutro.", "deepgram/aura-2", "selena"),
    livekit("deepgram-javier", "Hombre, español de México.", "deepgram/aura-2", "javier"),
    livekit(
        "deepgram-celeste",
        "Mujer, español de Colombia. En las pruebas, algunas palabras se entendieron mal.",
        "deepgram/aura-2",
        "celeste",
    ),
    google("google-charon", "Hombre. La voz de Google por defecto.", "Charon"),
    google("google-orus", "Hombre.", "Orus"),
    google("google-kore", "Mujer.", "Kore"),
    google("google-aoede", "Mujer.", "Aoede"),
]


def tts_for(voice: Voice, base_config: dict):
    config = copy.deepcopy(base_config)
    config["providers"]["tts"] = voice.provider
    if voice.provider == "livekit":
        config["livekit"]["tts"] = dict(voice.settings)
    else:
        config["google"].update(voice.settings)
    return get_provider("tts", config).create()


async def synthesize(tts, text: str) -> rtc.AudioFrame:
    """Sintetiza el texto como lo haría el agente: con los montos en letras."""
    options = APIConnectOptions(max_retry=1, timeout=30)
    async with tts.stream(conn_options=options) as stream:
        stream.push_text(amounts_to_words(text))
        stream.end_input()
        frames = [event.frame async for event in stream]
    return rtc.combine_audio_frames(frames)


def save_mp3(frame: rtc.AudioFrame, path: Path) -> None:
    subprocess.run(
        [
            "ffmpeg", "-loglevel", "error", "-y",
            "-f", "s16le", "-ar", str(frame.sample_rate), "-ac", str(frame.num_channels),
            "-i", "-", "-codec:a", "libmp3lame", "-b:a", "48k", str(path),
        ],
        input=bytes(frame.data),
        check=True,
    )


def write_page(voices: list[Voice]) -> None:
    sections = []
    for voice in voices:
        players = "".join(
            f'<p>{html.escape(name.capitalize())}<br><audio controls preload="none" '
            f'src="{voice.id}-{name}.mp3"></audio></p>'
            for name in PHRASES
        )
        sections.append(
            f"<section><h2>{html.escape(voice.id)}</h2>"
            f"<p class=desc>{html.escape(voice.description)}</p>{players}"
            f"<details><summary>Configuración</summary>"
            f"<pre>{html.escape(voice.config_snippet())}</pre></details></section>"
        )
    page = f"""<!doctype html>
<html lang="es">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Voces para el agente de cobranzas</title>
<style>
body {{ font: 16px/1.5 system-ui, sans-serif; max-width: 760px; margin: 2rem auto; padding: 0 1rem; color: #1a1a1a; }}
section {{ border-top: 1px solid #ddd; padding: .5rem 0 1rem; }}
h2 {{ font-size: 1.1rem; margin: .6rem 0 0; }}
.desc {{ color: #555; margin: 0 0 .4rem; }}
audio {{ width: 100%; }}
pre {{ background: #f4f4f4; padding: .6rem; overflow-x: auto; }}
</style>
<h1>Voces para el agente de cobranzas</h1>
<p>Todas dicen las mismas frases: primero una conversación y después montos y fechas.
Para usar una, cambia en <code>src/config.yaml</code> los valores de su configuración,
dentro de las secciones que ya existen. Para comprobarla, ejecuta <code>uv run python -m src.diagnostics</code>.</p>
<p>Las voces de <code>livekit</code> usan los créditos de LiveKit Inference. Las de
<code>google</code> necesitan una sesión de Google Cloud.</p>
{"".join(sections)}
</html>
"""
    (OUTPUT / "escuchar.html").write_text(page, encoding="utf-8")


def write_readme(voices: list[Voice]) -> None:
    rows = "\n".join(
        f"| `{v.id}` | `{v.provider}` | {v.description} | "
        + " · ".join(f"[{name}]({v.id}-{name}.mp3)" for name in PHRASES)
        + " |"
        for v in voices
    )
    snippets = "\n\n".join(
        f"### `{v.id}`\n\n```yaml\n{v.config_snippet()}\n```" for v in voices
    )
    readme = f"""# Voces para el agente

Muestras para elegir la voz si no te convence la de por defecto. Todas dicen las mismas frases:
una conversación y otra con montos y fechas. Los montos se dicen con letras, como en el agente.

Para escucharlas juntas, abre [`escuchar.html`](escuchar.html) en el navegador después de
clonar el repositorio. En GitHub, cada enlace de la tabla abre su audio.

| Voz | Proveedor | Descripción | Audio |
|---|---|---|---|
{rows}

## Cómo usar una voz

Cambia en `src/config.yaml` los valores de su configuración, dentro de las secciones que
ya existen: no hace falta tocar el resto. Después comprueba la conexión con
`uv run python -m src.diagnostics`. Las voces de `livekit` usan los créditos de LiveKit
Inference; las de `google` necesitan una sesión de Google Cloud (ADC).

{snippets}

## Regenerar las muestras

```bash
uv run python scripts/voice_samples.py
```

Necesita ffmpeg, las credenciales de LiveKit y, para las voces de Google, ADC. Para añadir
una voz, agrégala a `VOICES` en `scripts/voice_samples.py`.
"""
    (OUTPUT / "README.md").write_text(readme, encoding="utf-8")


async def main(selected: list[str]) -> int:
    if not shutil.which("ffmpeg"):
        print("Falta ffmpeg, que convierte el audio a MP3.")
        return 1
    unknown = set(selected) - {v.id for v in VOICES}
    if unknown:
        print(f"Voces desconocidas: {sorted(unknown)}. Disponibles: {[v.id for v in VOICES]}")
        return 1

    load_dotenv(ROOT / ".env")
    base_config = yaml.safe_load((ROOT / "src" / "config.yaml").read_text(encoding="utf-8"))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    failed = []
    async with http_context.open():
        for voice in VOICES:
            if selected and voice.id not in selected:
                continue
            tts = tts_for(voice, base_config)
            try:
                for name, text in PHRASES.items():
                    save_mp3(await synthesize(tts, text), OUTPUT / f"{voice.id}-{name}.mp3")
                print(f"[OK] {voice.id}")
            except Exception as e:
                failed.append(voice.id)
                print(f"[ERROR] {voice.id}: {e}")
            finally:
                await tts.aclose()

    write_page(VOICES)
    write_readme(VOICES)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
