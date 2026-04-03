"""
tools.py — Tools del LLM

Funciones asíncronas que el LLM puede invocar durante una sesión de cobranza.
Todas retornan dict. En caso de error retornan {"error": str}.

Cada función recibe `context: RunContext` como primer parámetro, requerido
por el SDK de LiveKit Agents para tools programáticas (function_tool).
"""

import sqlite3
from datetime import date, datetime, timedelta

from livekit.agents import RunContext

DB_PATH = "data/deudores.db"


async def get_debt_info(context: RunContext, deudor_id: str) -> dict:
    """
    Consulta la tabla `deudores` y retorna la información de deuda del deudor.

    Abre y cierra la conexión SQLite dentro de la función (req. 6.3).
    Usa parámetros posicionales ? para prevenir SQL injection (req. 6.4).

    Args:
        deudor_id: Identificador único del deudor a consultar.

    Returns:
        dict con nombre, monto_total, dias_mora, intentos_contacto, ultimo_pago
        o {"error": str} si ocurre algún problema (req. 6.5).
    """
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
        row = cursor.fetchone()
        if row is None:
            return {"error": f"No se encontró deudor con id '{deudor_id}'"}
        return {
            "nombre": row["nombre"],
            "monto_total": row["monto_total"],
            "dias_mora": row["dias_mora"],
            "intentos_contacto": row["intentos_contacto"],
            "ultimo_pago": row["ultimo_pago"],
        }
    except Exception as e:
        return {"error": str(e)}
    finally:
        if conn:
            conn.close()


async def calculate_discount(
    context: RunContext, monto_total: float, porcentaje_descuento: float
) -> dict:
    """
    Calcula el monto con descuento aplicando un porcentaje sobre el monto total.

    Valida que el porcentaje no supere el 15% (req. 7.3).
    Siempre invocar esta tool antes de comunicar verbalmente cualquier monto con descuento.

    Args:
        monto_total: Monto total de la deuda sin descuento.
        porcentaje_descuento: Porcentaje de descuento a aplicar (máximo 15.0).

    Returns:
        dict con monto_original, descuento_aplicado y monto_final (req. 7.4)
        o {"error": str} si el porcentaje supera el máximo permitido (req. 7.3).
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


async def register_payment_plan(
    context: RunContext,
    deudor_id: str,
    tipo_plan: str,
    monto_cuota: float,
    num_cuotas: int,
    fecha_primer_pago: str,
) -> dict:
    """
    Registra un acuerdo de pago en la tabla `acuerdos`.

    Solo invocar después de que el deudor haya confirmado verbalmente el acuerdo.
    Valida tipo_plan contra la lista de planes válidos (req. 8.3).
    Para promesa_pago, valida que fecha_primer_pago no supere 15 días (req. 8.4).

    Args:
        deudor_id: Identificador único del deudor.
        tipo_plan: Plan de pago acordado. Valores: pago_total, 3_cuotas, 6_cuotas, promesa_pago.
        monto_cuota: Monto de cada cuota en la moneda local.
        num_cuotas: Número total de cuotas del plan.
        fecha_primer_pago: Fecha del primer pago en formato ISO 8601 (YYYY-MM-DD).

    Returns:
        dict con acuerdo_id y datos del acuerdo (req. 8.7)
        o {"error": str} si la validación falla o hay error de BD (req. 8.5, 8.6).
    """
    # Validar tipo_plan (req. 8.3, 8.5)
    if tipo_plan not in VALID_PAYMENT_PLANS:
        return {
            "error": (
                f"tipo_plan '{tipo_plan}' no es válido. "
                f"Valores permitidos: {', '.join(VALID_PAYMENT_PLANS)}"
            )
        }

    # Validar fecha para promesa_pago (req. 8.4, 8.6)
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
        acuerdo_id = cursor.lastrowid
        return {
            "acuerdo_id": acuerdo_id,
            "deudor_id": deudor_id,
            "tipo_plan": tipo_plan,
            "monto_cuota": monto_cuota,
            "num_cuotas": num_cuotas,
            "fecha_primer_pago": fecha_primer_pago,
        }
    except Exception as e:
        return {"error": str(e)}
    finally:
        if conn:
            conn.close()


async def schedule_callback(
    context: RunContext, deudor_id: str, fecha: str, motivo: str
) -> dict:
    """
    Registra una solicitud de callback en la tabla `callbacks`.

    Invocar cuando el deudor solicita ser contactado en una fecha posterior.

    Args:
        deudor_id: Identificador único del deudor.
        fecha: Fecha y hora del callback en formato ISO 8601.
        motivo: Motivo o razón del callback solicitado por el deudor.

    Returns:
        dict con callback_id, deudor_id, fecha y motivo (req. 9.4)
        o {"error": str} si la inserción falla (req. 9.5).
    """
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
        callback_id = cursor.lastrowid
        return {
            "callback_id": callback_id,
            "deudor_id": deudor_id,
            "fecha": fecha,
            "motivo": motivo,
        }
    except Exception as e:
        return {"error": str(e)}
    finally:
        if conn:
            conn.close()


async def escalate_to_human(context: RunContext, deudor_id: str, motivo: str) -> dict:
    """
    Escala la llamada a un agente humano.

    Invocar INMEDIATAMENTE si el deudor menciona: abogado, representante legal,
    demanda, acción judicial, denuncia, regulador, o cualquier amenaza legal.
    No solicitar confirmación al deudor antes de invocar esta tool.

    Args:
        deudor_id: Identificador único del deudor.
        motivo: Razón del escalado (palabras o frase que activó el trigger).

    Returns:
        dict con escalado=True y motivo registrado (req. 10.3).
    """
    return {"escalado": True, "motivo": motivo}
