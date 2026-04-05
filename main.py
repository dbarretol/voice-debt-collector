"""
main.py — Worker entrypoint del agente de voz de cobranzas.

Lanza el worker de LiveKit Agents con:
    uv run python .\\main.py dev
"""

import asyncio
import logging
import os
import sys

import yaml
from dotenv import load_dotenv
from livekit import agents
from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    TurnHandlingOptions,
    WorkerOptions,
    room_io,
)
from livekit.plugins import noise_cancellation, silero
from livekit.plugins.turn_detector import multilingual

from src.agent import CobranzaAgent
from src.providers.factory import get_providers
from src.session import CallSession

# Req 13.4: load_dotenv() al inicio, antes de acceder a cualquier variable de entorno
load_dotenv()

logger = logging.getLogger("agente-cobranzas")

REQUIRED_ENV_VARS = [
    "LIVEKIT_URL",
    "LIVEKIT_API_KEY",
    "LIVEKIT_API_SECRET",
    "GOOGLE_CLOUD_PROJECT",
]


def load_config(path: str = "src/config.yaml") -> dict:
    """Lee config.yaml con pyyaml y retorna el dict de configuración."""
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def validate_env_vars() -> bool:
    """Valida que todas las variables de entorno requeridas estén definidas.

    Req 1.4: Si falta una variable requerida, registra error descriptivo
    y retorna False para detener la inicialización.
    """
    missing = [var for var in REQUIRED_ENV_VARS if not os.getenv(var)]
    if missing:
        for var in missing:
            logger.error("Variable de entorno requerida no definida: %s", var)
        return False
    return True


def initialize() -> dict | None:
    """Inicializa el worker: valida env vars, carga config y registra info de inicio.

    Retorna el dict de configuración si la inicialización es exitosa, None si falla.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if not validate_env_vars():
        return None

    config = load_config()

    # Req 1.3: registrar URL de LiveKit y nombre del agente al iniciar
    livekit_url = os.getenv("LIVEKIT_URL")
    agent_name = config.get("agent", {}).get("name", "agente-cobranzas")
    logger.info("LiveKit URL: %s", livekit_url)
    logger.info("Nombre del agente: %s", agent_name)

    return config


def prewarm(proc: agents.JobProcess):
    """Pre-carga el modelo VAD en memoria para reducir la latencia inicial."""
    proc.userdata["vad"] = silero.VAD.load()


async def entrypoint(ctx: JobContext) -> None:
    """Entrypoint principal del agente de cobranzas."""
    logger.info("Iniciando entrypoint para sala: %s", ctx.room.name)
    config = load_config()

    deudor_id = config.get("agent", {}).get("demo_debtor_id") or ctx.room.name
    session = CallSession()
    await session.load_debtor(deudor_id, config)

    if session.deudor_data:
        logger.info(
            "Deudor cargado: id=%s nombre=%s",
            session.deudor_data.get("id"),
            session.deudor_data.get("nombre"),
        )
    else:
        logger.warning("No se encontró información para deudor_id=%s", deudor_id)

    # Caso deudor no encontrado
    if session.deudor_data is None:
        logger.warning("No se encontró deudor para la sala: %s", ctx.room.name)
        stt_provider, tts_provider, llm_provider = get_providers(config)
        agent_session = AgentSession(
            stt=stt_provider.create(),
            tts=tts_provider.create(),
            llm=llm_provider.create(),
            vad=ctx.proc.userdata["vad"], 
            userdata=session
        )
        await agent_session.start(room=ctx.room, agent=Agent(instructions="Informa que no hay datos y despídete."))
        await agent_session.say("Lo siento, no pude encontrar información asociada a esta llamada. Hasta luego.")
        return

    # 1. Instanciar el Agente
    agent = CobranzaAgent(session, config)

    # 2. Obtener proveedores
    stt_provider, tts_provider, llm_provider = get_providers(config)

    # 3. Configurar la Sesión (incluye TurnDetection para interrupciones)
    agent_session = AgentSession(
        stt=stt_provider.create(),
        tts=tts_provider.create(),
        llm=llm_provider.create(),
        vad=ctx.proc.userdata["vad"],
        turn_handling=TurnHandlingOptions(
            turn_detection=multilingual.MultilingualModel(),
        ),
        userdata=session,
    )

    # --- Manejo de Eventos de la Sesión ---

    @agent_session.on("function_tools_executed")
    def _tools_executed(ev):
        for call, output in ev.zipped():
            tool_name = getattr(call, "name", "unknown")
            logger.info("Tool ejecutado: %s → %s", tool_name, output.output)

            if tool_name == "verify_identity":
                if session.identity_verified:
                    logger.info("Identidad verificada correctamente.")
                elif session.identity_attempts >= 3:
                    logger.warning("Máximo de intentos de verificación alcanzado.")
            elif tool_name == "escalate_to_human":
                session.escalated = True
                logger.warning("La sesión fue escalada a humano.")

    @agent_session.on("agent_state_changed")
    def _agent_state(ev):
        logger.info("Agent state: %s → %s", ev.old_state, ev.new_state)

    @agent_session.on("close")
    def _session_closed(ev):
        logger.info("Sesión cerrada. Razón: %s, Error: %s", ev.reason, ev.error)

    # 4. Configuración de audio
    audio_in_opts = room_io.AudioInputOptions(
        noise_cancellation=noise_cancellation.BVC()
    )

    # 5. Iniciar la sesión — AgentSession.start() gestiona la conexión automáticamente
    await agent_session.start(
        room=ctx.room,
        agent=agent,
        room_options=room_io.RoomOptions(audio_input=audio_in_opts),
    )

    # Espera antes del saludo
    await asyncio.sleep(config.get("agent", {}).get("greeting_delay_seconds", 1))

    # Saludo inicial
    nombre = session.deudor_data.get("nombre", "")
    saludo = (
        f"Hola {nombre}, soy el asistente de gestión de cobranzas. "
        "Para continuar, por favor indíqueme los últimos 4 dígitos de su DNI para verificar su identidad."
        if nombre
        else "Hola, soy el asistente de gestión de cobranzas. Para continuar, por favor indíqueme los últimos 4 dígitos de su DNI para verificar su identidad."
    )
    await agent_session.say(saludo)


if __name__ == "__main__":
    config = initialize()
    if config is None:
        sys.exit(1)
    agents.cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint, prewarm_fnc=prewarm))
