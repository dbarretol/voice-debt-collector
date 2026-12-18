"""Levanta el agente y la página web con un solo comando. Ctrl+C cierra los dos.

    uv run python scripts/start.py             # agente y página
    uv run python scripts/start.py --reset     # antes, deja la base como al principio
    uv run python scripts/start.py --vertex    # Gemini por Vertex AI, sin tocar config.yaml

Instala las dependencias de la página si faltan o si cambiaron. No hace falta tener
pnpm: si no está, se usa con npx, que viene con Node.js.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.reset_db import reset_db  # noqa: E402
from src.config import GEMINI_AUTH_ENV  # noqa: E402

FRONTEND = ROOT / "frontend"
PNPM_VERSION = "9.15.9"  # la de `packageManager` en frontend/package.json


def pnpm_command() -> list[str] | None:
    """Cómo llamar a pnpm en este equipo, o None si no hay Node.js."""
    if pnpm := shutil.which("pnpm"):
        return [pnpm]
    if npx := shutil.which("npx"):
        return [npx, "--yes", f"pnpm@{PNPM_VERSION}"]
    return None


def needs_install(frontend: Path = FRONTEND) -> bool:
    """Si faltan las dependencias de la página o el lockfile cambió tras instalarlas."""
    installed = frontend / "node_modules" / ".modules.yaml"  # lo escribe pnpm al terminar
    lockfile = frontend / "pnpm-lock.yaml"
    return not installed.exists() or installed.stat().st_mtime < lockfile.stat().st_mtime


def main() -> int:
    parser = argparse.ArgumentParser(description="Levanta el agente y la página web.")
    parser.add_argument(
        "--reset", action="store_true", help="deja la base de datos como al principio"
    )
    parser.add_argument(
        "--vertex",
        action="store_true",
        help="usa Gemini por Vertex AI, con costo, aunque config.yaml diga otra cosa",
    )
    args = parser.parse_args()
    if args.vertex:
        # La heredan los procesos del agente y de la página.
        os.environ[GEMINI_AUTH_ENV] = "vertex"

    pnpm = pnpm_command()
    if pnpm is None:
        print("Falta Node.js 24 o posterior: https://nodejs.org")
        return 1
    if not (ROOT / ".env").exists():
        print("Falta el archivo .env en la raíz: copia .env.example y completa las claves.")
        return 1

    if args.reset:
        print(f"Base de datos como al principio: {reset_db()} deudores.", flush=True)
    if needs_install():
        print("Instalando las dependencias de la página...", flush=True)
        code = subprocess.run([*pnpm, "install", "--frozen-lockfile"], cwd=FRONTEND).returncode
        if code:
            return code

    print("Abre http://localhost:3000 cuando salga «registered worker».", flush=True)
    process = subprocess.Popen([*pnpm, "dev:all"], cwd=FRONTEND)
    while True:
        try:
            return process.wait()
        except KeyboardInterrupt:
            # Ctrl+C también les llega al agente y a la página: esperar a que cierren.
            continue


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
