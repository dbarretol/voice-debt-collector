"""
session_log.py — Archivo de log de cada sesión y transcripción en el log

`python main.py console` deja todo el log en logs/consola-AAAA-MM-DD_HH-MM-SS.log, y
`python main.py dev` (la interfaz web) en logs/dev-AAAA-MM-DD_HH-MM-SS.log, para revisar
una prueba sin copiar la consola. La carpeta logs/ no se sube a Git.

Cada turno de la conversación se escribe en el log con sus tiempos. Mientras la
identidad no está verificada, los números que dice el deudor se ocultan, porque
pueden ser el DNI. En lo que dice el agente se ocultan los dígitos del DNI esperado.
"""

import logging
import re
from datetime import datetime
from pathlib import Path

LOG_DIR = Path("logs")
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

# Números dichos con palabras, como los transcribe el STT: «cuatro ocho dos uno».
_NUMBER_WORDS = (
    r"cero|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|"
    r"catorce|quince|dieci\w+|veinte|veinti\w+|treinta|cuarenta|cincuenta|sesenta|"
    r"setenta|ochenta|noventa|cien|ciento|\w+cient[oa]s|quinient[oa]s|mil"
)
_NUMBERS = re.compile(rf"\d|\b(?:{_NUMBER_WORDS})\b", re.IGNORECASE)
HIDDEN = "#"


def open_session_log(
    directory: Path = LOG_DIR, now: datetime | None = None, prefix: str = "consola"
) -> Path:
    """Añade al log un archivo nuevo con la fecha y hora en el nombre. Devuelve su ruta.

    Solo guarda desde INFO: en DEBUG, LiveKit escribe todo lo que se dice sin ocultar nada.
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{prefix}-{(now or datetime.now()):%Y-%m-%d_%H-%M-%S}.log"
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setLevel(logging.INFO)
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logging.getLogger().addHandler(handler)
    return path


def hide_numbers(text: str) -> str:
    return _NUMBERS.sub(HIDDEN, text)


def _seconds(metrics: dict, key: str) -> str | None:
    value = metrics.get(key)
    return f"{key}={value:.2f}s" if isinstance(value, int | float) else None


def describe_turn(
    role: str,
    text: str,
    metrics: dict,
    *,
    verified: bool,
    dni: str | None,
    interrupted: bool = False,
) -> str:
    """Una línea del log por turno: quién habla, qué dijo, cuánto tardó y si lo cortaron."""
    if role == "user":
        who, keys = "Deudor", ("transcription_delay", "end_of_turn_delay")
        if not verified:
            text = hide_numbers(text)
    else:
        who, keys = "Agente", ("llm_node_ttft", "tts_node_ttfb")
        if dni:
            text = text.replace(dni, HIDDEN * len(dni))
    notes = [t for t in (_seconds(metrics, key) for key in keys) if t]
    if interrupted:
        notes.append("interrumpido")
    suffix = f" ({', '.join(notes)})" if notes else ""
    return f"{who}: «{text}»{suffix}"


def describe_overlap(is_interruption: bool, agent_ended: bool) -> str:
    """Cómo tomó LiveKit que el deudor hablara encima del agente.

    Si la toma por un comentario breve («sí», «ajá»), el agente sigue y ese texto se
    descarta: sin esta línea, no queda nada en el log.
    """
    if is_interruption:
        # Si la frase no se puede interrumpir, el agente sigue: lo dice la marca del turno.
        return "El deudor habló encima: LiveKit lo tomó como interrupción"
    if agent_ended:
        return "El deudor habló encima justo cuando el agente terminaba"
    return "El deudor habló encima: LiveKit no lo tomó como interrupción y el agente siguió"
