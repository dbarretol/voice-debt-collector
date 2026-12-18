"""Cuándo scripts/start.py instala las dependencias de la página y cómo llama a pnpm."""

import json
import os

from scripts import start


def test_installs_when_missing_or_outdated(tmp_path):
    lockfile = tmp_path / "pnpm-lock.yaml"
    lockfile.write_text("")
    assert start.needs_install(tmp_path)

    installed = tmp_path / "node_modules" / ".modules.yaml"
    installed.parent.mkdir()
    assert start.needs_install(tmp_path)  # instalación a medias

    installed.write_text("")
    os.utime(lockfile, (100, 100))
    os.utime(installed, (200, 200))
    assert not start.needs_install(tmp_path)
    os.utime(lockfile, (300, 300))
    assert start.needs_install(tmp_path)


def test_uses_npx_without_pnpm(monkeypatch):
    monkeypatch.setattr(start.shutil, "which", lambda name: "npx" if name == "npx" else None)
    assert start.pnpm_command() == ["npx", "--yes", f"pnpm@{start.PNPM_VERSION}"]
    monkeypatch.setattr(start.shutil, "which", lambda name: None)
    assert start.pnpm_command() is None


def test_pnpm_version_matches_the_frontend():
    package = json.loads((start.FRONTEND / "package.json").read_text(encoding="utf-8"))
    assert package["packageManager"].split("+")[0] == f"pnpm@{start.PNPM_VERSION}"
