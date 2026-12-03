from dataclasses import dataclass

SAMPLE_RATE = 16_000
BYTES_PER_SAMPLE = 2


class CaptureError(RuntimeError):
    """Nie da się uruchomić przechwytu dźwięku (brak urządzenia, błąd WASAPI)."""


@dataclass(frozen=True)
class AudioChunk:
    """Fragment PCM s16le, 16 kHz, mono, z czasem startu na osi sesji (sekundy)."""

    t_start: float
    pcm: bytes

    @property
    def duration(self) -> float:
        return len(self.pcm) / (SAMPLE_RATE * BYTES_PER_SAMPLE)

    @property
    def t_end(self) -> float:
        return self.t_start + self.duration
