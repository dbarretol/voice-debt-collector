"""
main.py — Worker entrypoint del agente de voz de cobranzas.

Lanza el worker de LiveKit Agents con:
    uv run python main.py dev
"""

import asyncio
import json
import logging
import os
import sys

import yaml
from dotenv import load_dotenv
from livekit import agents
from livekit.agents import (
    Agent,
    AgentSession,
    APIConnectOptions,
    JobContext,
    SessionConnectOptions,
    TurnHandlingOptions,
    WorkerOptions,
    inference,
    room_io,
)
from livekit.plugins import noise_cancellation, silero

from src.agent import CobranzaAgent
from src.diagnostics import (
    LLMMonitor,
    log_errors,
    missing_env,
    missing_env_problem,
    shorten_retry_warnings,
)
from src.expediente import (
    EXPEDIENTE_ATTRIBUTE,
    build_expediente,
    chosen_debtor,
    describe_expediente,
)
from src.providers.factory import get_providers
from src.session import CallSession
from src.session_log import describe_overlap, describe_turn, open_session_log
from src.speech import speak_amounts

# Cargar .env antes de leer cualquier variable de entorno.
load_dotenv()

logger = logging.getLogger("agente-cobranzas")

# En la consola el trabajo corre en un hilo del mismo proceso, así que sys.argv sirve.
CONSOLE_MODE = len(sys.argv) > 1 and sys.argv[1] == "console"
# En modo dev (la interfaz web) cada llamada corre en otro proceso, pero LiveKit
# reenvía sus logs a este, así que el archivo de log también las recoge.
DEV_MODE = len(sys.argv) > 1 and sys.argv[1] == "dev"

REQUIRED_ENV_VARS = [
    "LIVEKIT_URL",
    "LIVEKIT_API_KEY",
    "LIVEKIT_API_SECRET",
]


def load_config(path: str = "src/config.yaml") -> dict:
    """Lee config.yaml con pyyaml y retorna el dict de configuración."""
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def validate_env_vars(providers) -> bool:
    """Valida las variables de LiveKit y las que necesitan los proveedores elegidos.

    Si falta alguna, registra cuál y cómo conseguirla, y retorna False para no
    iniciar el worker.
    """
    missing = [var for var in REQUIRED_ENV_VARS if not os.getenv(var)]
    if missing:
        for var in missing:
            logger.error("Variable de entorno requerida no definida: %s", var)
    needed = {var for provider in providers for var in missing_env(provider)}
    missing_provider = sorted(needed - set(missing))
    for var in missing_provider:
        logger.error("%s", missing_env_problem(var))
    return not missing and not missing_provider


def initialize() -> dict | None:
    """Inicializa el worker: valida env vars, carga config y registra info de inicio.

    Retorna el dict de configuración si la inicialización es exitosa, None si falla.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    config = load_config()
    try:
        providers = get_providers(config)
    except ValueError as e:
        logger.error("Configuración no válida: %s", e)
        return None

    if not validate_env_vars(providers):
        return None

    # Dejar en el log a qué servidor se conecta y con qué proveedores.
    livekit_url = os.getenv("LIVEKIT_URL")
    agent_name = config.get("agent", {}).get("name", "agente-cobranzas")
    logger.info("LiveKit URL: %s", livekit_url)
    logger.info("Nombre del agente: %s", agent_name)
    for label, provider in zip(("STT", "TTS", "LLM"), providers):
        logger.info("%s: %s", label, provider.describe())

    return config


def release_console_audio() -> None:
    """Cierra el micrófono y el altavoz de la consola de LiveKit al terminar la llamada.

    La consola los deja abiertos hasta Ctrl+C: el indicador del micrófono sigue
    encendido y, al salir, mandan audio al bucle ya cerrado («Event loop is closed»).
    """
    try:
        from livekit.agents.cli.cli import AgentsConsole

        console = AgentsConsole.get_instance()
        for name in ("set_microphone_enabled", "set_speaker_enabled"):
            method = getattr(console, name, None)
            if method:
                method(False)
    except Exception as e:
        logger.warning("No se pudo cerrar el audio de la consola: %s", e)


def prewarm(proc: agents.JobProcess):
    """Pre-carga el VAD y los plugins de los proveedores para reducir la latencia inicial."""
    get_providers(load_config())
    proc.userdata["vad"] = silero.VAD.load()


async def entrypoint(ctx: JobContext) -> None:
    """Entrypoint principal del agente de cobranzas."""
    # Seguridad: Conectar inmediatamente para asegurar el job ante el orquestador
    # y evitar el timeout de 10s si la resolución ADC o DB es lenta.
    await ctx.connect()
    # Aquí y no al arrancar: en modo dev cada llamada corre en otro proceso.
    shorten_retry_warnings()
    logger.info("Iniciando entrypoint para sala: %s", ctx.room.name)

    config = load_config()
    deudor_id = config.get("agent", {}).get("demo_debtor_id") or ctx.room.name
    if not CONSOLE_MODE:
        # La página web manda el deudor elegido como atributo de quien llama.
        participant = await ctx.wait_for_participant()
        chosen = chosen_debtor(participant.attributes, "")
        if chosen:
            logger.info("Deudor elegido en la página: %s", chosen)
            deudor_id = chosen
        else:
            logger.info("La sala no trae deudor elegido: se usa %s", deudor_id)
    session = CallSession()

    # Crear STT, TTS y LLM en paralelo con la consulta del deudor: las credenciales
    # de Google tardan en resolverse y así no retrasan el inicio de la sesión.
    stt_provider, tts_provider, llm_provider = get_providers(config)
    # También en cada llamada: las líneas del arranque no llegan al archivo de log.
    for label, provider in (("STT", stt_provider), ("TTS", tts_provider), ("LLM", llm_provider)):
        logger.info("%s: %s", label, provider.describe())

    stt, tts, llm, _ = await asyncio.gather(
        asyncio.to_thread(stt_provider.create),
        asyncio.to_thread(tts_provider.create),
        asyncio.to_thread(llm_provider.create),
        session.load_debtor(deudor_id, config),
    )

    llm_monitor = LLMMonitor(llm, llm_provider)
    log_errors("STT", stt, stt_provider)
    log_errors("TTS", tts, tts_provider)

    if session.deudor_data:
        logger.info(
            "Deudor cargado: id=%s nombre=%s",
            session.deudor_data.get("id"),
            session.deudor_data.get("nombre"),
        )
    else:
        logger.warning("No se encontró información para deudor_id=%s", deudor_id)

    # 1. Instanciar el Agente (con deudor_data ya cargado o None)
    if session.deudor_data:
        agent = CobranzaAgent(session, config)
    else:
        logger.warning("Iniciando en modo degradado (deudor no encontrado)")
        agent = Agent(instructions="Informa amablemente que no tienes acceso a sus datos en este momento y despídete.")

    # 2. Configurar la Sesión
    agent_session = AgentSession(
        stt=stt,
        tts=tts,
        llm=llm,
        vad=ctx.proc.userdata["vad"],
        turn_handling=TurnHandlingOptions(
            # v1-mini corre en local y sin costo. Sin fijar la versión, en modo dev
            # se usaría el modelo de LiveKit Cloud, que tiene un límite mensual.
            turn_detection=inference.TurnDetector(version="v1-mini"),
            # Espera mínima tras la última palabra antes de cerrar el turno. Con la de
            # LiveKit (0,3 s) el texto del STT llegaba a veces después de cerrarlo.
            endpointing=dict(min_delay=config["agent"].get("endpointing_min_delay", 0.3)),
            interruption=dict(
                enabled=True,
                mode="adaptive",
                false_interruption_timeout=10.0,
            ),
            preemptive_generation=dict(
                enabled=config["agent"].get("preemptive_generation", False)
            ),
        ),
        aec_warmup_duration=None,
        # Un solo reintento: con los 3 por defecto, si Gemini no responde hay más de
        # 40 segundos de silencio antes de que el agente diga algo.
        conn_options=SessionConnectOptions(llm_conn_options=APIConnectOptions(max_retry=1)),
        # Los dos primeros son los que LiveKit aplica por defecto.
        tts_text_transforms=["filter_markdown", "filter_emoji", speak_amounts],
        userdata=session,
    )

    # --- Expediente para la página web ---
    max_discount = config["business"]["max_discount_percent"]
    pending_updates: set[asyncio.Task] = set()

    async def _publish_expediente() -> None:
        expediente = build_expediente(session, max_discount)
        try:
            await ctx.room.local_participant.set_attributes(
                {EXPEDIENTE_ATTRIBUTE: json.dumps(expediente, ensure_ascii=False)}
            )
            logger.info("Expediente enviado a la página: %s", describe_expediente(expediente))
        except Exception as e:
            logger.warning("No se pudo enviar el expediente a la página: %s", e)

    def publish_expediente() -> None:
        """Manda el expediente a la página. En la consola no hay página."""
        if CONSOLE_MODE:
            return
        task = asyncio.create_task(_publish_expediente())
        pending_updates.add(task)
        task.add_done_callback(pending_updates.discard)

    # --- Manejo de Eventos de la Sesión ---

    @agent_session.on("function_tools_executed")
    def _tools_executed(ev):
        for call, output in ev.zipped():
            tool_name = getattr(call, "name", "unknown")
            logger.info("Tool ejecutado: %s → %s", tool_name, output.output)

            if tool_name == "verify_identity":
                if session.identity_verified:
                    logger.info("Identidad verificada correctamente, con la deuda en la respuesta.")
                elif session.identity_attempts >= 3:
                    logger.warning("Máximo de intentos de verificación alcanzado.")
            elif tool_name == "get_debt_info":
                # Si no se pudo leer la deuda, dejarlo como error en el log.
                result = output.output if isinstance(output.output, dict) else {}
                if result.get("status") == "error":
                    logger.error("get_debt_info falló: %s", result.get("error"))
                else:
                    logger.info("Información de deuda recuperada correctamente.")
            elif tool_name == "escalate_to_human":
                session.escalated = True
                logger.warning("La sesión fue escalada a humano.")
        publish_expediente()

    @agent_session.on("conversation_item_added")
    def _turn_added(ev):
        item = ev.item
        if getattr(item, "type", None) != "message" or item.role not in ("user", "assistant"):
            return
        logger.info(
            describe_turn(
                item.role,
                item.text_content or "",
                dict(item.metrics or {}),
                verified=session.identity_verified,
                dni=(session.deudor_data or {}).get("dni"),
                interrupted=getattr(item, "interrupted", False),
            )
        )

    @agent_session.on("overlapping_speech")
    def _overlapping_speech(ev):
        logger.info(describe_overlap(ev.is_interruption, ev.agent_ended))

    @agent_session.on("agent_state_changed")
    def _agent_state(ev):
        logger.info("Agent state: %s → %s", ev.old_state, ev.new_state)

    @agent_session.on("close")
    def _session_closed(ev):
        logger.info(
            "Peticiones al LLM: %d con respuesta, %d con error",
            llm_monitor.answered, llm_monitor.failed,
        )
        # Al cerrar con error, indicar si LiveKit lo consideró recuperable.
        if ev.error:
            recoverable = getattr(ev.error, "recoverable", None)
            logger.error(
                "Sesión cerrada con error (recoverable=%s): %s — razón: %s",
                recoverable, ev.error, ev.reason,
            )
        else:
            logger.info("Sesión cerrada correctamente. Razón: %s", ev.reason)
        # Tras derivar o despedirse, el agente sale de la sala: en el Playground la
        # llamada termina. En la consola no: el micrófono y el altavoz de LiveKit
        # seguían enviando audio al bucle ya cerrado y salía «Event loop is closed».
        # Allí se cierran el micrófono y el altavoz, y el proceso sigue hasta Ctrl+C.
        if CONSOLE_MODE:
            release_console_audio()
            return
        if session.escalated:
            ctx.shutdown(reason="llamada derivada a un asesor humano")
        elif session.call_ended:
            ctx.shutdown(reason="llamada terminada por el agente")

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
    publish_expediente()



def worker_options() -> WorkerOptions:
    return WorkerOptions(
        entrypoint_fnc=entrypoint,
        prewarm_fnc=prewarm,
        # En modo dev, LiveKit no prepara nada hasta la primera llamada, y quien llama
        # espera a que carguen los módulos. Con uno preparado, carga antes de registrarse.
        num_idle_processes=1,
        # Una carga en frío tardó 12 s; el límite de LiveKit es 10.
        initialize_process_timeout=60.0,
    )


def use_utf8_output() -> None:
    """Escribe la consola en UTF-8.

    Cuando la salida va a una tubería, como con `pnpm dev:all`, Windows usa cp1252: las
    tildes llegan rotas y los caracteres que no caben salen como \\u2192.
    """
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


if __name__ == "__main__":
    use_utf8_output()
    config = initialize()
    if config is None:
        sys.exit(1)
    # LiveKit pone su propio formato de log al arrancar: quitar el de initialize()
    # para que cada línea salga una sola vez.
    root_logger = logging.getLogger()
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    # Cada prueba, en consola o desde la página, deja su propio archivo de log.
    if CONSOLE_MODE or DEV_MODE:
        prefix = "consola" if CONSOLE_MODE else "dev"
        print(f"Log de esta sesión: {open_session_log(prefix=prefix)}")
    agents.cli.run_app(worker_options())
