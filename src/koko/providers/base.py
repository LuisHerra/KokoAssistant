import abc
from typing import Any, Dict, Optional
from koko.nlu.schemas import ParsedIntent


class BaseSTTProvider(abc.ABC):
    """Abstract Speech-to-Text provider interface."""
    
    @abc.abstractmethod
    def transcribe(self, pcm_data: bytes, language: Optional[str] = None, **kwargs) -> str:
        pass


class BaseNLUProvider(abc.ABC):
    """Abstract NLU Intent Processor provider interface."""

    @abc.abstractmethod
    def parse_intent(self, text: str) -> ParsedIntent:
        pass

    def parse_intent_list(self, text: str) -> list[ParsedIntent]:
        return [self.parse_intent(text)]


class BaseTTSProvider(abc.ABC):
    """Abstract Text-to-Speech provider interface."""

    @abc.abstractmethod
    def synthesize(self, text: str) -> bytes:
        pass
