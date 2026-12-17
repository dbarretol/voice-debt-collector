"""Montos escritos con letras antes de enviarlos al TTS."""

import pytest

from src.speech import amounts_to_words, number_to_words, speak_amounts


@pytest.mark.parametrize(
    ("number", "words"),
    [
        (0, "cero"),
        (21, "veintiún"),
        (31, "treinta y un"),
        (100, "cien"),
        (101, "ciento un"),
        (850, "ochocientos cincuenta"),
        (1000, "mil"),
        (1062, "mil sesenta y dos"),
        (21_500, "veintiún mil quinientos"),
        (100_000, "cien mil"),
        (2_300_015, "dos millones trescientos mil quince"),
    ],
)
def test_numbers(number, words):
    assert number_to_words(number) == words


@pytest.mark.parametrize(
    ("written", "spoken"),
    [
        ("S/ 850.00", "ochocientos cincuenta soles"),
        ("S/850", "ochocientos cincuenta soles"),
        ("S/. 722.5", "setecientos veintidós soles con cincuenta céntimos"),
        ("S/ 1,250.50", "mil doscientos cincuenta soles con cincuenta céntimos"),
        ("1.250,50 soles", "mil doscientos cincuenta soles con cincuenta céntimos"),
        ("S/ 1,250.50 soles", "mil doscientos cincuenta soles con cincuenta céntimos"),
        ("850.0 soles", "ochocientos cincuenta soles"),
        ("PEN 283.33", "doscientos ochenta y tres soles con treinta y tres céntimos"),
        ("S/ 1", "un sol"),
        ("S/ 0.01", "un céntimo"),
        ("S/ 1,000,000", "un millón de soles"),
        ("Debe S/ 850.00. ¿Puede pagar?", "Debe ochocientos cincuenta soles. ¿Puede pagar?"),
    ],
)
def test_amounts(written, spoken):
    assert amounts_to_words(written) == spoken


@pytest.mark.parametrize(
    "text",
    [
        "Los últimos 4 dígitos de su DNI: 4821.",
        "El 15% de descuento",
        "Vence el 15/01/2027, en 3 cuotas.",
        "A las 3.30 de la tarde",
        "Son 2 soluciones",
    ],
)
def test_other_numbers_do_not_change(text):
    assert amounts_to_words(text) == text


@pytest.mark.parametrize("size", [1, 2, 3, 5, 8, 200])
async def test_result_does_not_depend_on_how_the_text_is_split(size):
    text = "Su deuda es de S/ 1,250.50. Paga 1,062.93 soles hoy o S/. 416 en 3 cuotas. PERÚ S/ 5"

    async def chunks():
        for i in range(0, len(text), size):
            yield text[i : i + size]

    result = "".join([chunk async for chunk in speak_amounts(chunks())])
    assert result == amounts_to_words(text)
    assert "mil doscientos cincuenta soles con cincuenta céntimos" in result
    assert "mil sesenta y dos soles con noventa y tres céntimos" in result
    assert result.endswith("PERÚ cinco soles")
