import asyncio
import logging
import sqlite3
from datetime import UTC, date, datetime, timedelta

logger = logging.getLogger("agente-cobranzas")

MAX_IDENTITY_ATTEMPTS = 3
# Margen por el redondeo a céntimos: 850 / 3 = 283.33, y 3 x 283.33 = 849.99.
AMOUNT_TOLERANCE = 0.01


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
            return {
                "status": "ok",
                "verified": True,
            }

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

        self.session.debt_info_retrieved = True

        return {
            "status": "ok",
            "nombre": self.session.deudor_data.get("nombre"),
            "monto_total": self.session.deudor_data.get("monto_total"),
            "dias_mora": self.session.deudor_data.get("dias_mora"),
            "intentos_contacto": self.session.deudor_data.get("intentos_contacto"),
            "ultimo_pago": self.session.deudor_data.get("ultimo_pago"),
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

    async def register_payment_plan_logic(self, tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago):
        if not self.session.identity_verified:
            return {"status": "error", "error": "Identidad no verificada."}

        if tipo_plan not in self.valid_plans:
            return {"status": "error", "error": f"Plan inválido. Planes válidos: {', '.join(self.valid_plans)}"}

        if monto_cuota <= 0:
            return {"status": "error", "error": "El monto_cuota debe ser mayor a cero."}

        if tipo_plan == "pago_total" and num_cuotas != 1:
            return {"status": "error", "error": "pago_total debe registrarse con 1 cuota."}
        if tipo_plan == "3_cuotas" and num_cuotas != 3:
            return {"status": "error", "error": "3_cuotas debe registrarse con 3 cuotas."}
        if tipo_plan == "6_cuotas" and num_cuotas != 6:
            return {"status": "error", "error": "6_cuotas debe registrarse con 6 cuotas."}
        if tipo_plan == "promesa_pago" and num_cuotas != 1:
            return {"status": "error", "error": "promesa_pago debe registrarse con 1 cuota."}

        amount_error = self._check_amount(tipo_plan, monto_cuota, num_cuotas)
        if amount_error:
            return {"status": "error", "error": amount_error}

        try:
            fecha_dt = date.fromisoformat(fecha_primer_pago)
        except ValueError:
            return {"status": "error", "error": "fecha_primer_pago debe tener formato YYYY-MM-DD"}

        if fecha_dt < date.today():
            return {
                "status": "error",
                "error": f"La fecha del primer pago no puede ser anterior a hoy ({date.today().isoformat()}).",
            }

        if tipo_plan == "promesa_pago":
            max_fecha = date.today() + timedelta(days=self.promise_max_days)
            if fecha_dt > max_fecha:
                return {
                    "status": "error",
                    "error": f"La promesa de pago no puede superar {self.promise_max_days} días."
                }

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
        if duplicate:
            logger.info("register_payment_plan: Duplicado detectado (id=%s), omitiendo inserción.", duplicate[0])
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
        return {"status": "ok", "acuerdo_id": acuerdo_id}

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
            return {"status": "ok", "callback_id": duplicate[0], "duplicate": True}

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
        return {"status": "ok", "callback_id": callback_id}

    async def escalate_to_human_logic(self, motivo: str) -> dict:
        self.session.escalated = True
        return {"status": "ok", "escalado": True, "motivo": motivo}
