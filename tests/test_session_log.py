"""Archivo de log de la consola y transcripción de cada turno."""

import logging
from datetime import datetime

import pytest

from src.session_log import describe_turn, hide_numbers, open_session_log


@pytest.mark.parametrize(
    ("said", "logged"),
    [
        ("Es el 4821", "Es el ####"),
        ("cuatro ocho dos uno", "# # # #"),
        ("Cuarenta y ocho, veintiuno", "# y #, #"),
        ("No lo sé", "No lo sé"),
    ],
)
def test_hide_numbers(said, logged):
    assert hide_numbers(said) == logged


def test_user_numbers_are_hidden_until_verified():
    before = describe_turn("user", "cuatro ocho dos uno", {}, verified=False, dni="4821")
    after = describe_turn("user", "tres cuotas", {}, verified=True, dni="4821")
    assert before == "Deudor: «# # # #»"
    assert after == "Deudor: «tres cuotas»"


def test_agent_turn_hides_only_the_dni_and_shows_times():
    line = describe_turn(
        "assistant",
        "Verifiqué el 4821. Su deuda es de 850 soles.",
        {"llm_node_ttft": 2.553, "tts_node_ttfb": 0.359, "playback_latency": 0.0},
        verified=True,
        dni="4821",
    )
    assert line == (
        "Agente: «Verifiqué el ####. Su deuda es de 850 soles.» "
        "(llm_node_ttft=2.55s, tts_node_ttfb=0.36s)"
    )


def test_session_log_file_has_timestamp_and_skips_debug(tmp_path):
    path = open_session_log(tmp_path / "logs", datetime(2026, 12, 16, 11, 43, 20))
    root = logging.getLogger()
    handler = root.handlers[-1]
    try:
        logger = logging.getLogger("agente-cobranzas")
        logger.setLevel(logging.DEBUG)
        logger.debug("detalle")
        logger.info("Deudor: «#»")
    finally:
        root.removeHandler(handler)
        handler.close()
        logger.setLevel(logging.NOTSET)
    assert path.name == "consola-2026-12-16_11-43-20.log"
    text = path.read_text(encoding="utf-8")
    assert "Deudor: «#»" in text
    assert "detalle" not in text


def test_session_log_prefix_names_the_mode(tmp_path):
    path = open_session_log(tmp_path / "logs", datetime(2026, 12, 17, 17, 21, 46), prefix="dev")
    handler = logging.getLogger().handlers[-1]
    logging.getLogger().removeHandler(handler)
    handler.close()
    assert path.name == "dev-2026-12-17_17-21-46.log"


def test_interrupted_agent_turn_is_marked():
    line = describe_turn("assistant", "¿Hay algo más en lo que pueda", {}, verified=True, dni="4821", interrupted=True)
    assert line == "Agente: «¿Hay algo más en lo que pueda» (interrumpido)"


def test_overlap_says_what_the_agent_did():
    """En F5 el deudor dijo «confirmo» mientras el agente leía y el log no lo mostraba."""
    from src.session_log import describe_overlap

    assert describe_overlap(True, False).endswith("como interrupción")
    assert describe_overlap(False, False).endswith("el agente siguió")
    assert "terminaba" in describe_overlap(False, True)


def test_dni_said_as_one_number_is_hidden():
    """En F5 el log mostró «# mil ochocientos #»: se veía parte del DNI."""
    assert hide_numbers("Cuatro mil ochocientos veintiuno.") == "# # # #."
    assert hide_numbers("mil quinientos cien") == "# # #"
    assert hide_numbers("Es la familia de mi tía") == "Es la familia de mi tía"
