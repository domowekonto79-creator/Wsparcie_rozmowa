"""CaptureManager na atrapie PyAudioWPatch - bez otwierania prawdziwych urządzeń audio."""
import time
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("pyaudiowpatch")

from wsparcie_rozmowa.audio import capture  # noqa: E402
from wsparcie_rozmowa.audio.types import CaptureError  # noqa: E402

MIC = {"index": 0, "name": "Mikrofon (USB)", "maxInputChannels": 2, "defaultSampleRate": 48000.0}
LOOP = {"index": 1, "name": "Słuchawki (USB) [Loopback]", "maxInputChannels": 2, "defaultSampleRate": 48000.0}


class FakeStream:
    def __init__(self, pa, kwargs):
        self.pa, self.kwargs = pa, kwargs
        self.active, self.closed = True, False

    def stop_stream(self):
        if self.pa.cfg.stop_error:
            raise self.pa.cfg.stop_error
        self.active = False

    def close(self):
        self.closed = True
        self.pa.streams.discard(self)

    def is_active(self):
        return self.active and not self.closed


class FakePyAudio:
    def __init__(self, cfg):
        if cfg.init_error:
            raise cfg.init_error
        self.cfg = cfg
        self.streams: set[FakeStream] = set()
        self.terminated = False
        cfg.instances.append(self)

    def get_host_api_info_by_type(self, host_api_type):
        return {"defaultInputDevice": self.cfg.default_input}

    def get_device_info_by_index(self, index):
        return dict(MIC)

    def get_default_wasapi_loopback(self):
        if self.cfg.loopback_error:
            raise self.cfg.loopback_error
        return dict(LOOP)

    def open(self, **kwargs):
        if kwargs["input_device_index"] in self.cfg.open_fails:
            raise OSError(-9985, "Device unavailable")
        stream = FakeStream(self, kwargs)
        self.streams.add(stream)
        return stream

    def terminate(self):
        for stream in list(self.streams):
            stream.close()
        self.terminated = True


@pytest.fixture
def fake(monkeypatch):
    cfg = SimpleNamespace(instances=[], init_error=None, loopback_error=None, stop_error=None,
                          default_input=0, open_fails=set())
    module = SimpleNamespace(PyAudio=lambda: FakePyAudio(cfg), paWASAPI=13, paInt16=8, paContinue=0)
    monkeypatch.setattr(capture, "pyaudio", module)
    return cfg


def all_closed(cfg):
    return all(pa.terminated and not pa.streams for pa in cfg.instances)


def test_opens_both_streams_in_native_format(fake):
    cm = capture.CaptureManager(lambda b: None, lambda b: None)
    cm.start()
    pa = fake.instances[0]
    opened = sorted((s.kwargs for s in pa.streams), key=lambda k: k["input_device_index"])
    assert [k["input_device_index"] for k in opened] == [0, 1]
    assert all(k["channels"] == 2 and k["rate"] == 48000 and k["frames_per_buffer"] == 4800 for k in opened)
    assert (cm.mic_name, cm.loopback_name) == (MIC["name"], LOOP["name"])
    assert cm.healthy()
    cm.stop()
    assert all_closed(fake)


def test_callback_delivers_16k_mono_and_survives_handler_error(fake):
    got = []

    def on_mic(pcm):
        got.append(pcm)
        raise ValueError("błąd odbiorcy")

    cm = capture.CaptureManager(on_mic, lambda b: None)
    cm.start()
    mic = next(s for s in fake.instances[0].streams if s.kwargs["input_device_index"] == 0)
    stereo = np.zeros((4800, 2), dtype=np.int16).tobytes()  # 100 ms, 48 kHz, stereo
    result = mic.kwargs["stream_callback"](stereo, 4800, {}, 0)
    assert result == (None, 0)
    assert len(got) == 1 and len(got[0]) <= 1600 * 2
    cm.stop()


def test_missing_microphone_is_capture_error_and_portaudio_terminated(fake):
    fake.default_input = -1
    cm = capture.CaptureManager(lambda b: None, lambda b: None)
    with pytest.raises(CaptureError, match="mikrofonu"):
        cm.start()
    assert all_closed(fake)
    assert not cm.healthy()


def test_missing_output_device_is_capture_error(fake):
    fake.loopback_error = LookupError("No analogue")
    cm = capture.CaptureManager(lambda b: None, lambda b: None)
    with pytest.raises(CaptureError, match="wyjściowego"):
        cm.start()
    assert all_closed(fake)


def test_loopback_open_failure_closes_already_opened_mic(fake):
    fake.open_fails = {1}
    cm = capture.CaptureManager(lambda b: None, lambda b: None)
    with pytest.raises(CaptureError):
        cm.start()
    assert all_closed(fake)
    assert cm._streams == []


def test_unexpected_library_error_is_capture_error_and_portaudio_terminated(fake):
    # np. ValueError/KeyError z PyAudioWPatch - bez terminate() PortAudio zostaje zainicjowane
    # i kolejne restarty nie odświeżają listy urządzeń
    fake.loopback_error = ValueError("`info_dict` must represent an output device")
    cm = capture.CaptureManager(lambda b: None, lambda b: None)
    with pytest.raises(CaptureError):
        cm.start()
    assert all_closed(fake)


def test_portaudio_init_failure_is_capture_error(fake):
    fake.init_error = OSError(-9999, "Unanticipated host error")
    cm = capture.CaptureManager(lambda b: None, lambda b: None)
    with pytest.raises(CaptureError):
        cm.start()


def test_stop_finishes_even_if_stream_stop_fails(fake):
    cm = capture.CaptureManager(lambda b: None, lambda b: None)
    cm.start()
    fake.stop_error = OSError(-9988, "Stream closed")
    cm.stop()
    assert all_closed(fake)
    assert cm._pa is None


def test_restart_reinitializes_portaudio(fake):
    cm = capture.CaptureManager(lambda b: None, lambda b: None)
    cm.start()
    cm.restart()
    assert len(fake.instances) == 2
    assert fake.instances[0].terminated and not fake.instances[1].terminated
    cm.stop()
    assert all_closed(fake)


def test_unhealthy_when_mic_silent_but_silent_loopback_is_fine(fake):
    cm = capture.CaptureManager(lambda b: None, lambda b: None)
    cm.start()
    assert cm.healthy()  # loopback bez danych - normalne
    cm._last_mic = time.monotonic() - capture.MIC_SILENCE_LIMIT - 0.1
    assert not cm.healthy()
    cm.stop()


def test_unhealthy_when_stream_inactive(fake):
    cm = capture.CaptureManager(lambda b: None, lambda b: None)
    cm.start()
    next(iter(fake.instances[0].streams)).active = False
    assert not cm.healthy()
    cm.stop()
