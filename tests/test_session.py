import asyncio
import json

import pytest

from wsparcie_rozmowa.audio.types import CaptureError
from wsparcie_rozmowa.session import Session
from wsparcie_rozmowa.stt.base import SttStatus, SttUpdate, Token


class FakeCapture:
    def __init__(self, on_mic, on_loopback):
        self.on_mic, self.on_loopback = on_mic, on_loopback
        self.started = False

    def start(self):
        self.started = True

    def stop(self):
        self.started = False

    def restart(self):
        pass

    def healthy(self):
        return True


class BrokenCapture(FakeCapture):
    def start(self):
        raise CaptureError("brak mikrofonu")


class EchoTranscriber:
    """Każdy fragment audio zamienia na jedno słowo ostateczne + koniec wypowiedzi."""

    def __init__(self, channel, language, diarization, on_event):
        self.diarization = diarization
        self.on_event = on_event
        self.chunks = []
        self.stopped = False

    async def start(self):
        self.on_event(SttStatus("connected"))

    def send_audio(self, chunk):
        self.chunks.append(chunk)
        self.on_event(SttUpdate(final=(Token("słowo", chunk.t_start, chunk.t_end, "1"),), endpoint=True))

    async def stop(self, timeout=10.0):
        self.stopped = True


def make_session(tmp_path, clock, store, capture_cls=FakeCapture):
    def transcriber_factory(channel, language, diarization, on_event):
        store[channel] = EchoTranscriber(channel, language, diarization, on_event)
        return store[channel]

    def capture_factory(on_mic, on_loopback):
        store["capture"] = capture_cls(on_mic, on_loopback)
        return store["capture"]

    return Session(
        language="pl", output_root=tmp_path, transcriber_factory=transcriber_factory,
        capture_factory=capture_factory, provider_name="test",
        on_changed=lambda: None, on_status=lambda: None, clock=clock,
    )


async def test_audio_flows_to_transcript_and_files(tmp_path):
    store = {}
    s = make_session(tmp_path, lambda: 0.0, store)
    await s.start()
    store["capture"].on_mic(bytes(3200))
    store["capture"].on_loopback(bytes(3200))
    await asyncio.sleep(0.01)
    await s.stop()
    assert store["mic"].diarization is False and store["loopback"].diarization is True
    assert store["mic"].stopped and store["loopback"].stopped
    lines = [json.loads(line) for line in (s.folder / "transkrypt.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {(r["channel"], r["speaker"]) for r in lines} == {("mic", "Ja"), ("loopback", "Rozmówca 1")}
    md = (s.folder / "transkrypt.md").read_text(encoding="utf-8")
    assert "Ja:" in md and "Rozmówca 1:" in md
    assert json.loads((s.folder / "meta.json").read_text(encoding="utf-8"))["duration_s"] == 0.0
    assert s.statuses["mic"] == SttStatus("connected")


async def test_loopback_silence_is_filled_to_wall_clock(tmp_path):
    store = {}
    now = [0.0]
    s = make_session(tmp_path, lambda: now[0], store)
    await s.start()
    now[0] = 1.0
    await asyncio.sleep(0.25)
    await s.stop()
    total = sum(c.duration for c in store["loopback"].chunks)
    assert abs(total - 0.9) < 1e-6


async def test_capture_failure_cleans_up(tmp_path):
    store = {}
    s = make_session(tmp_path, lambda: 0.0, store, capture_cls=BrokenCapture)
    with pytest.raises(CaptureError):
        await s.start()
    assert store["mic"].stopped and store["loopback"].stopped
    assert json.loads((s.folder / "meta.json").read_text(encoding="utf-8"))["duration_s"] == 0.0


async def test_stop_is_idempotent(tmp_path):
    s = make_session(tmp_path, lambda: 0.0, {})
    await s.start()
    await s.stop()
    await s.stop()


async def test_stt_handler_error_does_not_propagate(tmp_path):
    s = make_session(tmp_path, lambda: 0.0, {})
    await s.start()

    def boom(entry):
        raise OSError("dysk pełny")

    s.transcript.subscribe(on_finalized=boom, on_changed=lambda: None)
    s._on_stt("loopback", SttUpdate(final=(Token("x", 0.0, 0.5, "1"),), endpoint=True))
    assert s.statuses["loopback"].state == "error"
    await s.stop()
