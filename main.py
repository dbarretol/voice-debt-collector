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
    WorkerOptions,
    function_tool,
    room_io,
)
from livekit.plugins import noise_cancellation, silero
from livekit.plugins.turn_detector import multilingual

from src.prompt import build_system_prompt
from src.providers.factory import get_providers
from src.session import CallSession
from src.tools import (
    calculate_discount,
    escalate_to_human,
    get_debt_info,
    register_payment_plan,
    schedule_callback,
    verify_identity,
)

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


def _build_agent(session: CallSession, config: dict) -> Agent:
    """Construye el Agent con providers y tools del LLM registradas.
    
    Usamos una función lambda para que el prompt se reconstruya dinámicamente
    en cada turno del LLM basándose en el estado de la sesión (ej: identidad verificada).
    """
    logger.debug("Inicializando providers STT/TTS/LLM...")
    stt_provider, tts_provider, llm_provider = get_providers(config)

    stt = stt_provider.create()
    tts = tts_provider.create()
    llm = llm_provider.create()
    logger.info(
        "Providers inicializados: STT=%s, TTS=%s, LLM=%s",
        type(stt).__name__, type(tts).__name__, type(llm).__name__,
    )

    return Agent(
        instructions=lambda _: build_system_prompt(session),
        stt=stt,
        tts=tts,
        llm=llm,
        tools=[
            function_tool(verify_identity),
            function_tool(get_debt_info),
            function_tool(calculate_discount),
            function_tool(register_payment_plan),
            function_tool(schedule_callback),
            function_tool(escalate_to_human),
        ],
    )


def prewarm(proc: agents.JobProcess):
    """Pre-carga los modelos de IA en memoria para reducir la latencia inicial."""
    proc.userdata["vad"] = silero.VAD.load()
    proc.userdata["turn_detector"] = multilingual.MultilingualModel()


async def entrypoint(ctx: JobContext) -> None:
    """Entrypoint principal del agente de cobranzas."""
    logger.info("Iniciando entrypoint para sala: %s", ctx.room.name)
    config = load_config()

    # En modo demo, el deudor_id se lee desde config.yaml (agent.demo_debtor_id).
    deudor_id = config.get("agent", {}).get("demo_debtor_id") or ctx.room.name
    logger.info("Cargando deudor: %s", deudor_id)

    session = CallSession()
    await session.load_debtor(deudor_id, config)

    # Req 4.5: si no se encuentra el deudor, notificar y terminar cortésmente
    if session.deudor_data is None:
        logger.warning("No se encontró deudor para la sala: %s", ctx.room.name)
        stt_provider, tts_provider, llm_provider = get_providers(config)
        no_info_agent = Agent(
            instructions=(
                "Eres un agente de cobranzas. No se encontró información para esta llamada. "
                "Informa al deudor amablemente que no se encontró información asociada "
                "a esta llamada y despídete cortésmente."
            ),
            stt=stt_provider.create(),
            tts=tts_provider.create(),
            llm=llm_provider.create(),
        )
        agent_session = AgentSession(
            vad=ctx.proc.userdata["vad"], 
            userdata=session
        )
        await agent_session.start(room=ctx.room, agent=no_info_agent)
        await asyncio.sleep(1)
        await agent_session.generate_reply(
            instructions=(
                "Informa al deudor que lamentablemente no encontramos información "
                "asociada a esta llamada. Discúlpate y despídete amablemente."
            )
        )
        return

    logger.info(
        "Deudor cargado: id=%s, nombre=%s",
        session.deudor_data.get("id"),
        session.deudor_data.get("nombre"),
    )

    try:
        # Req 2.5, 3.4: instanciar providers y construir el agente con STT, TTS, LLM, VAD
        agent = _build_agent(session, config)
        session.agent = agent  # Guardar referencia (aunque instructions ya es dinámico)
        
        # Configuración avanzada de sesión (Detección de interrupciones mejorada)
        agent_session = AgentSession(
            vad=ctx.proc.userdata["vad"],
            turn_handling=agents.voice.TurnHandlingOptions(
                turn_detector=ctx.proc.userdata["turn_detector"]
            ),
            userdata=session
        )

        # Telemetría básica de eventos
        @agent_session.on("llm_response_start")
        def _llm_start(_):
            ctx.userdata["llm_start"] = asyncio.get_event_loop().time()
            logger.info("--- LLM empezó a generar respuesta ---")

        @agent_session.on("llm_response_finished")
        def _llm_finish(_):
            start = ctx.userdata.get("llm_start", 0)
            if start:
                duration = (asyncio.get_event_loop().time() - start) * 1000
                logger.info("--- LLM terminó respuesta en %.2fms ---", duration)

        @agent_session.on("tts_speech_started")
        def _tts_start(_):
            logger.info("--- TTS empezó a hablar ---")

        # Configuración de audio con cancelación de ruido
        audio_in_opts = room_io.AudioInputOptions(
            noise_cancellation=noise_cancellation.BVC()
        )

        await agent_session.start(
            room=ctx.room, 
            agent=agent,
            room_options=room_io.RoomOptions(audio_input=audio_in_opts)
        )
        logger.info("AgentSession iniciada para sala: %s", ctx.room.name)

        # Req 11.5: esperar 1 segundo antes del saludo inicial
        await asyncio.sleep(1)

        # Req 11.1: saludo inicial en español solicitando verificación de identidad
        nombre = session.deudor_data.get("nombre", "")
        logger.debug("Generando saludo inicial para: %s", nombre or "(sin nombre)")
        await agent_session.generate_reply(
            instructions=(
                f"Saluda cordialmente al deudor{' ' + nombre if nombre else ''} "
                "en español. Preséntate como el asistente de gestión de cobranzas y "
                "solicita los últimos 4 dígitos de su DNI para verificar su identidad "
                "antes de continuar."
            )
        )
    except Exception:
        logger.exception("Error inesperado en entrypoint para sala: %s", ctx.room.name)
        raise


if __name__ == "__main__":
    config = initialize()
    if config is None:
        sys.exit(1)
    agents.cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint, prewarm_fnc=prewarm))
