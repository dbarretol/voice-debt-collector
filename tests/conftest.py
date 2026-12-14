"""Fixtures comunes. Ninguna prueba usa la red, credenciales ni data/deudores.db."""

import sqlite3
from pathlib import Path

import pytest

from main import load_config
from src.session import CallSession
from src.tools_logic import CobranzaToolsLogic

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def config(tmp_path) -> dict:
    """config.yaml real, con una base de datos temporal creada desde seed.sql."""
    db_path = tmp_path / "deudores.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript((ROOT / "data" / "seed.sql").read_text(encoding="utf-8"))
    finally:
        conn.close()

    cfg = load_config(str(ROOT / "src" / "config.yaml"))
    cfg["database"]["path"] = str(db_path)
    return cfg


@pytest.fixture
async def session(config) -> CallSession:
    """Sesión con deudor-001 (DNI 4821, deuda de 850.00) sin verificar."""
    call_session = CallSession()
    await call_session.load_debtor("deudor-001", config)
    return call_session


@pytest.fixture
def logic(session, config) -> CobranzaToolsLogic:
    return CobranzaToolsLogic(session, config)


@pytest.fixture
def verified(logic) -> CobranzaToolsLogic:
    """Herramientas con la identidad ya verificada."""
    logic.session.identity_verified = True
    return logic


@pytest.fixture
def query(config):
    """Ejecuta una sentencia en la base temporal y devuelve las filas."""

    def _query(sql: str, params: tuple = ()) -> list[tuple]:
        conn = sqlite3.connect(config["database"]["path"])
        try:
            rows = conn.execute(sql, params).fetchall()
            conn.commit()
            return rows
        finally:
            conn.close()

    return _query
