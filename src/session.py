from dataclasses import dataclass
import sqlite3
import asyncio

@dataclass
class CallSession:
    deudor_id: str = ""
    deudor_data: dict | None = None
    identity_verified: bool = False
    identity_attempts: int = 0
    debt_info_retrieved: bool = False
    escalated: bool = False
    # El agente se despidió con end_call: la llamada termina.
    call_ended: bool = False
    # Acuerdo propuesto que espera la confirmación del deudor, y el turno en que se propuso.
    pending_plan: dict | None = None
    # Acuerdo registrado en esta llamada: solo uno, que se puede anular.
    agreement_id: int | None = None
    # Lo que la página muestra en el expediente: el acuerdo registrado, la llamada
    # programada y el motivo de la derivación.
    agreement: dict | None = None
    callback: dict | None = None
    escalation_reason: str | None = None

    async def load_debtor(self, deudor_id: str, config: dict) -> None:
        self.deudor_id = deudor_id
        db_path = config["database"]["path"]

        def _load():
            conn = sqlite3.connect(db_path)
            try:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT id, nombre, dni, monto_total, dias_mora, intentos_contacto, ultimo_pago FROM deudores WHERE id = ?",
                    (deudor_id,),
                )
                row = cursor.fetchone()
                return dict(row) if row else None
            finally:
                conn.close()

        self.deudor_data = await asyncio.to_thread(_load)

    def record_failed_attempt(self) -> int:
        self.identity_attempts += 1
        return self.identity_attempts
