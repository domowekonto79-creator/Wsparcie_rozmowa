import asyncio
import logging

from ..audio.types import AudioChunk
from .base import Channel, OnSttEvent, SttStatus, SttUpdate, Token

log = logging.getLogger(__name__)

Line = tuple[float, str | None, str]  # (czas startu [s], id mówcy, zdanie)

DEMO_SCRIPT: dict[str, list[Line]] = {
    "loopback": [
        (1.0, "1", "Dzień dobry, jak wygląda u państwa proces wdrożenia i ile on trwa?"),
        (12.0, "2", "A czy w tym czasie są przewidziane szkolenia dla naszego zespołu bezpieczeństwa?"),
    ],
    "mic": [
        (6.0, None, "Standardowo zajmuje to od czterech do sześciu tygodni, zależnie od zakresu."),
        (18.0, None, "Tak, szkolenia są częścią każdego wdrożenia."),
    ],
}
WORD_SECONDS = 0.3


class FakeTranscriber:
    """Odtwarza scenariusz rozmowy słowo po słowie - bez sieci i bez audio."""

    def __init__(
        self,
        channel: Channel,
        language: str,
        diarization: bool,
        on_event: OnSttEvent,
        script: list[Line] | None = None,
        speed: float = 1.0,
    ) -> None:
        self._on_event = on_event
        self._script = script if script is not None else DEMO_SCRIPT[channel]
        self._speed = speed
        self._task: asyncio.Task | None = None
        self._spoken: list[Token] = []  # słowa bieżącego zdania (jeszcze wstępne)

    async def start(self) -> None:
        self._on_event(SttStatus("connected"))
        self._task = asyncio.create_task(self._play())

    def send_audio(self, chunk: AudioChunk) -> None:
        pass

    async def stop(self, timeout: float = 10.0) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            except Exception:
                log.exception("Atrapa transkrypcji: zadanie zakończyło się wyjątkiem")
        if self._spoken:  # jak Soniox przy zatrzymaniu: rozpoczęte zdanie staje się ostateczne
            self._on_event(SttUpdate(final=tuple(self._spoken), endpoint=True))
            self._spoken = []
        self._on_event(SttStatus("stopped"))

    async def _play(self) -> None:
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        for at, speaker, sentence in self._script:
            delay = at / self._speed - (loop.time() - t0)
            if delay > 0:
                await asyncio.sleep(delay)
            tokens: list[Token] = []
            self._spoken = tokens
            for i, word in enumerate(sentence.split(" ")):
                start = at + i * WORD_SECONDS
                text = word if i == 0 else " " + word
                tokens.append(Token(text, start, start + WORD_SECONDS * 0.8, speaker))
                self._on_event(SttUpdate(partial=tuple(tokens)))
                await asyncio.sleep(WORD_SECONDS / self._speed)
            self._spoken = []
            self._on_event(SttUpdate(final=tuple(tokens), endpoint=True))
