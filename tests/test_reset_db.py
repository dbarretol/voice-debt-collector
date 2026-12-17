"""La base se reinicia desde seed.sql sin estropear los acentos."""

import sqlite3

from scripts.reset_db import SEED_PATH, reset_db


def test_reset_db_keeps_accents_and_empties_agreements(tmp_path):
    db_path = tmp_path / "deudores.db"
    reset_db(db_path, SEED_PATH)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("INSERT INTO acuerdos (deudor_id) VALUES ('deudor-004')")
        conn.commit()
    finally:
        conn.close()

    assert reset_db(db_path, SEED_PATH) == 5
    conn = sqlite3.connect(db_path)
    try:
        name = conn.execute("SELECT nombre FROM deudores WHERE id = 'deudor-004'").fetchone()[0]
        agreements = conn.execute("SELECT COUNT(*) FROM acuerdos").fetchone()[0]
    finally:
        conn.close()
    assert name == "María Villanueva"
    assert agreements == 0
