"""Fechas en español, sin depender del idioma del sistema.

Con strftime salía «Tuesday, 07 de April».
"""

from datetime import date

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


def format_date(day: date) -> str:
    """«lunes 14 de diciembre de 2026»."""
    return f"{DIAS[day.weekday()]} {day.day} de {MESES[day.month - 1]} de {day.year}"


def format_today(day: date) -> str:
    """«lunes 14 de diciembre de 2026 (2026-12-14)»: el nombre del día y la fecha ISO."""
    return f"{format_date(day)} ({day.isoformat()})"
