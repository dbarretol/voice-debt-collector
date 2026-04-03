from abc import ABC, abstractmethod
from typing import Any


class BaseSTT(ABC):
    @abstractmethod
    def create(self) -> Any:
        """Retorna instancia STT compatible con LiveKit."""
        ...


class BaseTTS(ABC):
    @abstractmethod
    def create(self) -> Any:
        """Retorna instancia TTS compatible con LiveKit."""
        ...


class BaseLLM(ABC):
    @abstractmethod
    def create(self) -> Any:
        """Retorna instancia LLM compatible con LiveKit."""
        ...
