"""
test_gemini.py — Script de prueba de conexión directa al modelo Gemini via Vertex AI.

Uso:
    uv run python test_gemini.py
"""

import asyncio
import os

from dotenv import load_dotenv
from google import genai

load_dotenv()

PROJECT = os.environ["GOOGLE_CLOUD_PROJECT"]
LOCATION = "us-central1"
MODEL = "gemini-3-flash-preview"  # modelo a probar


async def test():
    print(f"Proyecto : {PROJECT}")
    print(f"Ubicación: {LOCATION}")
    print(f"Modelo   : {MODEL}")
    print("-" * 40)

    client = genai.Client(vertexai=True, project=PROJECT, location=LOCATION)

    response = await client.aio.models.generate_content(
        model=MODEL,
        contents="Responde en una sola oración: ¿Cuál es la capital de Francia?",
    )

    print("Respuesta:", response.text)
    print("-" * 40)
    print("Conexión exitosa.")


if __name__ == "__main__":
    asyncio.run(test())
