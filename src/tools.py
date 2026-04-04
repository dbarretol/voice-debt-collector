"""
tools.py — Tools del LLM

Funciones asíncronas que el LLM puede invocar durante una sesión de cobranza.
Todas retornan dict. En caso de error retornan {"error": str}.

El deudor_id nunca se acepta como parámetro del LLM — se obtiene siempre
desde la sesión activa via context.userdata, evitando que el LLM lo confunda
con datos que el usuario proporciona en la llamada.
"""

import asyncio
import logging
import sqlite3
import time
from datetime import date, datetime, timedelta
from functools import wraps

from livekit.agents import RunContext

from src.session import CallSession

logger = logging.getLogger("agente-cobranzas")

DB_PATH = "data/deudores.db"

def trace_tool(fnc):
    @wraps(fnc)
    async def wrapper(*args, **kwargs):
        start_time = time.perf_counter()
        tool_name = fnc.__name__
        logger.info(">>> Iniciando tool: %s", tool_name)
        try:
            result = await fnc(*args, **kwargs)
            duration = (time.perf_counter() - start_time) * 1000
            logger.info("<<< Tool %s completada en %.2fms", tool_name, duration)
            return result
        except Exception as e:
            duration = (time.perf_counter() - start_time) * 1000
            logger.error("!!! Tool %s falló tras %.2fms: %s", tool_name, duration, e)
            raise
    return wrapper

def _get_session(context: RunContext) -> CallSession:
    """Obtiene la CallSession desde el userdata del contexto."""
    return context.userdata

@trace_tool
async def verify_identity(context: RunContext, dni_digits: str) -> dict:
    """
    Verifica la identidad del deudor comparando los últimos 4 dígitos del DNI.
    """
    session = _get_session(context)
    expected = session.deudor_data.get("dni") if session.deudor_data else None

    # Normalizar: solo dígitos, últimos 4
    provided = "".join(filter(str.isdigit, dni_digits))[-4:]

    if expected and provided == expected:
        session.identity_verified = True
        logger.info("Identidad verificada exitosamente para: %s", session.deudor_id)
        
        # Intentar actualizar las instrucciones del agente si están disponibles en esta versión del SDK
        try:
            from src.prompt import build_system_prompt
            new_prompt = build_system_prompt(session)
            # En algunas versiones de livekit-agents, las instrucciones se actualizan en el objeto llm o agent_session
            if hasattr(context, "agent") and context.agent:
                context.agent.instructions = new_prompt
                logger.debug("Prompt actualizado en context.agent")
            else:
                # Fallback: el LLM suele recibir el prompt actualizado en el siguiente turno si es dinámico,
                # pero aquí forzamos el log para saber que no pudimos inyectarlo directamente.
                logger.warning("No se pudo inyectar el prompt directamente (context.agent no disponible)")
        except Exception as e:
            logger.debug("Error no crítico al intentar actualizar prompt: %s", e)
            
        return {"verified": True}
    else:
        attempts = session.record_failed_attempt()
        logger.warning(
            "Fallo de verificación: deudor=%s, intento=%d", session.deudor_id, attempts
        )
        return {"verified": False, "attempts": attempts}

@trace_tool
async def get_debt_info(context: RunContext) -> dict:
    """
    Retorna la información de deuda del deudor actual.

    Solo invocar DESPUÉS de que verify_identity haya retornado {"verified": True}.

    Returns:
        dict con nombre, monto_total, dias_mora, intentos_contacto, ultimo_pago
        o {"error": str} si ocurre algún problema.
    """
    session = _get_session(context)
    if not session:
        logger.error("No se encontró sesión en el contexto de la tool")
        return {"error": "Error interno: sesión no encontrada."}

    logger.info("Solicitud de información de deuda para deudor: %s", session.deudor_id)

    if not session.identity_verified:
        logger.warning("Intento de consulta de deuda sin verificación: %s", session.deudor_id)
        return {"error": "Identidad no verificada. Debes verificar la identidad antes de consultar la deuda."}

    deudor_id = session.deudor_id

    def _query_db():
        conn = None
        try:
            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT nombre, monto_total, dias_mora, intentos_contacto, ultimo_pago "
                "FROM deudores WHERE id = ?",
                (deudor_id,),
            )
            return cursor.fetchone()
        finally:
            if conn:
                conn.close()

    try:
        row = await asyncio.to_thread(_query_db)
        if row is None:
            logger.error("Deudor no encontrado en DB: %s", deudor_id)
            return {"error": f"No se encontró deudor con id '{deudor_id}'"}

        data = {
            "nombre": row["nombre"],
            "monto_total": row["monto_total"],
            "dias_mora": row["dias_mora"],
            "intentos_contacto": row["intentos_contacto"],
            "ultimo_pago": row["ultimo_pago"],
        }
        logger.info("Información de deuda obtenida exitosamente para: %s", deudor_id)
        return data
    except Exception as e:
        logger.exception("Error al consultar la base de datos para deudor: %s", deudor_id)
        return {"error": str(e)}


@trace_tool
async def calculate_discount(
    context: RunContext, monto_total: float, porcentaje_descuento: float
) -> dict:
    """
    Calcula el monto con descuento aplicando un porcentaje sobre el monto total.

    Valida que el porcentaje no supere el 15%.
    SIEMPRE invocar esta tool antes de comunicar verbalmente cualquier monto con descuento.

    Args:
        monto_total: Monto total de la deuda sin descuento.
        porcentaje_descuento: Porcentaje de descuento a aplicar (máximo 15.0).

    Returns:
        dict con monto_original, descuento_aplicado y monto_final
        o {"error": str} si el porcentaje supera el máximo permitido.
    """
    if porcentaje_descuento > 15.0:
        return {"error": "El descuento máximo permitido es 15%"}

    descuento_aplicado = monto_total * (porcentaje_descuento / 100)
    monto_final = monto_total - descuento_aplicado

    return {
        "monto_original": monto_total,
        "descuento_aplicado": round(descuento_aplicado, 2),
        "monto_final": round(monto_final, 2),
    }


VALID_PAYMENT_PLANS = ["pago_total", "3_cuotas", "6_cuotas", "promesa_pago"]
PROMISE_MAX_DAYS = 15


@trace_tool
async def register_payment_plan(
    context: RunContext,
    tipo_plan: str,
    monto_cuota: float,
    num_cuotas: int,
    fecha_primer_pago: str,
) -> dict:
    """
    Registra un acuerdo de pago en la tabla `acuerdos`.

    Solo invocar después de que el deudor haya confirmado verbalmente el acuerdo
    y la identidad esté verificada.

    Args:
        tipo_plan: Plan de pago acordado. Valores: pago_total, 3_cuotas, 6_cuotas, promesa_pago.
        monto_cuota: Monto de cada cuota en la moneda local.
        num_cuotas: Número total de cuotas del plan.
        fecha_primer_pago: Fecha del primer pago en formato ISO 8601 (YYYY-MM-DD).

    Returns:
        dict con acuerdo_id y datos del acuerdo
        o {"error": str} si la validación falla o hay error de BD.
    """
    session = _get_session(context)
    if not session.identity_verified:
        return {"error": "Identidad no verificada."}

    deudor_id = session.deudor_id

    if tipo_plan not in VALID_PAYMENT_PLANS:
        return {
            "error": (
                f"tipo_plan '{tipo_plan}' no es válido. "
                f"Valores permitidos: {', '.join(VALID_PAYMENT_PLANS)}"
            )
        }

    if tipo_plan == "promesa_pago":
        try:
            fecha_dt = date.fromisoformat(fecha_primer_pago)
        except ValueError:
            return {"error": "fecha_primer_pago debe estar en formato ISO 8601 (YYYY-MM-DD)"}

        max_fecha = date.today() + timedelta(days=PROMISE_MAX_DAYS)
        if fecha_dt > max_fecha:
            return {
                "error": (
                    f"Para promesa_pago, la fecha no puede superar "
                    f"{PROMISE_MAX_DAYS} días desde hoy ({max_fecha.isoformat()})"
                )
            }

    def _insert_acuerdo():
        conn = None
        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            created_at = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")
            cursor.execute(
                "INSERT INTO acuerdos "
                "(deudor_id, tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (deudor_id, tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago, created_at),
            )
            conn.commit()
            return cursor.lastrowid
        finally:
            if conn:
                conn.close()

    try:
        acuerdo_id = await asyncio.to_thread(_insert_acuerdo)
        return {
            "acuerdo_id": acuerdo_id,
            "deudor_id": deudor_id,
            "tipo_plan": tipo_plan,
            "monto_cuota": monto_cuota,
            "num_cuotas": num_cuotas,
            "fecha_primer_pago": fecha_primer_pago,
        }
    except Exception as e:
        logger.exception("Error al registrar plan de pago para deudor: %s", deudor_id)
        return {"error": str(e)}


@trace_tool
async def schedule_callback(context: RunContext, fecha: str, motivo: str) -> dict:
    """
    Registra una solicitud de callback en la tabla `callbacks`.

    Invocar cuando el deudor solicita ser contactado en una fecha posterior.

    Args:
        fecha: Fecha y hora del callback en formato ISO 8601.
        motivo: Motivo o razón del callback solicitado por el deudor.

    Returns:
        dict con callback_id, deudor_id, fecha y motivo
        o {"error": str} si la inserción falla.
    """
    session = _get_session(context)
    deudor_id = session.deudor_id

    def _insert_callback():
        conn = None
        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            created_at = datetime.utcnow().isoformat()
            cursor.execute(
                "INSERT INTO callbacks (deudor_id, fecha, motivo, created_at) VALUES (?, ?, ?, ?)",
                (deudor_id, fecha, motivo, created_at),
            )
            conn.commit()
            return cursor.lastrowid
        finally:
            if conn:
                conn.close()

    try:
        callback_id = await asyncio.to_thread(_insert_callback)
        return {
            "callback_id": callback_id,
            "deudor_id": deudor_id,
            "fecha": fecha,
            "motivo": motivo,
        }
    except Exception as e:
        logger.exception("Error al programar callback para deudor: %s", deudor_id)
        return {"error": str(e)}


@trace_tool
async def escalate_to_human(context: RunContext, motivo: str) -> dict:
    """
    Escala la llamada a un agente humano.

    Invocar INMEDIATAMENTE si el deudor menciona: abogado, representante legal,
    demanda, acción judicial, denuncia, regulador, o cualquier amenaza legal.
    No solicitar confirmación al deudor antes de invocar esta tool.

    Args:
        motivo: Razón del escalado (palabras o frase que activó el trigger).

    Returns:
        dict con escalado=True y motivo registrado.
    """
    session = _get_session(context)
    logger.warning("Escalado a humano — deudor: %s, motivo: %s", session.deudor_id, motivo)
    return {"escalado": True, "motivo": motivo}
