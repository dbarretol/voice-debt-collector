import asyncio
import logging
import re
import sqlite3
from datetime import UTC, date, datetime, timedelta

from src.dates import format_date
from src.speech import amounts_to_words

logger = logging.getLogger("agente-cobranzas")

MAX_IDENTITY_ATTEMPTS = 3
# Margen por el redondeo a céntimos: 850 / 3 = 283.33, y 3 x 283.33 = 849.99.
AMOUNT_TOLERANCE = 0.01


DERIVACIONES_TABLE = """CREATE TABLE IF NOT EXISTS derivaciones (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    deudor_id  TEXT,
    motivo     TEXT,
    created_at TEXT
)"""

# Planes cuyo monto sale de dividir la deuda, sin descuento, y sus cuotas.
FIXED_AMOUNT_PLANS = {"3_cuotas": 3, "6_cuotas": 6, "promesa_pago": 1}

PLAN_NAMES = {
    "pago_total": "pago total",
    "3_cuotas": "3 cuotas",
    "6_cuotas": "6 cuotas",
    "promesa_pago": "promesa de pago",
}


def describe_plan(tipo_plan: str, monto_cuota: float, num_cuotas: int, fecha_primer_pago: str) -> str:
    """Resumen del acuerdo para leérselo al deudor antes de que lo confirme."""
    fecha = format_date(date.fromisoformat(fecha_primer_pago))
    if num_cuotas > 1:
        return (
            f"{PLAN_NAMES[tipo_plan]} de {monto_cuota:.2f} soles cada una; "
            f"la primera, el {fecha}"
        )
    return f"{PLAN_NAMES[tipo_plan]} de {monto_cuota:.2f} soles, el {fecha}"


# En F5 el agente se despidió tras programar una llamada, pero no colgó.
AFTER_CALLBACK = (
    "Confirma la fecha y pregunta si necesita algo más, sin despedirte. Si no necesita nada "
    "o se despide, invoca end_call."
)

# La pregunta con la que termina el resumen: «¿Confirma este acuerdo?», «¿Me lo confirma?».
_CONFIRM_QUESTION = re.compile(r"¿[^?]*\bconfirm", re.IGNORECASE)


def reads_summary(text: str, plan: dict) -> bool:
    """Si en `text` se dice el monto del acuerdo y se llega a preguntar si lo confirma.

    De una frase interrumpida, LiveKit guarda solo lo que se alcanzó a oír: si no llega
    a la pregunta, que va al final, el deudor no oyó el resumen completo.
    """
    if not _CONFIRM_QUESTION.search(text):
        return False
    # «10,837.50» y «283,33» sin separadores: 1083750 y 28333. Sin céntimos vale «850».
    said = re.findall(r"\d+", re.sub(r"(?<=\d)[.,](?=\d)", "", text))
    amount = f"{plan['monto_cuota']:.2f}"
    whole, cents = amount.split(".")
    if whole + cents in said or (cents == "00" and whole in said):
        return True
    # Gemini a veces escribe el monto con letras: «setecientos veintidós soles con…».
    return amounts_to_words(f"{amount} soles") in text.lower()


def _now_iso() -> str:
    """Fecha y hora UTC sin zona, en el formato que ya tiene la base."""
    return datetime.now(UTC).replace(tzinfo=None).isoformat()


class CobranzaToolsLogic:
    def __init__(self, session, config):
        self.session = session
        self.config = config
        self.db_path = config["database"]["path"]
        self.max_discount = config["business"]["max_discount_percent"]
        self.valid_plans = config["business"]["valid_payment_plans"]
        self.promise_max_days = config["business"]["promise_max_days"]
        self.discount_max_days = config["business"]["discount_payment_max_days"]

    async def verify_identity_logic(self, dni_digits: str) -> dict:
        # Si ya se verificó en esta sesión, no volver a comprobar ni contar un intento.
        if self.session.identity_verified:
            logger.info("verify_identity called but identity already verified — skipping")
            return {"status": "ok", "verified": True}

        # Tras 3 fallos ya no se acepta ningún DNI, ni siquiera el correcto.
        if self.session.identity_attempts >= MAX_IDENTITY_ATTEMPTS:
            logger.warning("verify_identity: verificación bloqueada tras %d intentos", MAX_IDENTITY_ATTEMPTS)
            return {
                "status": "error",
                "verified": False,
                "blocked": True,
                "attempts": self.session.identity_attempts,
                "attempts_remaining": 0,
                "must_escalate": True,
                "error": "Verificación bloqueada por demasiados intentos fallidos. "
                "No des ningún dato de la deuda y deriva la llamada con escalate_to_human.",
            }

        # Los dígitos del DNI no se escriben en el log.
        logger.info("verify_identity_logic called")
        expected = self.session.deudor_data.get("dni") if self.session.deudor_data else None
        provided = "".join(filter(str.isdigit, dni_digits))[-4:]

        if expected and provided == expected:
            self.session.identity_verified = True
            logger.info(
                "identity_verified=%s attempts=%s",
                self.session.identity_verified,
                self.session.identity_attempts,
            )
            # La deuda va en la misma respuesta: ahorra una petición al LLM tras el DNI.
            return {"status": "ok", "verified": True, "deuda": self._debt_info()}

        attempts = self.session.record_failed_attempt()
        must_escalate = attempts >= MAX_IDENTITY_ATTEMPTS

        logger.info(
            "identity_verified=%s attempts=%s",
            self.session.identity_verified,
            self.session.identity_attempts,
        )
        return {
            "status": "error",
            "verified": False,
            "attempts": attempts,
            "attempts_remaining": max(0, MAX_IDENTITY_ATTEMPTS - attempts),
            "must_escalate": must_escalate,
        }

    async def get_debt_info_logic(self) -> dict:
        logger.info("get_debt_info_logic called for deudor_id=%s", self.session.deudor_id)
        if not self.session.identity_verified:
            return {"status": "error", "error": "Identidad no verificada."}

        if not self.session.deudor_data:
            return {"status": "error", "error": "No hay datos del deudor en sesión."}

        return {"status": "ok", **self._debt_info()}

    def _debt_info(self) -> dict:
        """Datos de la deuda para el LLM, sin el DNI, con el pago total ya descontado.

        Con el monto con descuento, el LLM no necesita `calculate_discount` para ofrecerlo.
        """
        self.session.debt_info_retrieved = True
        data = self.session.deudor_data
        total = float(data["monto_total"])
        return {
            "nombre": data.get("nombre"),
            "monto_total": data.get("monto_total"),
            "dias_mora": data.get("dias_mora"),
            "intentos_contacto": data.get("intentos_contacto"),
            "ultimo_pago": data.get("ultimo_pago"),
            "descuento_maximo_porcentaje": self.max_discount,
            "pago_total_con_descuento_maximo": round(total * (1 - self.max_discount / 100), 2),
        }

    async def calculate_discount_logic(self, porcentaje_descuento: float) -> dict:
        if not self.session.identity_verified:
            return {"status": "error", "error": "Identidad no verificada."}

        if not self.session.deudor_data:
            return {"status": "error", "error": "No hay datos del deudor disponibles."}

        if porcentaje_descuento < 0 or porcentaje_descuento > self.max_discount:
            return {
                "status": "error",
                "error": f"El descuento debe estar entre 0% y {self.max_discount}%",
            }

        monto_total = float(self.session.deudor_data["monto_total"])
        descuento_aplicado = monto_total * (porcentaje_descuento / 100.0)
        monto_final = monto_total - descuento_aplicado

        return {
            "status": "ok",
            "monto_original": monto_total,
            "descuento_aplicado": round(descuento_aplicado, 2),
            "monto_final": round(monto_final, 2),
        }

    def _closed_error(self) -> dict | None:
        """Error para las herramientas de negociación, o None si se puede negociar."""
        if not self.session.identity_verified:
            return {"status": "error", "error": "Identidad no verificada."}
        if self.session.escalated:
            return {
                "status": "error",
                "error": "La llamada ya se derivó a un asesor humano: no se registra nada más.",
            }
        return None

    def _validate_plan(self, tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago) -> str | None:
        """Comprueba el plan, el monto y la fecha. Devuelve el error o None."""
        if tipo_plan not in self.valid_plans:
            return f"Plan inválido. Planes válidos: {', '.join(self.valid_plans)}"

        if monto_cuota <= 0:
            return "El monto_cuota debe ser mayor a cero."

        expected_installments = {"pago_total": 1, "3_cuotas": 3, "6_cuotas": 6, "promesa_pago": 1}
        if num_cuotas != expected_installments[tipo_plan]:
            cuotas = expected_installments[tipo_plan]
            return f"{tipo_plan} debe registrarse con {cuotas} cuota{'s' if cuotas > 1 else ''}."

        amount_error = self._check_amount(tipo_plan, monto_cuota, num_cuotas)
        if amount_error:
            return amount_error

        try:
            fecha_dt = date.fromisoformat(fecha_primer_pago)
        except ValueError:
            return "fecha_primer_pago debe tener formato YYYY-MM-DD"

        if fecha_dt < date.today():
            return f"La fecha del primer pago no puede ser anterior a hoy ({date.today().isoformat()})."

        if tipo_plan == "pago_total" and self._has_discount(monto_cuota):
            max_fecha = date.today() + timedelta(days=self.discount_max_days)
            if fecha_dt > max_fecha:
                return (
                    f"El pago total con descuento debe hacerse en {self.discount_max_days} días "
                    f"como máximo: la fecha más lejana es {max_fecha.isoformat()}. Sin descuento "
                    "no hay fecha máxima."
                )

        if tipo_plan == "promesa_pago":
            max_fecha = date.today() + timedelta(days=self.promise_max_days)
            if fecha_dt > max_fecha:
                return (
                    f"La promesa de pago no puede superar {self.promise_max_days} días: "
                    f"la fecha más lejana es {max_fecha.isoformat()}."
                )
        return None

    async def propose_payment_plan_logic(
        self, tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago, user_turn: int
    ) -> dict:
        """Valida el acuerdo y lo deja pendiente: no guarda nada hasta que el deudor confirme.

        `user_turn` es el número de mensajes del deudor hasta ahora. La confirmación
        solo vale en un turno posterior, después de que el deudor oiga el resumen.
        """
        error = self._closed_error()
        if error:
            return error

        if self.session.agreement_id is not None:
            return {
                "status": "error",
                "error": "Ya hay un acuerdo registrado en esta llamada. Si el deudor quiere "
                "cambiarlo, anúlalo antes con cancel_payment_plan.",
            }

        # En las cuotas y la promesa el monto solo puede ser uno: si el deudor o el LLM
        # dan otro, se propone el correcto. El deudor lo oye en el resumen antes de
        # confirmar, y no hace falta otro turno para corregirlo.
        corrected = False
        if (
            FIXED_AMOUNT_PLANS.get(tipo_plan) == num_cuotas
            and self.session.deudor_data
            and monto_cuota > 0
        ):
            expected = round(float(self.session.deudor_data["monto_total"]) / num_cuotas, 2)
            if abs(monto_cuota - expected) > AMOUNT_TOLERANCE:
                monto_cuota = expected
                corrected = True

        plan_error = self._validate_plan(tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago)
        if plan_error:
            return {"status": "error", "error": plan_error}

        self.session.pending_plan = {
            "tipo_plan": tipo_plan,
            "monto_cuota": monto_cuota,
            "num_cuotas": num_cuotas,
            "fecha_primer_pago": fecha_primer_pago,
            "turn": user_turn,
        }
        result = {
            "status": "ok",
            "pendiente_de_confirmacion": True,
            "resumen": describe_plan(tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago),
            "siguiente_paso": "Lee el resumen al deudor y pregúntale si lo confirma. Todavía "
            "no está registrado. Si confirma, invoca confirm_payment_plan.",
        }
        if corrected:
            result["monto_corregido"] = (
                f"El monto pedido no cuadraba con la deuda: se propone {monto_cuota:.2f}, "
                "sin descuento. Dile al deudor el monto correcto, sin mencionar herramientas."
            )
        return result

    def repeat_summary(self, user_turn: int) -> str:
        """Texto para leer otra vez el acuerdo pendiente. Exige una respuesta nueva del deudor."""
        plan = self.session.pending_plan
        plan["turn"] = user_turn
        plan["read_in_full"] = True
        resumen = describe_plan(
            plan["tipo_plan"], plan["monto_cuota"], plan["num_cuotas"], plan["fecha_primer_pago"]
        )
        return f"Antes de registrarlo, le repito el acuerdo completo: {resumen}. ¿Lo confirma?"

    async def confirm_payment_plan_logic(self, user_turn: int) -> dict:
        """Registra el acuerdo pendiente, si el deudor ya pudo responder a la propuesta."""
        error = self._closed_error()
        if error:
            return error

        plan = self.session.pending_plan
        if plan is None and self.session.agreement_id is not None:
            # El deudor repite el «sí» (por ejemplo, tras un fallo del LLM): ya está registrado.
            return {"status": "ok", "acuerdo_id": self.session.agreement_id, "ya_registrado": True}
        if plan is None:
            return {
                "status": "error",
                "error": "No hay ningún acuerdo propuesto. Propónlo antes con propose_payment_plan.",
            }
        if user_turn <= plan["turn"]:
            return {
                "status": "error",
                "error": "El deudor todavía no respondió a la propuesta. Léele el resumen y "
                "espera a que lo confirme.",
            }

        tipo_plan = plan["tipo_plan"]
        monto_cuota = plan["monto_cuota"]
        num_cuotas = plan["num_cuotas"]
        fecha_primer_pago = plan["fecha_primer_pago"]

        # La fecha pudo quedar en el pasado si la llamada cruzó la medianoche.
        plan_error = self._validate_plan(tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago)
        if plan_error:
            self.session.pending_plan = None
            return {"status": "error", "error": plan_error}

        def _check_duplicate():
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                # Un acuerdo idéntico ya guardado, sin importar cuándo: el LLM puede
                # repetir la llamada a la herramienta varios turnos después.
                cursor.execute(
                    "SELECT id FROM acuerdos WHERE deudor_id = ? AND tipo_plan = ? "
                    "AND num_cuotas = ? AND fecha_primer_pago = ? AND ABS(monto_cuota - ?) < 0.005",
                    (self.session.deudor_id, tipo_plan, num_cuotas, fecha_primer_pago, monto_cuota),
                )
                return cursor.fetchone()
            finally:
                conn.close()

        duplicate = await asyncio.to_thread(_check_duplicate)
        self.session.pending_plan = None
        registered = {
            "tipo_plan": tipo_plan,
            "monto_cuota": monto_cuota,
            "num_cuotas": num_cuotas,
            "fecha_primer_pago": fecha_primer_pago,
        }
        if duplicate:
            logger.info("confirm_payment_plan: Duplicado detectado (id=%s), omitiendo inserción.", duplicate[0])
            self.session.agreement_id = duplicate[0]
            self.session.agreement = registered
            return {"status": "ok", "acuerdo_id": duplicate[0], "duplicate": True}

        def _insert():
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                created_at = _now_iso()
                cursor.execute(
                    "INSERT INTO acuerdos (deudor_id, tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (self.session.deudor_id, tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago, created_at),
                )
                conn.commit()
                return cursor.lastrowid
            finally:
                conn.close()

        acuerdo_id = await asyncio.to_thread(_insert)
        self.session.agreement_id = acuerdo_id
        self.session.agreement = registered
        return {"status": "ok", "acuerdo_id": acuerdo_id}

    async def cancel_payment_plan_logic(self) -> dict:
        """Anula el acuerdo de esta llamada, propuesto o registrado, para proponer otro."""
        error = self._closed_error()
        if error:
            return error

        if self.session.agreement_id is None:
            if self.session.pending_plan is None:
                return {"status": "error", "error": "No hay ningún acuerdo que anular en esta llamada."}
            self.session.pending_plan = None
            return {"status": "ok", "anulado": "propuesta"}

        acuerdo_id = self.session.agreement_id

        def _delete():
            conn = sqlite3.connect(self.db_path)
            try:
                conn.execute(
                    "DELETE FROM acuerdos WHERE id = ? AND deudor_id = ?",
                    (acuerdo_id, self.session.deudor_id),
                )
                conn.commit()
            finally:
                conn.close()

        await asyncio.to_thread(_delete)
        self.session.agreement_id = None
        self.session.agreement = None
        self.session.pending_plan = None
        logger.info("cancel_payment_plan: acuerdo %s anulado", acuerdo_id)
        return {"status": "ok", "anulado": "acuerdo", "acuerdo_id": acuerdo_id}

    def _has_discount(self, monto: float) -> bool:
        total = float(self.session.deudor_data["monto_total"]) if self.session.deudor_data else 0.0
        return monto < total - AMOUNT_TOLERANCE

    def _check_amount(self, tipo_plan: str, monto_cuota: float, num_cuotas: int) -> str | None:
        """Comprueba que el monto cuadre con la deuda. Devuelve el error o None.

        Las cuotas y la promesa de pago van sin descuento. El pago total admite
        cualquier descuento entre 0 y el máximo configurado.
        """
        if not self.session.deudor_data:
            return "No hay datos del deudor en sesión."
        total = float(self.session.deudor_data["monto_total"])

        if tipo_plan == "pago_total":
            minimum = round(total * (1 - self.max_discount / 100.0), 2)
            if minimum - AMOUNT_TOLERANCE <= monto_cuota <= total + AMOUNT_TOLERANCE:
                return None
            return (
                f"El pago total debe estar entre {minimum:.2f} (con el descuento máximo "
                f"del {self.max_discount:g}%) y {total:.2f}. Usa calculate_discount."
            )

        expected = round(total / num_cuotas, 2)
        if abs(monto_cuota - expected) <= AMOUNT_TOLERANCE:
            return None
        if num_cuotas == 1:
            return f"El monto debe ser la deuda completa: {expected:.2f}."
        return (
            f"Cada cuota debe ser de {expected:.2f}: la deuda de {total:.2f} "
            f"entre {num_cuotas} cuotas, sin descuento."
        )

    async def schedule_callback_logic(self, fecha: str, motivo: str) -> dict:
        if self.session.escalated:
            return {
                "status": "error",
                "error": "La llamada ya se derivó a un asesor humano: no se programa nada más.",
            }

        # El LLM a veces envía fechas en lenguaje natural ("el lunes"): exigir ISO 8601.
        try:
            fecha_dt = datetime.fromisoformat(fecha)
        except ValueError:
            return {
                "status": "error",
                "error": "La fecha debe estar en formato ISO 8601 (YYYY-MM-DD o YYYY-MM-DDTHH:MM:SS). Ejemplo: 2026-04-05"
            }

        if fecha_dt.date() < date.today():
            return {
                "status": "error",
                "error": f"La fecha no puede ser anterior a hoy ({date.today().isoformat()}).",
            }

        def _check_duplicate():
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                # Una llamada ya programada para la misma fecha, sin importar cuándo.
                cursor.execute(
                    "SELECT id FROM callbacks WHERE deudor_id = ? AND fecha = ?",
                    (self.session.deudor_id, fecha),
                )
                return cursor.fetchone()
            finally:
                conn.close()

        duplicate = await asyncio.to_thread(_check_duplicate)
        if duplicate:
            logger.info("schedule_callback: Duplicado detectado (id=%s), omitiendo inserción.", duplicate[0])
            self.session.callback = {"fecha": fecha, "motivo": motivo}
            return {
                "status": "ok",
                "callback_id": duplicate[0],
                "duplicate": True,
                "siguiente_paso": AFTER_CALLBACK,
            }

        def _insert():
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                created_at = _now_iso()
                cursor.execute(
                    "INSERT INTO callbacks (deudor_id, fecha, motivo, created_at) VALUES (?, ?, ?, ?)",
                    (self.session.deudor_id, fecha, motivo, created_at),
                )
                conn.commit()
                return cursor.lastrowid
            finally:
                conn.close()

        callback_id = await asyncio.to_thread(_insert)
        self.session.callback = {"fecha": fecha, "motivo": motivo}
        return {
            "status": "ok",
            "callback_id": callback_id,
            "siguiente_paso": AFTER_CALLBACK,
        }

    async def escalate_to_human_logic(self, motivo: str) -> dict:
        """Deriva la llamada a un asesor humano y guarda el motivo.

        Es una derivación simulada: no transfiere la llamada. La segunda vez no
        guarda otra fila.
        """
        if self.session.escalated:
            return {"status": "ok", "escalado": True, "motivo": motivo, "duplicate": True}

        def _insert():
            conn = sqlite3.connect(self.db_path)
            try:
                # La base de quien ya la creó con un seed.sql anterior no tiene esta tabla.
                conn.execute(DERIVACIONES_TABLE)
                cursor = conn.execute(
                    "INSERT INTO derivaciones (deudor_id, motivo, created_at) VALUES (?, ?, ?)",
                    (self.session.deudor_id, motivo, _now_iso()),
                )
                conn.commit()
                return cursor.lastrowid
            finally:
                conn.close()

        derivacion_id = await asyncio.to_thread(_insert)
        self.session.escalated = True
        self.session.escalation_reason = motivo
        self.session.pending_plan = None
        logger.warning("Llamada derivada a un asesor humano (derivacion_id=%s)", derivacion_id)
        return {"status": "ok", "escalado": True, "motivo": motivo, "derivacion_id": derivacion_id}
