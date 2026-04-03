import asyncio
import logging
import os
import sys

import yaml
from dotenv import load_dotenv
from livekit import agents
from livekit.agents import Agent, AgentSession, JobContext, RunContext, WorkerOptions, function_tool
from livekit.plugins import silero

from src.prompt import build_system_prompt
from src.providers.factory import get_providers
from src.session import CallSession
from src.tools import (
    calculate_discount,
    escalate_to_human,
    get_debt_info,
    register_payment_plan,
    schedule_callback,
)

# Req 13.4: llamar load_dotenv() al inicio, antes de acceder a cualquier variable de entorno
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

    Req 1.4 / 13.4: Si falta una variable requerida, registra error descriptivo
    y retorna False para detener la inicialización.
    """
    missing = [var for var in REQUIRED_ENV_VARS if not os.getenv(var)]
    if missing:
        for var in missing:
            logger.error("Variable de entorno requerida no definida: %s", var)
        return False
    return True


def initialize() -> dict | None:
    """Inicializa el worker: carga config, valida env vars y registra info de inicio.

    Retorna el dict de configuración si la inicialización es exitosa, None si falla.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # Req 1.4: validar variables de entorno requeridas
    if not validate_env_vars():
        return None

    config = load_config()

    # Req 1.3: registrar en consola la URL de LiveKit y el nombre del agente al iniciar
    livekit_url = os.getenv("LIVEKIT_URL")
    agent_name = config.get("agent", {}).get("name", "agente-cobranzas")
    logger.info("LiveKit URL: %s", livekit_url)
    logger.info("Nombre del agente: %s", agent_name)

    return config


def _build_agent(session: CallSession, config: dict) -> Agent:
    """Construye el Agent con las tools del LLM registradas."""

    stt_provider, tts_provider, llm_provider = get_providers(config)

    # Wrap each plain async tool function with @function_tool so the LLM can call them
    ft_get_debt_info = function_tool(get_debt_info)
    ft_calculate_discount = function_tool(calculate_discount)
    ft_register_payment_plan = function_tool(register_payment_plan)
    ft_schedule_callback = function_tool(schedule_callback)
    ft_escalate_to_human = function_tool(escalate_to_human)

    return Agent(
        instructions=build_system_prompt(session),
        stt=stt_provider.create(),
        tts=tts_provider.create(),
        llm=llm_provider.create(),
        tools=[
            ft_get_debt_info,
            ft_calculate_discount,
            ft_register_payment_plan,
            ft_schedule_callback,
            ft_escalate_to_human,
        ],
    )


async def entrypoint(ctx: JobContext) -> None:
    """Entrypoint principal del agente de cobranzas (req. 1.5, 4.1, 4.4, 4.5, 11.5)."""
    config = load_config()

    # Req 4.1: cargar datos del deudor usando el nombre de la sala como deudor_id
    session = CallSession()
    await session.load_debtor(ctx.room.name, config)

    # Req 4.5: si no se encuentra el deudor, notificar y terminar cortésmente
    if session.deudor_data is None:
        logger.warning("No se encontró deudor para la sala: %s", ctx.room.name)
        agent_session = AgentSession(
            vad=silero.VAD.load(),
        )
        no_info_agent = Agent(
            instructions=(
                "Eres un agente de cobranzas. "
                "No se encontró información para esta llamada. "
                "Informa al deudor amablemente que no se encontró información asociada "
                "a esta llamada y despídete cortésmente."
            ),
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

    # Req 2.5, 3.4: instanciar providers y construir el agente con STT, TTS, LLM, VAD
    agent = _build_agent(session, config)

    agent_session = AgentSession(
        vad=silero.VAD.load(),
    )

    await agent_session.start(room=ctx.room, agent=agent)

    # Req 11.5: esperar 1 segundo antes del saludo inicial
    await asyncio.sleep(1)

    # Req 4.1, 11.1: saludo inicial en español con el nombre del deudor si está disponible
    nombre = session.deudor_data.get("nombre", "")
    saludo_instruccion = (
        f"Saluda cordialmente al deudor{' ' + nombre if nombre else ''} "
        "en español. Preséntate como el asistente de gestión de cobranzas y "
        "solicita los últimos 4 dígitos de su DNI para verificar su identidad "
        "antes de continuar."
    )
    await agent_session.generate_reply(instructions=saludo_instruccion)


if __name__ == "__main__":
    config = initialize()
    if config is None:
        sys.exit(1)
    agents.cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
