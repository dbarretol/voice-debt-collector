"""El expediente de la llamada, para la página web.

La página elige al deudor con un atributo del participante, y el agente le manda el
expediente como atributo propio: un JSON con lo que se sabe en cada paso. Nunca
lleva el DNI.
"""

import re

from src.session import CallSession
from src.tools_logic import MAX_IDENTITY_ATTEMPTS

# Atributo del participante con el deudor que se eligió en la página.
DEBTOR_ATTRIBUTE = "deudor_id"
# Atributo del agente con el expediente en JSON.
EXPEDIENTE_ATTRIBUTE = "expediente"

DEBTOR_ID_PATTERN = re.compile(r"deudor-\d{3}")


def chosen_debtor(attributes: dict[str, str], default: str) -> str:
    """El deudor que eligió la página, o `default` si no eligió ninguno o el valor no es válido.

    Desde la consola o el Playground de LiveKit no llega ningún atributo.
    """
    value = (attributes or {}).get(DEBTOR_ATTRIBUTE, "")
    return value if DEBTOR_ID_PATTERN.fullmatch(value) else default


def _plan(plan: dict) -> dict:
    return {
        "tipo_plan": plan["tipo_plan"],
        "monto_cuota": plan["monto_cuota"],
        "num_cuotas": plan["num_cuotas"],
        "fecha_primer_pago": plan["fecha_primer_pago"],
    }


def describe_expediente(expediente: dict) -> str:
    """El expediente en una línea, para el log: «identidad=verificada, deuda=sí, ...»."""
    propuesta = expediente["propuesta"]
    resultado = expediente["resultado"]
    if resultado is None:
        resultado_text = "ninguno"
    elif resultado["tipo"] == "acuerdo":
        resultado_text = f"acuerdo {resultado['acuerdo_id']}"
    else:
        resultado_text = resultado["tipo"]
    return (
        f"identidad={expediente['identidad']['estado']}, "
        f"deuda={'sí' if expediente['deuda'] else 'no'}, "
        f"propuesta={propuesta['estado'] if propuesta else 'ninguna'}, "
        f"resultado={resultado_text}, terminada={'sí' if expediente['terminada'] else 'no'}"
    )


def build_expediente(session: CallSession, max_discount: float) -> dict:
    """Lo que la página muestra en cada paso: identidad, deuda, propuesta y resultado.

    La deuda solo va cuando la identidad está verificada, como en la llamada.
    """
    if session.identity_verified:
        identidad = "verificada"
    elif session.identity_attempts >= MAX_IDENTITY_ATTEMPTS:
        identidad = "bloqueada"
    else:
        identidad = "pendiente"

    deuda = None
    data = session.deudor_data
    if session.identity_verified and data:
        total = float(data["monto_total"])
        deuda = {
            "monto_total": total,
            "dias_mora": data.get("dias_mora"),
            "descuento_maximo_porcentaje": max_discount,
            "pago_total_con_descuento_maximo": round(total * (1 - max_discount / 100), 2),
        }

    propuesta = None
    if session.agreement:
        propuesta = {"estado": "registrada", **_plan(session.agreement)}
    elif session.pending_plan:
        propuesta = {"estado": "pendiente", **_plan(session.pending_plan)}

    resultado = None
    if session.escalated:
        resultado = {"tipo": "derivacion", "motivo": session.escalation_reason or ""}
    elif session.agreement and session.agreement_id is not None:
        resultado = {"tipo": "acuerdo", "acuerdo_id": session.agreement_id}
    elif session.callback:
        resultado = {"tipo": "llamada_programada", **session.callback}

    return {
        "identidad": {"estado": identidad, "intentos_fallidos": session.identity_attempts},
        "deuda": deuda,
        "propuesta": propuesta,
        "resultado": resultado,
        "terminada": session.call_ended or session.escalated,
    }
