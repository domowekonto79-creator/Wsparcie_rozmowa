import asyncio

from wsparcie_rozmowa.audio.null import NullCapture
from wsparcie_rozmowa.stt.base import SttStatus, SttUpdate
from wsparcie_rozmowa.stt.fake import DEMO_SCRIPT, FakeTranscriber


async def test_fake_transcriber_plays_script():
    events = []
    t = FakeTranscriber("mic", "pl", False, events.append, script=[(0.0, None, "Raz dwa")], speed=100.0)
    await t.start()
    await asyncio.sleep(0.2)
    await t.stop()
    finals = [e for e in events if isinstance(e, SttUpdate) and e.final]
    assert len(finals) == 1
    assert "".join(tok.text for tok in finals[0].final) == "Raz dwa"
    assert finals[0].endpoint
    assert events[0] == SttStatus("connected") and events[-1] == SttStatus("stopped")


def test_demo_script_has_both_channels():
    assert DEMO_SCRIPT["mic"] and DEMO_SCRIPT["loopback"]


def test_null_capture_is_healthy():
    c = NullCapture(lambda pcm: None, lambda pcm: None)
    c.start()
    c.restart()
    assert c.healthy()
    c.stop()


async def test_stop_mid_sentence_finalizes_spoken_words():
    events = []
    t = FakeTranscriber("mic", "pl", False, events.append, script=[(0.0, None, "Raz dwa trzy cztery")], speed=1.0)
    await t.start()
    await asyncio.sleep(0.45)  # padły 2 słowa
    await t.stop()
    finals = [e for e in events if isinstance(e, SttUpdate) and e.final]
    assert len(finals) == 1 and "".join(tok.text for tok in finals[0].final) == "Raz dwa"
    assert events[-1] == SttStatus("stopped")
