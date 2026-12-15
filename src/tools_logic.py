import asyncio
import logging
import sqlite3
from datetime import date, datetime, timedelta

logger = logging.getLogger("agente-cobranzas")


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

        logger.info("verify_identity_logic called with dni_digits=%s", dni_digits)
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
        must_escalate = attempts >= 3

        logger.info(
            "identity_verified=%s attempts=%s",
            self.session.identity_verified,
            self.session.identity_attempts,
        )
        return {
            "status": "error",
            "verified": False,
            "attempts": attempts,
            "attempts_remaining": max(0, 3 - attempts),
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

        if porcentaje_descuento > self.max_discount:
            return {"status": "error", "error": f"El descuento máximo permitido es {self.max_discount}%"}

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

        try:
            fecha_dt = date.fromisoformat(fecha_primer_pago)
        except ValueError:
            return {"status": "error", "error": "fecha_primer_pago debe tener formato YYYY-MM-DD"}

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
                # Buscar acuerdos idénticos en los últimos 10 segundos
                ten_seconds_ago = (datetime.utcnow() - timedelta(seconds=10)).isoformat()
                cursor.execute(
                    "SELECT id FROM acuerdos WHERE deudor_id = ? AND tipo_plan = ? AND created_at > ?",
                    (self.session.deudor_id, tipo_plan, ten_seconds_ago),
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
                created_at = datetime.utcnow().isoformat()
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

    async def schedule_callback_logic(self, fecha: str, motivo: str) -> dict:
        # El LLM a veces envía fechas en lenguaje natural ("el lunes"): exigir ISO 8601.
        try:
            datetime.fromisoformat(fecha)
        except ValueError:
            return {
                "status": "error",
                "error": "La fecha debe estar en formato ISO 8601 (YYYY-MM-DD o YYYY-MM-DDTHH:MM:SS). Ejemplo: 2026-04-05"
            }


        def _check_duplicate():
            conn = sqlite3.connect(self.db_path)
            try:
                cursor = conn.cursor()
                # Buscar callbacks idénticos en los últimos 10 segundos
                ten_seconds_ago = (datetime.utcnow() - timedelta(seconds=10)).isoformat()
                cursor.execute(
                    "SELECT id FROM callbacks WHERE deudor_id = ? AND fecha = ? AND created_at > ?",
                    (self.session.deudor_id, fecha, ten_seconds_ago),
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
                created_at = datetime.utcnow().isoformat()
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
