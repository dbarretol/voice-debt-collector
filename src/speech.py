"""
speech.py — Adapta el texto del agente para decirlo en voz alta

Casi todas las voces leen mal montos como «S/ 1,250.50»: los deletrean o cambian la
cifra. Se escriben con letras antes de enviarlos al TTS, así no dependen de la voz.
"""

import re
from collections.abc import AsyncIterable

_UNITS = (
    "cero un dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince "
    "dieciséis diecisiete dieciocho diecinueve veinte veintiún veintidós veintitrés veinticuatro "
    "veinticinco veintiséis veintisiete veintiocho veintinueve"
).split()
_TENS = "treinta cuarenta cincuenta sesenta setenta ochenta noventa".split()
_HUNDREDS = (
    "ciento doscientos trescientos cuatrocientos quinientos seiscientos setecientos "
    "ochocientos novecientos"
).split()

# 1250 · 1250.5 · 1,250.50 (formato de Perú) · 1.250,50
_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?"
_END = r"(?![\d%]|[.,]\d)"
_AMOUNT = re.compile(
    rf"(?<![\w.,])(?:(?:S/\.?|PEN)\s*(?P<a>{_NUMBER}){_END}(?:\s*soles\b)?"
    rf"|(?P<b>{_NUMBER}){_END}\s*sol(?:es)?\b)",
    re.IGNORECASE,
)
# Final de un fragmento que puede ser un monto a medio llegar.
_PARTIAL = re.compile(
    r"(?<![\w.,])(?:(?:S(?:/\.?)?|P|PE|PEN)\s*)?(?:\d[\d.,]*(?:\s*[a-z]*))?\Z", re.IGNORECASE
)


def number_to_words(number: int) -> str:
    """Número delante de un sustantivo masculino: 21 → «veintiún»."""
    if number < 30:
        return _UNITS[number]
    if number < 100:
        tens, rest = divmod(number, 10)
        return _TENS[tens - 3] + (f" y {_UNITS[rest]}" if rest else "")
    if number == 100:
        return "cien"
    if number < 1000:
        hundreds, rest = divmod(number, 100)
        return _HUNDREDS[hundreds - 1] + (f" {number_to_words(rest)}" if rest else "")
    if number < 1_000_000:
        thousands, rest = divmod(number, 1000)
        words = "mil" if thousands == 1 else f"{number_to_words(thousands)} mil"
        return words + (f" {number_to_words(rest)}" if rest else "")
    millions, rest = divmod(number, 1_000_000)
    words = "un millón" if millions == 1 else f"{number_to_words(millions)} millones"
    return words + (f" {number_to_words(rest)}" if rest else "")


def _amount_to_words(match: re.Match) -> str:
    digits = match["a"] or match["b"]
    cents_match = re.search(r"[.,](\d{1,2})\Z", digits)
    cents = int(cents_match[1].ljust(2, "0")) if cents_match else 0
    soles = int(re.sub(r"\D", "", digits[: cents_match.start()] if cents_match else digits))

    cents_words = f"{number_to_words(cents)} {'céntimo' if cents == 1 else 'céntimos'}"
    if soles == 0 and cents:
        return cents_words
    unit = "sol" if soles == 1 else "soles"
    if soles and soles % 1_000_000 == 0:
        unit = "de soles"
    words = f"{number_to_words(soles)} {unit}"
    return f"{words} con {cents_words}" if cents else words


def amounts_to_words(text: str) -> str:
    """«S/ 1,250.50» → «mil doscientos cincuenta soles con cincuenta céntimos»."""
    return _AMOUNT.sub(_amount_to_words, text)


async def speak_amounts(text: AsyncIterable[str]) -> AsyncIterable[str]:
    """Igual que `amounts_to_words`, con el texto por fragmentos según llega del LLM."""
    pending = ""
    async for chunk in text:
        pending += chunk
        partial = _PARTIAL.search(pending)
        cut = partial.start() if partial else len(pending)
        if cut:
            yield amounts_to_words(pending[:cut])
            pending = pending[cut:]
    if pending:
        yield amounts_to_words(pending)
