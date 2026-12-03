import pytest

from wsparcie_rozmowa.audio.pacer import Pacer


def test_push_assigns_consecutive_timestamps():
    got = []
    p = Pacer(got.append)
    p.push(bytes(3200))
    p.push(bytes(3200))
    assert [c.t_start for c in got] == pytest.approx([0.0, 0.1])
    assert p.position == pytest.approx(0.2)


def test_push_ignores_empty():
    got = []
    p = Pacer(got.append)
    p.push(b"")
    assert got == []


def test_tick_fills_silence_when_channel_is_idle():
    got = []
    p = Pacer(got.append)
    p.tick(1.0)
    assert p.position == pytest.approx(0.9)
    assert all(c.pcm == bytes(len(c.pcm)) for c in got)
    assert all(c.duration <= 0.1 + 1e-9 for c in got)


def test_tick_does_nothing_when_not_lagging():
    got = []
    p = Pacer(got.append)
    p.push(bytes(3200 * 9))  # 0,9 s
    got.clear()
    p.tick(1.1)
    assert got == []


def test_late_but_flowing_audio_is_not_padded():
    got = []
    p = Pacer(got.append)
    p.push(bytes(3200))  # 0,1 s
    p.tick(0.2)          # dane właśnie przyszły
    p.tick(0.5)          # oś opóźniona o 0,4 s, ale kanał nie milczy od 0,4 s
    assert p.position == pytest.approx(0.1)
    assert len(got) == 1


def test_push_after_padding_continues_timeline():
    got = []
    p = Pacer(got.append)
    p.tick(1.0)          # cisza do 0,9 s
    p.push(bytes(3200))
    assert got[-1].t_start == pytest.approx(0.9)
    assert p.position == pytest.approx(1.0)
