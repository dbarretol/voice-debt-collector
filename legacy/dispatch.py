"""
dispatch.py — Crea un dispatch explícito para el agente de cobranzas.

Uso:
    uv run python dispatch.py <deudor_id> [room_name]

Ejemplos:
    uv run python dispatch.py deudor-001
    uv run python dispatch.py deudor-002 mi-sala-custom
"""

import asyncio
import json
import sys

from dotenv import load_dotenv
from livekit import api

load_dotenv()

AGENT_NAME = "agente-cobranzas"


async def dispatch(deudor_id: str, room_name: str) -> None:
    lkapi = api.LiveKitAPI()
    try:
        metadata = json.dumps({"deudor_id": deudor_id})
        result = await lkapi.agent_dispatch.create_dispatch(
            api.CreateAgentDispatchRequest(
                agent_name=AGENT_NAME,
                room=room_name,
                metadata=metadata,
            )
        )
        print(f"Dispatch creado:")
        print(f"  room     : {result.room}")
        print(f"  agent    : {result.agent_name}")
        print(f"  deudor_id: {deudor_id}")
        print(f"  id       : {result.id}")
    finally:
        await lkapi.aclose()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: uv run python dispatch.py <deudor_id> [room_name]")
        print("Deudores disponibles: deudor-001 .. deudor-005")
        sys.exit(1)

    deudor_id = sys.argv[1]
    room_name = sys.argv[2] if len(sys.argv) > 2 else f"sala-{deudor_id}"

    asyncio.run(dispatch(deudor_id, room_name))
