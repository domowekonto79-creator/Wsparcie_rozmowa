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


class QuietTranscriber(EchoTranscriber):
    """Nie zamienia audio na słowa - zdarzenia podaje test."""

    def send_audio(self, chunk):
        self.chunks.append(chunk)


def make_session(tmp_path, clock, store, capture_cls=FakeCapture, transcriber_cls=EchoTranscriber):
    def transcriber_factory(channel, language, diarization, on_event):
        store[channel] = transcriber_cls(channel, language, diarization, on_event)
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


def disk_full(entry):
    raise OSError(28, "No space left on device")


async def test_disk_full_on_stale_close_keeps_session_alive_and_stop_cleans_up(tmp_path):
    store = {}
    now = [0.0]
    s = make_session(tmp_path, lambda: now[0], store, transcriber_cls=QuietTranscriber)
    await s.start()
    s._writer.add = disk_full
    s._on_stt("loopback", SttUpdate(final=(Token("Tak", 0.0, 0.5, "1"),)))  # bez <end>: zamknie finalize_stale
    now[0] = 5.0
    await asyncio.sleep(0.35)
    assert not s._ticker.done()
    assert s.statuses["loopback"].state == "error"
    await s.stop()
    assert not store["capture"].started
    assert store["mic"].stopped and store["loopback"].stopped
    assert json.loads((s.folder / "meta.json").read_text(encoding="utf-8"))["duration_s"] == 5.0


async def test_stop_closes_files_even_if_transcriber_stop_fails(tmp_path):
    store = {}
    s = make_session(tmp_path, lambda: 0.0, store, transcriber_cls=QuietTranscriber)
    await s.start()

    async def broken_stop(timeout=10.0):
        raise RuntimeError("stop padł")

    store["mic"].stop = broken_stop
    s._on_stt("loopback", SttUpdate(final=(Token("Otwarte", 0.0, 0.5, "1"),)))  # wypowiedź otwarta
    await s.stop()
    assert store["loopback"].stopped
    lines = (s.folder / "transkrypt.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["text"] for line in lines] == ["Otwarte"]
    assert json.loads((s.folder / "meta.json").read_text(encoding="utf-8"))["duration_s"] == 0.0


async def test_tick_closes_stale_utterance(tmp_path):
    store = {}
    now = [0.0]
    s = make_session(tmp_path, lambda: now[0], store, transcriber_cls=QuietTranscriber)
    await s.start()
    s._on_stt("loopback", SttUpdate(final=(Token("Tak", 0.0, 0.5, "1"),)))
    now[0] = 4.0
    await asyncio.sleep(0.25)
    assert [e.text for e in s.transcript.entries()] == ["Tak"]
    await s.stop()


class SickCapture(FakeCapture):
    def __init__(self, on_mic, on_loopback):
        super().__init__(on_mic, on_loopback)
        self.restarts = 0

    def healthy(self):
        return False

    def restart(self):
        self.restarts += 1
        raise CaptureError("Nie znaleziono mikrofonu")


async def test_health_check_restarts_capture_and_reports_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(Session, "HEALTH_EVERY", 1)
    store = {}
    s = make_session(tmp_path, lambda: 0.0, store, capture_cls=SickCapture)
    await s.start()
    await asyncio.sleep(0.25)
    assert store["capture"].restarts >= 1
    assert s.capture_message == "Nie znaleziono mikrofonu"
    assert not s._ticker.done()
    await s.stop()


async def test_levels_follow_audio_and_decay(tmp_path):
    store = {}
    now = [0.0]
    s = make_session(tmp_path, lambda: now[0], store, transcriber_cls=QuietTranscriber)
    await s.start()
    store["capture"].on_mic(bytes([0xFF, 0x3F]) * 1600)  # ~0,5 pełnej skali
    await asyncio.sleep(0.01)
    assert s.levels["mic"] > 0.4 and s.levels["loopback"] == 0.0
    now[0] = 1.0
    await asyncio.sleep(0.15)
    assert s.levels["mic"] == 0.0
    await s.stop()


def test_audio_callback_after_loop_closed_is_silent(tmp_path):
    s = make_session(tmp_path, lambda: 0.0, {})
    loop = asyncio.new_event_loop()
    loop.close()
    s._from_thread(loop, "mic")(bytes(3200))  # nie rzuca w wątku PortAudio


async def test_error_in_tick_does_not_kill_ticker(tmp_path):
    store = {}
    now = [0.0]
    s = make_session(tmp_path, lambda: now[0], store, transcriber_cls=QuietTranscriber)
    await s.start()
    s._on_stt("loopback", SttUpdate(final=(Token("Tak", 0.0, 0.5, "1"),)))

    def ui_bug():
        raise RuntimeError("błąd odświeżania")

    s.transcript.subscribe(on_changed=ui_bug)
    now[0] = 4.0
    await asyncio.sleep(0.25)  # finalize_stale -> on_changed rzuca w pętli sesji
    assert not s._ticker.done()
    await s.stop()
    assert not store["capture"].started
