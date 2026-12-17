"""El expediente que el agente manda a la página: qué dice en cada paso y que nunca lleva el DNI."""

import json
from datetime import date, timedelta

from src.expediente import build_expediente, chosen_debtor, describe_expediente

MAX_DISCOUNT = 15.0


def in_days(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def test_chosen_debtor_uses_the_page_choice():
    assert chosen_debtor({"deudor_id": "deudor-002"}, "deudor-001") == "deudor-002"


def test_chosen_debtor_falls_back_without_a_valid_choice():
    assert chosen_debtor({}, "deudor-001") == "deudor-001"
    assert chosen_debtor({"deudor_id": "x' OR 1=1"}, "deudor-001") == "deudor-001"


def test_new_call_has_only_identity_pending(session):
    expediente = build_expediente(session, MAX_DISCOUNT)
    assert expediente == {
        "identidad": {"estado": "pendiente", "intentos_fallidos": 0},
        "deuda": None,
        "propuesta": None,
        "resultado": None,
        "terminada": False,
    }


async def test_failed_attempts_are_counted_and_debt_stays_hidden(logic):
    await logic.verify_identity_logic("0000")
    expediente = build_expediente(logic.session, MAX_DISCOUNT)
    assert expediente["identidad"] == {"estado": "pendiente", "intentos_fallidos": 1}
    assert expediente["deuda"] is None


async def test_three_failures_block_identity(logic):
    for _ in range(3):
        await logic.verify_identity_logic("0000")
    assert build_expediente(logic.session, MAX_DISCOUNT)["identidad"]["estado"] == "bloqueada"


async def test_verified_identity_shows_the_debt(logic):
    await logic.verify_identity_logic("4821")
    expediente = build_expediente(logic.session, MAX_DISCOUNT)
    assert expediente["identidad"]["estado"] == "verificada"
    assert expediente["deuda"] == {
        "monto_total": 850.0,
        "dias_mora": 15,
        "descuento_maximo_porcentaje": 15.0,
        "pago_total_con_descuento_maximo": 722.5,
    }


async def test_expediente_never_carries_the_dni(logic):
    await logic.verify_identity_logic("4821")
    await logic.propose_payment_plan_logic("3_cuotas", 283.33, 3, in_days(3), user_turn=1)
    await logic.confirm_payment_plan_logic(user_turn=2)
    assert "4821" not in json.dumps(build_expediente(logic.session, MAX_DISCOUNT))


async def test_proposal_is_pending_until_confirmed(verified):
    await verified.propose_payment_plan_logic("3_cuotas", 283.33, 3, in_days(3), user_turn=1)
    expediente = build_expediente(verified.session, MAX_DISCOUNT)
    assert expediente["propuesta"] == {
        "estado": "pendiente",
        "tipo_plan": "3_cuotas",
        "monto_cuota": 283.33,
        "num_cuotas": 3,
        "fecha_primer_pago": in_days(3),
    }
    assert expediente["resultado"] is None


async def test_confirmed_plan_is_the_result(verified):
    await verified.propose_payment_plan_logic("3_cuotas", 283.33, 3, in_days(3), user_turn=1)
    result = await verified.confirm_payment_plan_logic(user_turn=2)
    expediente = build_expediente(verified.session, MAX_DISCOUNT)
    assert expediente["propuesta"]["estado"] == "registrada"
    assert expediente["resultado"] == {"tipo": "acuerdo", "acuerdo_id": result["acuerdo_id"]}


async def test_cancelled_agreement_clears_the_result(verified):
    await verified.propose_payment_plan_logic("3_cuotas", 283.33, 3, in_days(3), user_turn=1)
    await verified.confirm_payment_plan_logic(user_turn=2)
    await verified.cancel_payment_plan_logic()
    expediente = build_expediente(verified.session, MAX_DISCOUNT)
    assert expediente["propuesta"] is None
    assert expediente["resultado"] is None


async def test_scheduled_callback_is_the_result(verified):
    await verified.schedule_callback_logic(in_days(2), "Lo está evaluando")
    assert build_expediente(verified.session, MAX_DISCOUNT)["resultado"] == {
        "tipo": "llamada_programada",
        "fecha": in_days(2),
        "motivo": "Lo está evaluando",
    }


async def test_escalation_ends_the_call(logic):
    await logic.escalate_to_human_logic("Pide hablar con una persona")
    expediente = build_expediente(logic.session, MAX_DISCOUNT)
    assert expediente["resultado"] == {"tipo": "derivacion", "motivo": "Pide hablar con una persona"}
    assert expediente["terminada"] is True


async def test_expediente_summary_for_the_log(verified):
    await verified.propose_payment_plan_logic("3_cuotas", 283.33, 3, in_days(3), user_turn=1)
    result = await verified.confirm_payment_plan_logic(user_turn=2)
    assert describe_expediente(build_expediente(verified.session, MAX_DISCOUNT)) == (
        f"identidad=verificada, deuda=sí, propuesta=registrada, "
        f"resultado=acuerdo {result['acuerdo_id']}, terminada=no"
    )
