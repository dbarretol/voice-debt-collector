"""
session.py — CallSession

Gestiona el estado de una sesión de llamada activa, incluyendo la carga
del deudor desde SQLite y el seguimiento de verificación de identidad.
"""

import sqlite3
from dataclasses import dataclass, field


@dataclass
class CallSession:
    """Representa el contexto de una llamada activa."""

    deudor_id: str = ""
    deudor_data: dict | None = None
    identity_verified: bool = False
    identity_attempts: int = 0
    agent: any = None  # Referencia al objeto Agent de LiveKit

    async def load_debtor(self, room_name: str, config: dict) -> None:
        """
        Carga los datos del deudor desde SQLite usando room_name como deudor_id.

        Abre y cierra la conexión dentro del método (req. 12.5).
        Usa parámetros posicionales ? para prevenir SQL injection (req. 12.4).
        Si no encuentra el deudor, establece deudor_data = None (req. 4.5).
        """
        self.deudor_id = room_name
        db_path = config["database"]["path"]

        conn = sqlite3.connect(db_path)
        try:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, nombre, dni, monto_total, dias_mora, intentos_contacto, ultimo_pago "
                "FROM deudores WHERE id = ?",
                (room_name,),
            )
            row = cursor.fetchone()
            if row:
                self.deudor_data = dict(row)
            else:
                self.deudor_data = None
        finally:
            conn.close()

    def is_verified(self) -> bool:
        """Retorna True si la identidad del deudor ha sido verificada."""
        return self.identity_verified

    def record_failed_attempt(self) -> int:
        """
        Registra un intento fallido de verificación de identidad.
        Retorna el número acumulado de intentos fallidos.
        """
        self.identity_attempts += 1
        return self.identity_attempts
