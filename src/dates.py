"""Fechas en español, sin depender del idioma del sistema.

Con strftime salía «Tuesday, 07 de April».
"""

from datetime import date, timedelta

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


def upcoming_days(today: date, days: int) -> str:
    """Calendario de los próximos días, uno por línea: «- mañana: martes 15 de diciembre (2026-12-15)».

    El LLM se equivoca al calcular el día de la semana; así lo lee en vez de calcularlo.
    """
    lines = []
    for offset in range(1, days + 1):
        day = today + timedelta(days=offset)
        label = "mañana" if offset == 1 else f"en {offset} días"
        lines.append(
            f"- {label}: {DIAS[day.weekday()]} {day.day} de {MESES[day.month - 1]} ({day.isoformat()})"
        )
    return "\n".join(lines)
