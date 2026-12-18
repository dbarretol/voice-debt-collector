"""Reglas de negocio de src/tools_logic.py (RF-NEG-1 a RF-NEG-5)."""

import logging
from datetime import date, timedelta

import pytest

from src.tools_logic import reads_summary


def in_days(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


async def register(logic, *plan) -> dict:
    """Propone el acuerdo en un turno y lo confirma en el siguiente, como el deudor."""
    proposal = await logic.propose_payment_plan_logic(*plan, user_turn=1)
    if proposal["status"] != "ok":
        return proposal
    return await logic.confirm_payment_plan_logic(user_turn=2)


# --- Verificación de identidad ---


@pytest.mark.parametrize("digits", ["4821", "4 8 2 1", "4-8-2-1", "el 4821"])
async def test_verify_identity_accepts_correct_dni(logic, digits):
    result = await logic.verify_identity_logic(digits)
    assert result["status"] == "ok"
    assert result["verified"] is True
    assert logic.session.identity_verified


async def test_verify_identity_returns_the_debt_without_dni(logic):
    """Con la deuda en la misma respuesta, el LLM no necesita otra petición para leerla."""
    result = await logic.verify_identity_logic("4821")
    assert result["deuda"]["monto_total"] == 850.0
    assert result["deuda"]["pago_total_con_descuento_maximo"] == 722.5
    assert "dni" not in result["deuda"]
    assert logic.session.debt_info_retrieved


async def test_failed_verification_returns_no_debt(logic):
    assert "deuda" not in await logic.verify_identity_logic("0000")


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
        await register(logic, "3_cuotas", 283.33, 3, in_days(1)),
        await logic.confirm_payment_plan_logic(user_turn=2),
        await logic.cancel_payment_plan_logic(),
    ]
    for result in results:
        assert result == {"status": "error", "error": "Identidad no verificada."}
    assert query("SELECT * FROM acuerdos") == []


async def test_get_debt_info_returns_debt_without_dni(verified):
    result = await verified.get_debt_info_logic()
    assert result["status"] == "ok"
    assert result["monto_total"] == 850.0
    assert result["dias_mora"] == 15
    assert result["pago_total_con_descuento_maximo"] == 722.5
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
async def test_payment_plan_saves_agreement(verified, query, plan, amount, installments):
    result = await register(verified, plan, amount, installments, in_days(1))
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
async def test_payment_plan_rejects_invalid(
    verified, query, plan, amount, installments, when
):
    result = await register(verified, plan, amount, installments, when)
    assert result["status"] == "error"
    assert query("SELECT * FROM acuerdos") == []


async def test_promise_respects_maximum_days(verified):
    late = await register(verified, "promesa_pago", 850, 1, in_days(16))
    on_time = await register(verified, "promesa_pago", 850, 1, in_days(15))
    assert (late["status"], on_time["status"]) == ("error", "ok")
    assert in_days(15) in late["error"]


async def test_discounted_payment_respects_maximum_days(verified):
    late = await register(verified, "pago_total", 722.5, 1, in_days(8))
    on_time = await register(verified, "pago_total", 722.5, 1, in_days(7))
    assert (late["status"], on_time["status"]) == ("error", "ok")
    assert in_days(7) in late["error"]


async def test_full_payment_without_discount_has_no_maximum_days(verified):
    assert (await register(verified, "pago_total", 850.0, 1, in_days(60)))["status"] == "ok"


# --- Confirmación, cambio y anulación ---


async def test_proposal_saves_nothing_and_returns_a_summary(verified, query):
    result = await verified.propose_payment_plan_logic(
        "3_cuotas", 283.33, 3, "2027-01-16", user_turn=1
    )
    assert result["status"] == "ok"
    assert result["pendiente_de_confirmacion"] is True
    assert result["resumen"] == (
        "3 cuotas de 283.33 soles cada una; la primera, el sábado 16 de enero de 2027"
    )
    assert query("SELECT * FROM acuerdos") == []


async def test_confirmation_in_the_same_turn_is_rejected(verified, query):
    await verified.propose_payment_plan_logic("3_cuotas", 283.33, 3, in_days(1), user_turn=1)
    result = await verified.confirm_payment_plan_logic(user_turn=1)
    assert result["status"] == "error"
    assert "no respondió" in result["error"]
    assert query("SELECT * FROM acuerdos") == []
    # Tras la respuesta del deudor sí se registra.
    assert (await verified.confirm_payment_plan_logic(user_turn=2))["status"] == "ok"


async def test_confirmation_without_proposal_is_rejected(verified, query):
    result = await verified.confirm_payment_plan_logic(user_turn=5)
    assert result["status"] == "error"
    assert query("SELECT * FROM acuerdos") == []


async def test_repeated_confirmation_keeps_one_agreement(verified, query):
    first = await register(verified, "3_cuotas", 283.33, 3, in_days(1))
    again = await verified.confirm_payment_plan_logic(user_turn=3)
    assert again == {"status": "ok", "acuerdo_id": first["acuerdo_id"], "ya_registrado": True}
    assert query("SELECT COUNT(*) FROM acuerdos") == [(1,)]


async def test_new_proposal_replaces_the_pending_one(verified, query):
    await verified.propose_payment_plan_logic("6_cuotas", 141.67, 6, in_days(1), user_turn=1)
    await verified.propose_payment_plan_logic("3_cuotas", 283.33, 3, in_days(2), user_turn=2)
    await verified.confirm_payment_plan_logic(user_turn=3)
    assert query("SELECT tipo_plan, fecha_primer_pago FROM acuerdos") == [("3_cuotas", in_days(2))]


async def test_only_one_agreement_per_call(verified, query):
    await register(verified, "3_cuotas", 283.33, 3, in_days(1))
    result = await verified.propose_payment_plan_logic(
        "3_cuotas", 283.33, 3, in_days(5), user_turn=3
    )
    assert result["status"] == "error"
    assert "cancel_payment_plan" in result["error"]
    assert query("SELECT COUNT(*) FROM acuerdos") == [(1,)]


async def test_changing_the_date_cancels_and_saves_one(verified, query):
    first = await register(verified, "3_cuotas", 283.33, 3, in_days(1))
    cancelled = await verified.cancel_payment_plan_logic()
    assert cancelled == {"status": "ok", "anulado": "acuerdo", "acuerdo_id": first["acuerdo_id"]}
    assert query("SELECT * FROM acuerdos") == []

    await verified.propose_payment_plan_logic("3_cuotas", 283.33, 3, in_days(5), user_turn=3)
    assert (await verified.confirm_payment_plan_logic(user_turn=4))["status"] == "ok"
    assert query("SELECT fecha_primer_pago FROM acuerdos") == [(in_days(5),)]


async def test_cancel_discards_a_pending_proposal(verified):
    await verified.propose_payment_plan_logic("3_cuotas", 283.33, 3, in_days(1), user_turn=1)
    assert await verified.cancel_payment_plan_logic() == {"status": "ok", "anulado": "propuesta"}
    assert (await verified.confirm_payment_plan_logic(user_turn=2))["status"] == "error"


async def test_cancel_without_agreement_is_an_error(verified):
    assert (await verified.cancel_payment_plan_logic())["status"] == "error"


async def test_cancel_only_touches_this_call(verified, query):
    query(
        "INSERT INTO acuerdos (deudor_id, tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago) "
        "VALUES ('deudor-001', 'promesa_pago', 850, 1, ?)",
        (in_days(3),),
    )
    assert (await verified.cancel_payment_plan_logic())["status"] == "error"
    assert query("SELECT COUNT(*) FROM acuerdos") == [(1,)]


async def test_same_agreement_in_another_call_saves_once(verified, config, query):
    args = ("3_cuotas", 283.33, 3, in_days(1))
    first = await register(verified, *args)
    verified.session.agreement_id = None  # una llamada nueva
    second = await register(verified, *args)
    assert second == {"status": "ok", "acuerdo_id": first["acuerdo_id"], "duplicate": True}
    assert query("SELECT COUNT(*) FROM acuerdos") == [(1,)]


async def test_same_agreement_much_later_saves_once(verified, query):
    args = ("3_cuotas", 283.33, 3, in_days(1))
    await register(verified, *args)
    query("UPDATE acuerdos SET created_at = '2000-01-01T00:00:00'")
    verified.session.agreement_id = None
    await register(verified, *args)
    assert query("SELECT COUNT(*) FROM acuerdos") == [(1,)]


@pytest.mark.parametrize(
    ("plan", "amount", "installments", "right"),
    [
        pytest.param("3_cuotas", 200.0, 3, 283.33, id="cuotas de 200"),
        pytest.param("3_cuotas", 240.83, 3, 283.33, id="cuotas con descuento"),
        pytest.param("6_cuotas", 283.33, 6, 141.67, id="cuota de otro plan"),
        pytest.param("promesa_pago", 722.5, 1, 850.0, id="promesa con descuento"),
    ],
)
async def test_proposal_corrects_amounts_that_can_only_be_one(
    verified, query, plan, amount, installments, right
):
    proposal = await verified.propose_payment_plan_logic(
        plan, amount, installments, in_days(1), user_turn=1
    )
    assert proposal["status"] == "ok"
    assert f"{right:.2f}" in proposal["resumen"]
    assert f"{right:.2f}" in proposal["monto_corregido"]
    await verified.confirm_payment_plan_logic(user_turn=2)
    assert query("SELECT monto_cuota FROM acuerdos") == [(right,)]


async def test_proposal_with_the_right_amount_is_not_flagged(verified):
    proposal = await verified.propose_payment_plan_logic(
        "3_cuotas", 283.33, 3, in_days(1), user_turn=1
    )
    assert "monto_corregido" not in proposal


@pytest.mark.parametrize(
    ("plan", "amount", "installments"),
    [
        pytest.param("pago_total", 850.0, 1, id="pago total sin descuento"),
        pytest.param("pago_total", 765.0, 1, id="pago total con 10%"),
        pytest.param("3_cuotas", 283.34, 3, id="cuota redondeada hacia arriba"),
    ],
)
async def test_payment_plan_accepts_amounts_that_match_debt(
    verified, plan, amount, installments
):
    result = await register(verified, plan, amount, installments, in_days(1))
    assert result["status"] == "ok"


@pytest.mark.parametrize(
    ("plan", "amount", "installments", "hint"),
    [
        pytest.param("pago_total", 700.0, 1, "722.50", id="descuento mayor al máximo"),
        pytest.param("pago_total", 900.0, 1, "850.00", id="más que la deuda"),
    ],
)
async def test_payment_plan_error_gives_the_right_amount(
    verified, query, plan, amount, installments, hint
):
    result = await register(verified, plan, amount, installments, in_days(1))
    assert result["status"] == "error"
    assert hint in result["error"]
    assert query("SELECT * FROM acuerdos") == []


async def test_payment_plan_accepts_today(verified):
    result = await register(verified, "3_cuotas", 283.33, 3, in_days(0))
    assert result["status"] == "ok"


async def test_payment_plan_rejects_past_date(verified):
    result = await register(verified, "3_cuotas", 283.33, 3, in_days(-1))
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


async def test_escalate_to_human_saves_the_reason(logic, query):
    result = await logic.escalate_to_human_logic("Menciona a su abogado")
    assert result["status"] == "ok"
    assert result["escalado"] is True
    assert logic.session.escalated
    assert query("SELECT id, deudor_id, motivo FROM derivaciones") == [
        (result["derivacion_id"], "deudor-001", "Menciona a su abogado")
    ]


async def test_escalate_twice_saves_once(logic, query):
    await logic.escalate_to_human_logic("Abogado")
    second = await logic.escalate_to_human_logic("Abogado")
    assert second["duplicate"] is True
    assert query("SELECT COUNT(*) FROM derivaciones") == [(1,)]


async def test_escalate_works_with_a_database_without_the_table(logic, query):
    query("DROP TABLE derivaciones")
    assert (await logic.escalate_to_human_logic("Abogado"))["status"] == "ok"
    assert query("SELECT motivo FROM derivaciones") == [("Abogado",)]


async def test_nothing_is_registered_after_escalating(verified, query):
    await verified.propose_payment_plan_logic("3_cuotas", 283.33, 3, in_days(1), user_turn=1)
    await verified.escalate_to_human_logic("Abogado")
    results = [
        await verified.confirm_payment_plan_logic(user_turn=2),
        await verified.propose_payment_plan_logic("3_cuotas", 283.33, 3, in_days(1), user_turn=2),
        await verified.cancel_payment_plan_logic(),
        await verified.schedule_callback_logic(in_days(1), "Evaluar"),
    ]
    for result in results:
        assert result["status"] == "error"
        assert "derivó" in result["error"]
    assert query("SELECT * FROM acuerdos") == []
    assert query("SELECT * FROM callbacks") == []


@pytest.mark.parametrize(
    ("amount", "text", "expected"),
    [
        # Frases reales de las pruebas con voz.
        (10837.5, "Un pago total de 10,837.50 soles para mañana, viernes 18 de", False),
        (10837.5, "Un pago total de 10,837.50 soles, el viernes 18. ¿Confirma este acuerdo?", True),
        (23800.0, "Pago total de 23,800 soles, el sábado 19. ¿Me confirma este acuerdo?", True),
        (850.0, "Una promesa de pago por 850.00 soles para el domingo 27. ¿Lo confirma?", True),
        (283.33, "Serían 3 cuotas de 283,33 soles desde hoy. ¿Lo confirma?", True),
        # Se cortó dentro de la pregunta: el resumen ya se había oído.
        (283.33, "Serían 3 cuotas de 283.33 soles desde hoy. ¿Me confirma", True),
        # En F5 Gemini escribió el monto con letras y el resumen se repitió sin necesidad.
        (
            722.5,
            "Le leo el resumen: un pago total de setecientos veintidós soles con cincuenta "
            "céntimos para el jueves 24 de diciembre. ¿Me confirma este acuerdo?",
            True,
        ),
        (850.0, "Ochocientos cincuenta soles, el domingo 27. ¿Lo confirma?", True),
        (722.5, "Serían ochocientos cincuenta soles, el jueves 24. ¿Lo confirma?", False),
        (722.5, "Un pago de setecientos veintidós soles con cincuenta céntimos para el", False),
        # Pregunta sin el resumen, u otro monto.
        (283.33, "¿Confirma el acuerdo?", False),
        (283.33, "Serían 6 cuotas de 141.67 soles. ¿Lo confirma?", False),
        (283.33, "Le confirmo el resumen: 3 cuotas de 283.33 soles", False),
    ],
)
def test_reads_summary(amount, text, expected):
    assert reads_summary(text, {"monto_cuota": amount}) is expected


async def test_callback_tells_the_agent_to_hang_up(logic):
    """En F5 se despidió tras programar la llamada y la dejó abierta."""
    for _ in range(2):  # también si ya estaba programada
        result = await logic.schedule_callback_logic(in_days(1), "Evaluar")
        assert "end_call" in result["siguiente_paso"]
