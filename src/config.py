"""Lee src/config.yaml y aplica lo que se eligió al arrancar."""

import os

import yaml

# Elige cómo se usa Gemini (api_key o vertex) sin editar config.yaml. La pone
# `scripts/start.py --vertex`; si no está, vale google.llm.auth.
GEMINI_AUTH_ENV = "GEMINI_AUTH"


def load_config(path: str = "src/config.yaml") -> dict:
    """La configuración como dict. Un modo de Gemini no válido lo rechaza el proveedor."""
    with open(path, encoding="utf-8") as f:
        config = yaml.safe_load(f)
    if auth := os.getenv(GEMINI_AUTH_ENV):
        config["google"]["llm"]["auth"] = auth
    return config
