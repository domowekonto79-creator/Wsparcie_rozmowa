from wsparcie_rozmowa.audio.pacer import Pacer


def test_push_assigns_consecutive_timestamps():
    got = []
    p = Pacer(got.append)
    p.push(bytes(3200))
    p.push(bytes(3200))
    assert [c.t_start for c in got] == [0.0, 0.1]
    assert p.position == 0.2


def test_push_ignores_empty():
    got = []
    p = Pacer(got.append)
    p.push(b"")
    assert got == []


def test_tick_fills_silence_when_lagging():
    got = []
    p = Pacer(got.append)
    p.tick(1.0)
    assert abs(p.position - 0.9) < 1e-9
    assert all(c.pcm == bytes(len(c.pcm)) for c in got)
    assert all(c.duration <= 0.1 + 1e-9 for c in got)


def test_tick_does_nothing_when_not_lagging():
    got = []
    p = Pacer(got.append)
    p.push(bytes(3200 * 9))  # 0,9 s
    got.clear()
    p.tick(1.1)
    assert got == []
