import numpy as np
import soxr

from .types import SAMPLE_RATE


class Downmixer:
    """Zamienia surowe int16 (dowolna liczba kanałów i częstotliwość) na mono 16 kHz.

    Resampler jest strumieniowy - zachowuje ciągłość między kolejnymi fragmentami.
    """

    def __init__(self, in_rate: int, channels: int) -> None:
        self.channels = channels
        self._resampler = (
            None
            if in_rate == SAMPLE_RATE
            else soxr.ResampleStream(in_rate, SAMPLE_RATE, 1, dtype="int16")
        )

    def process(self, raw: bytes) -> bytes:
        samples = np.frombuffer(raw, dtype=np.int16)
        if self.channels > 1:
            usable = len(samples) - len(samples) % self.channels
            samples = samples[:usable].reshape(-1, self.channels).mean(axis=1).astype(np.int16)
        if self._resampler is not None:
            samples = self._resampler.resample_chunk(samples)
        return samples.astype(np.int16).tobytes()


def rms_level(pcm: bytes) -> float:
    """Poziom sygnału 0.0-1.0 (RMS względem pełnej skali)."""
    if not pcm:
        return 0.0
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    return float(min(1.0, np.sqrt(np.mean(samples**2)) / 32768.0))
