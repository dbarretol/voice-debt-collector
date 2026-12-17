"""Deja la base de datos como al principio: borra data/deudores.db y la crea desde seed.sql.

    uv run python scripts/reset_db.py

Lee seed.sql como UTF-8. Al pasarlo por la entrada estándar desde PowerShell, Python
lo leía con la codificación de Windows y guardaba «MarÃ­a» en vez de «María».
"""

import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "deudores.db"
SEED_PATH = ROOT / "data" / "seed.sql"


def reset_db(db_path: Path = DB_PATH, seed_path: Path = SEED_PATH) -> int:
    """Crea la base de nuevo y devuelve cuántos deudores tiene."""
    db_path.unlink(missing_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(seed_path.read_text(encoding="utf-8"))
        return conn.execute("SELECT COUNT(*) FROM deudores").fetchone()[0]
    finally:
        conn.close()


if __name__ == "__main__":
    print(f"Base creada de nuevo en {DB_PATH.relative_to(ROOT)}: {reset_db()} deudores.")
