from typing import Callable

from .types import BYTES_PER_SAMPLE, SAMPLE_RATE, AudioChunk


class Pacer:
    """Utrzymuje oś czasu audio kanału zgodną z zegarem sesji.

    Loopback WASAPI nie dostarcza danych w ciszy. Gdy oś kanału opóźnia się
    o więcej niż MAX_LAG, dosypujemy ciszę - dzięki temu czasy zwracane przez
    dostawcę transkrypcji odpowiadają czasowi sesji, a połączenie nie wygasa.
    """

    MAX_LAG = 0.3
    TARGET_LAG = 0.1

    def __init__(self, emit: Callable[[AudioChunk], None]) -> None:
        self._emit = emit
        self._samples = 0

    @property
    def position(self) -> float:
        return self._samples / SAMPLE_RATE

    def push(self, pcm: bytes) -> None:
        if not pcm:
            return
        chunk = AudioChunk(self.position, pcm)
        self._samples += len(pcm) // BYTES_PER_SAMPLE
        self._emit(chunk)

    def tick(self, now: float) -> None:
        """now: sekundy od startu sesji."""
        if now - self.position <= self.MAX_LAG:
            return
        missing = int((now - self.TARGET_LAG - self.position) * SAMPLE_RATE)
        step = SAMPLE_RATE // 10
        while missing > 0:
            n = min(step, missing)
            self.push(bytes(n * BYTES_PER_SAMPLE))
            missing -= n
