import json

import pytest

from wsparcie_rozmowa.stt.soniox_protocol import build_config, parse_response


def test_build_config():
    cfg = json.loads(build_config("en", diarization=True))
    assert cfg == {
        "model": "stt-rt-v6",
        "audio_format": "pcm_s16le",
        "sample_rate": 16000,
        "num_channels": 1,
        "language_hints": ["en"],
        "language_hints_strict": True,
        "enable_speaker_diarization": True,
        "enable_endpoint_detection": True,
    }


def test_parse_splits_final_and_partial_and_applies_offset():
    raw = json.dumps({
        "tokens": [
            {"text": "Dzień", "start_ms": 100, "end_ms": 400, "is_final": True, "speaker": "1"},
            {"text": " dobry", "start_ms": 450, "end_ms": 700, "is_final": False, "speaker": "1"},
        ],
        "final_audio_proc_ms": 400,
        "total_audio_proc_ms": 700,
    })
    r = parse_response(raw, offset=10.0)
    [final] = r.update.final
    assert (final.text, final.speaker) == ("Dzień", "1")
    assert (final.t_start, final.t_end) == pytest.approx((10.1, 10.4))
    assert [t.text for t in r.update.partial] == [" dobry"]
    assert r.final_audio_s == 0.4
    assert not r.update.endpoint
    assert not r.finished
    assert r.error_code is None


def test_end_token_marks_endpoint_and_is_not_text():
    raw = json.dumps({"tokens": [
        {"text": "Tak", "start_ms": 0, "end_ms": 200, "is_final": True},
        {"text": "<end>", "is_final": True},
    ]})
    r = parse_response(raw, 0.0)
    assert r.update.endpoint
    assert [t.text for t in r.update.final] == ["Tak"]


def test_fin_token_is_ignored():
    r = parse_response(json.dumps({"tokens": [{"text": "<fin>", "is_final": True}]}), 0.0)
    assert r.update.final == ()
    assert not r.update.endpoint


def test_finished_and_error():
    assert parse_response(json.dumps({"tokens": [], "finished": True}), 0.0).finished
    e = parse_response(json.dumps({"tokens": [], "error_code": 401, "error_message": "bad key"}), 0.0)
    assert (e.error_code, e.error_message) == (401, "bad key")


def test_build_config_can_disable_endpoint_detection():
    cfg = json.loads(build_config("pl", diarization=True, endpoint_detection=False))
    assert cfg["enable_endpoint_detection"] is False
