from dataclasses import dataclass
from typing import Callable, Literal, Protocol

from ..audio.types import AudioChunk

Channel = Literal["mic", "loopback"]


@dataclass(frozen=True)
class Token:
    """Fragment tekstu z czasem na osi sesji (sekundy). Tekst zawiera wiodące spacje."""

    text: str
    t_start: float
    t_end: float
    speaker: str | None = None


@dataclass(frozen=True)
class SttUpdate:
    """Jedna odpowiedź dostawcy.

    final   - nowe tokeny ostateczne (dopisywane; każdy przychodzi tylko raz),
    partial - bieżący ogon wstępny (zastępuje poprzedni),
    endpoint - dostawca wykrył koniec wypowiedzi.
    """

    final: tuple[Token, ...] = ()
    partial: tuple[Token, ...] = ()
    endpoint: bool = False


@dataclass(frozen=True)
class SttStatus:
    state: Literal["connecting", "connected", "reconnecting", "stopped", "error"]
    message: str = ""


@dataclass(frozen=True)
class SttGap:
    """Audio z tego przedziału zostało utracone (nie zostanie przetranskrybowane)."""

    t_start: float
    t_end: float


SttEvent = SttUpdate | SttStatus | SttGap
OnSttEvent = Callable[[SttEvent], None]


class Transcriber(Protocol):
    async def start(self) -> None: ...

    def send_audio(self, chunk: AudioChunk) -> None:
        """Dodaje fragment audio do wysłania. Wolno wołać tylko z wątku pętli zdarzeń."""
        ...

    async def stop(self, timeout: float = 10.0) -> None: ...


# (kanał, język, diaryzacja, on_event) -> Transcriber
TranscriberFactory = Callable[[Channel, str, bool, OnSttEvent], Transcriber]
