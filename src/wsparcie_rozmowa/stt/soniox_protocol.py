import json
from dataclasses import dataclass

from .base import SttUpdate, Token

EU_URL = "wss://stt-rt.eu.soniox.com/transcribe-websocket"
MODEL = "stt-rt-v6"
FATAL_ERROR_CODES = frozenset({400, 401, 402, 403})
END_TOKEN = "<end>"
FIN_TOKEN = "<fin>"


def build_config(language: str, diarization: bool, endpoint_detection: bool = True) -> str:
    return json.dumps({
        "model": MODEL,
        "audio_format": "pcm_s16le",
        "sample_rate": 16000,
        "num_channels": 1,
        "language_hints": [language],
        "language_hints_strict": True,
        "enable_speaker_diarization": diarization,
        "enable_endpoint_detection": endpoint_detection,
    })


@dataclass(frozen=True)
class ParsedResponse:
    update: SttUpdate
    final_audio_s: float | None
    finished: bool
    error_code: int | None
    error_message: str


def parse_response(raw: str, offset: float) -> ParsedResponse:
    """offset: czas sesji (s) odpowiadający początkowi audio wysłanego na tym połączeniu."""
    msg = json.loads(raw)
    final: list[Token] = []
    partial: list[Token] = []
    endpoint = False
    for t in msg.get("tokens", []):
        text = t.get("text", "")
        if text == END_TOKEN:
            endpoint = True
            continue
        if text == FIN_TOKEN:
            continue
        token = Token(
            text=text,
            t_start=offset + t.get("start_ms", 0) / 1000,
            t_end=offset + t.get("end_ms", 0) / 1000,
            speaker=t.get("speaker"),
        )
        (final if t.get("is_final") else partial).append(token)
    fap = msg.get("final_audio_proc_ms")
    return ParsedResponse(
        update=SttUpdate(tuple(final), tuple(partial), endpoint),
        final_audio_s=None if fap is None else fap / 1000,
        finished=bool(msg.get("finished")),
        error_code=msg.get("error_code"),
        error_message=msg.get("error_message", ""),
    )
