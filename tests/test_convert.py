import numpy as np
import pytest

from wsparcie_rozmowa.audio.convert import Downmixer, rms_level
from wsparcie_rozmowa.audio.types import AudioChunk


def _sine(rate, seconds, freq=440.0, amp=16384):
    t = np.arange(int(rate * seconds)) / rate
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.int16)


def test_chunk_duration_and_end():
    c = AudioChunk(1.0, bytes(3200))
    assert c.duration == pytest.approx(0.1)
    assert c.t_end == pytest.approx(1.1)


def test_stereo_48k_becomes_mono_16k():
    mono = _sine(48_000, 1.0)
    stereo = np.column_stack([mono, mono]).reshape(-1)
    d = Downmixer(in_rate=48_000, channels=2)
    out = b""
    for i in range(10):
        part = stereo[i * 9600:(i + 1) * 9600]  # 100 ms stereo = 4800 ramek x 2
        out += d.process(part.tobytes())
    n = len(out) // 2
    assert 14_000 <= n <= 16_000
    assert abs(rms_level(out) - 0.3536) < 0.03


def test_16k_mono_passes_through_unchanged():
    mono = _sine(16_000, 0.1)
    d = Downmixer(in_rate=16_000, channels=1)
    assert d.process(mono.tobytes()) == mono.tobytes()


def test_downmix_averages_channels():
    left = np.full(160, 1000, dtype=np.int16)
    right = np.full(160, 3000, dtype=np.int16)
    stereo = np.column_stack([left, right]).reshape(-1)
    d = Downmixer(in_rate=16_000, channels=2)
    out = np.frombuffer(d.process(stereo.tobytes()), dtype=np.int16)
    assert len(out) == 160
    assert np.all(out == 2000)


def test_rms_level():
    assert rms_level(b"") == 0.0
    assert rms_level(np.zeros(1600, dtype=np.int16).tobytes()) == 0.0
    assert abs(rms_level(_sine(16_000, 0.1).tobytes()) - 0.3536) < 0.01


def test_mono_48k_becomes_16k():
    d = Downmixer(in_rate=48_000, channels=1)
    out = b"".join(d.process(_sine(48_000, 0.1).tobytes()) for _ in range(10))
    assert 14_000 <= len(out) // 2 <= 16_000
