"""Reglas de negocio de src/tools_logic.py (RF-NEG-1 a RF-NEG-5)."""

import logging
from datetime import date, timedelta

import pytest


def in_days(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


# --- Verificación de identidad ---


@pytest.mark.parametrize("digits", ["4821", "4 8 2 1", "4-8-2-1", "el 4821"])
async def test_verify_identity_accepts_correct_dni(logic, digits):
    result = await logic.verify_identity_logic(digits)
    assert result == {"status": "ok", "verified": True}
    assert logic.session.identity_verified


@pytest.mark.parametrize("digits", ["0000", "", "482", "no lo sé"])
async def test_verify_identity_rejects_wrong_dni(logic, digits):
    result = await logic.verify_identity_logic(digits)
    assert result["verified"] is False
    assert result["attempts_remaining"] == 2
    assert not logic.session.identity_verified


async def test_verify_identity_asks_to_escalate_on_third_failure(logic):
    results = [await logic.verify_identity_logic("0000") for _ in range(3)]
    assert [r["must_escalate"] for r in results] == [False, False, True]
    assert results[-1]["attempts_remaining"] == 0


async def test_verify_identity_is_idempotent_once_verified(logic):
    await logic.verify_identity_logic("4821")
    assert (await logic.verify_identity_logic("0000"))["verified"] is True
    assert logic.session.identity_attempts == 0


async def test_verify_identity_fails_without_debtor(logic):
    logic.session.deudor_data = None
    assert (await logic.verify_identity_logic("4821"))["verified"] is False


async def test_verify_identity_blocks_after_three_failures(logic):
    for _ in range(3):
        await logic.verify_identity_logic("0000")
    assert (await logic.verify_identity_logic("4821"))["verified"] is False


async def test_verify_identity_blocked_asks_to_escalate_without_counting(logic):
    for _ in range(3):
        await logic.verify_identity_logic("0000")
    result = await logic.verify_identity_logic("4821")
    assert result["blocked"] is True
    assert result["must_escalate"] is True
    assert logic.session.identity_attempts == 3
    assert (await logic.get_debt_info_logic())["status"] == "error"


async def test_verify_identity_does_not_log_dni(logic, caplog):
    with caplog.at_level(logging.DEBUG):
        await logic.verify_identity_logic("4821")
    assert "4821" not in caplog.text


# --- Nada financiero sin verificar la identidad ---


async def test_financial_tools_require_verified_identity(logic, query):
    results = [
        await logic.get_debt_info_logic(),
        await logic.calculate_discount_logic(10),
        await logic.register_payment_plan_logic("3_cuotas", 283.33, 3, in_days(1)),
    ]
    for result in results:
        assert result == {"status": "error", "error": "Identidad no verificada."}
    assert query("SELECT * FROM acuerdos") == []


async def test_get_debt_info_returns_debt_without_dni(verified):
    result = await verified.get_debt_info_logic()
    assert result["status"] == "ok"
    assert result["monto_total"] == 850.0
    assert result["dias_mora"] == 15
    assert "dni" not in result


# --- Descuentos ---


@pytest.mark.parametrize(
    ("percent", "discount", "final"), [(0, 0.0, 850.0), (10, 85.0, 765.0), (15, 127.5, 722.5)]
)
async def test_calculate_discount(verified, percent, discount, final):
    result = await verified.calculate_discount_logic(percent)
    assert result["status"] == "ok"
    assert result["descuento_aplicado"] == discount
    assert result["monto_final"] == final


async def test_calculate_discount_rejects_above_maximum(verified):
    assert (await verified.calculate_discount_logic(15.01))["status"] == "error"


async def test_calculate_discount_rejects_negative(verified):
    assert (await verified.calculate_discount_logic(-10))["status"] == "error"


# --- Acuerdos de pago ---


@pytest.mark.parametrize(
    ("plan", "amount", "installments"),
    [
        ("pago_total", 722.5, 1),
        ("3_cuotas", 283.33, 3),
        ("6_cuotas", 141.67, 6),
        ("promesa_pago", 850.0, 1),
    ],
)
async def test_register_payment_plan_saves_agreement(verified, query, plan, amount, installments):
    result = await verified.register_payment_plan_logic(plan, amount, installments, in_days(1))
    assert result["status"] == "ok"
    assert query(
        "SELECT id, deudor_id, tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago FROM acuerdos"
    ) == [(result["acuerdo_id"], "deudor-001", plan, amount, installments, in_days(1))]


@pytest.mark.parametrize(
    ("plan", "amount", "installments", "when"),
    [
        pytest.param("12_cuotas", 70.83, 12, in_days(1), id="plan desconocido"),
        pytest.param("3_cuotas", 0, 3, in_days(1), id="monto cero"),
        pytest.param("3_cuotas", -1, 3, in_days(1), id="monto negativo"),
        pytest.param("pago_total", 722.5, 2, in_days(1), id="pago_total con 2 cuotas"),
        pytest.param("3_cuotas", 283.33, 6, in_days(1), id="3_cuotas con 6 cuotas"),
        pytest.param("6_cuotas", 141.67, 3, in_days(1), id="6_cuotas con 3 cuotas"),
        pytest.param("promesa_pago", 850, 2, in_days(1), id="promesa con 2 cuotas"),
        pytest.param("3_cuotas", 283.33, 3, "mañana", id="fecha no ISO"),
    ],
)
async def test_register_payment_plan_rejects_invalid(
    verified, query, plan, amount, installments, when
):
    result = await verified.register_payment_plan_logic(plan, amount, installments, when)
    assert result["status"] == "error"
    assert query("SELECT * FROM acuerdos") == []


async def test_promise_respects_maximum_days(verified):
    late = await verified.register_payment_plan_logic("promesa_pago", 850, 1, in_days(16))
    on_time = await verified.register_payment_plan_logic("promesa_pago", 850, 1, in_days(15))
    assert (late["status"], on_time["status"]) == ("error", "ok")


async def test_register_payment_plan_twice_saves_once(verified, query):
    args = ("3_cuotas", 283.33, 3, in_days(1))
    first = await verified.register_payment_plan_logic(*args)
    second = await verified.register_payment_plan_logic(*args)
    assert second == {"status": "ok", "acuerdo_id": first["acuerdo_id"], "duplicate": True}
    assert query("SELECT COUNT(*) FROM acuerdos") == [(1,)]


async def test_register_payment_plan_twice_later_saves_once(verified, query):
    args = ("3_cuotas", 283.33, 3, in_days(1))
    await verified.register_payment_plan_logic(*args)
    query("UPDATE acuerdos SET created_at = '2000-01-01T00:00:00'")
    await verified.register_payment_plan_logic(*args)
    assert query("SELECT COUNT(*) FROM acuerdos") == [(1,)]


async def test_register_payment_plan_rejects_amount_that_does_not_match_debt(verified):
    result = await verified.register_payment_plan_logic("3_cuotas", 1.0, 3, in_days(1))
    assert result["status"] == "error"


@pytest.mark.parametrize(
    ("plan", "amount", "installments"),
    [
        pytest.param("pago_total", 850.0, 1, id="pago total sin descuento"),
        pytest.param("pago_total", 765.0, 1, id="pago total con 10%"),
        pytest.param("3_cuotas", 283.34, 3, id="cuota redondeada hacia arriba"),
    ],
)
async def test_register_payment_plan_accepts_amounts_that_match_debt(
    verified, plan, amount, installments
):
    result = await verified.register_payment_plan_logic(plan, amount, installments, in_days(1))
    assert result["status"] == "ok"


@pytest.mark.parametrize(
    ("plan", "amount", "installments", "hint"),
    [
        pytest.param("pago_total", 700.0, 1, "722.50", id="descuento mayor al máximo"),
        pytest.param("pago_total", 900.0, 1, "850.00", id="más que la deuda"),
        pytest.param("3_cuotas", 240.83, 3, "283.33", id="cuotas con descuento"),
        pytest.param("6_cuotas", 283.33, 6, "141.67", id="cuota de otro plan"),
        pytest.param("promesa_pago", 722.5, 1, "850.00", id="promesa con descuento"),
    ],
)
async def test_register_payment_plan_error_gives_the_right_amount(
    verified, query, plan, amount, installments, hint
):
    result = await verified.register_payment_plan_logic(plan, amount, installments, in_days(1))
    assert result["status"] == "error"
    assert hint in result["error"]
    assert query("SELECT * FROM acuerdos") == []


async def test_register_payment_plan_accepts_today(verified):
    result = await verified.register_payment_plan_logic("3_cuotas", 283.33, 3, in_days(0))
    assert result["status"] == "ok"


async def test_register_payment_plan_rejects_past_date(verified):
    result = await verified.register_payment_plan_logic("3_cuotas", 283.33, 3, in_days(-1))
    assert result["status"] == "error"


# --- Devolución de llamada ---


async def test_schedule_callback_twice_saves_once(logic, query):
    first = await logic.schedule_callback_logic(in_days(1), "Lo está evaluando")
    second = await logic.schedule_callback_logic(in_days(1), "Lo está evaluando")
    assert first["status"] == "ok"
    assert second["duplicate"] is True
    assert query("SELECT deudor_id, fecha, motivo FROM callbacks") == [
        ("deudor-001", in_days(1), "Lo está evaluando")
    ]


async def test_schedule_callback_rejects_non_iso_date(logic, query):
    result = await logic.schedule_callback_logic("Tuesday, 07 de April", "Evaluar")
    assert result["status"] == "error"
    assert query("SELECT * FROM callbacks") == []


async def test_schedule_callback_rejects_past_date(logic):
    assert (await logic.schedule_callback_logic(in_days(-1), "Evaluar"))["status"] == "error"


async def test_schedule_callback_twice_later_saves_once(logic, query):
    await logic.schedule_callback_logic(in_days(1), "Lo está evaluando")
    query("UPDATE callbacks SET created_at = '2000-01-01T00:00:00'")
    await logic.schedule_callback_logic(in_days(1), "Lo está evaluando")
    assert query("SELECT COUNT(*) FROM callbacks") == [(1,)]


# --- Derivación ---


async def test_escalate_to_human_marks_session(logic):
    result = await logic.escalate_to_human_logic("Menciona a su abogado")
    assert result == {"status": "ok", "escalado": True, "motivo": "Menciona a su abogado"}
    assert logic.session.escalated
