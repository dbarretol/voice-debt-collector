"""Contrato común de los proveedores. Aquí no va nada específico de ninguno."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Problem:
    """Causa de un fallo y la acción que lo corrige."""

    cause: str
    action: str

    def __str__(self) -> str:
        return f"{self.cause} Qué hacer: {self.action}"


class Failure:
    """Datos útiles de un error. LiveKit envuelve el original en __cause__."""

    def __init__(self, error: BaseException) -> None:
        chain: list[BaseException] = []
        current: BaseException | None = error
        while current is not None and current not in chain:
            chain.append(current)
            current = current.__cause__

        self.names = {type(e).__name__ for e in chain}
        codes = [getattr(e, "status_code", None) or getattr(e, "code", None) for e in chain]
        self.code: int | None = next((c for c in codes if isinstance(c, int) and c > 0), None)
        self.text = " ".join(
            f"{e} {getattr(e, 'body', '') or ''} {getattr(e, 'details', '') or ''}" for e in chain
        )

    def has(self, *fragments: str) -> bool:
        text = self.text.lower()
        return any(fragment.lower() in text for fragment in fragments)


class Provider(ABC):
    """Un componente (STT, LLM o TTS) de un proveedor concreto."""

    @property
    def required_env(self) -> list[str]:
        """Variables de entorno que necesita."""
        return []

    @abstractmethod
    def describe(self) -> str:
        """Conexión elegida, para el log. Nunca incluye secretos."""
        ...

    @abstractmethod
    def explain(self, failure: Failure) -> Problem | None:
        """Causa y solución de un error propio del proveedor, o None si no lo reconoce."""
        ...

    @abstractmethod
    def create(self) -> Any:
        """Retorna la instancia compatible con LiveKit."""
        ...


class BaseSTT(Provider):
    """Voz a texto."""


class BaseTTS(Provider):
    """Texto a voz."""


class BaseLLM(Provider):
    """Modelo de lenguaje."""
