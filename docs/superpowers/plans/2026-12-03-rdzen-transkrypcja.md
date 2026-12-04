# Wsparcie rozmowy — część 1 (rdzeń): plan implementacji

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Aplikacja Windows, która przechwytuje mikrofon i dźwięk systemu, transkrybuje oba kanały na żywo przez Soniox (region UE) z podziałem na mówców, pokazuje transkrypt w okienku na wierzchu i zapisuje go na dysk.

**Architecture:** Jeden proces Pythona: Qt (PySide6) + asyncio połączone przez `qasync`. Audio z wątków PortAudio trafia przez `call_soon_threadsafe` do `Session`, która przez `Pacer` wysyła je do dwóch instancji `Transcriber` (mikrofon bez diaryzacji, loopback z diaryzacją). Zdarzenia transkrypcji składa `Transcript`, który powiadamia zapis (`SessionWriter`) i UI.

**Tech Stack:** Python 3.12, uv, PySide6 ≥ 6.8, qasync, PyAudioWPatch (WASAPI loopback), numpy, soxr, websockets ≥ 14, keyring, platformdirs, pytest + pytest-asyncio.

**Specyfikacja:** `docs/superpowers/specs/2026-12-03-rdzen-transkrypcja-design.md`

---

## Struktura plików

| Plik | Odpowiedzialność |
|---|---|
| `pyproject.toml`, `.python-version`, `uruchom.bat` | Projekt, zależności, uruchamianie |
| `src/wsparcie_rozmowa/__init__.py` | `__version__` |
| `src/wsparcie_rozmowa/__main__.py` | `python -m wsparcie_rozmowa` |
| `src/wsparcie_rozmowa/audio/types.py` | `AudioChunk`, `CaptureError`, stałe formatu |
| `src/wsparcie_rozmowa/audio/convert.py` | `Downmixer` (→ 16 kHz mono), `rms_level` |
| `src/wsparcie_rozmowa/audio/pacer.py` | `Pacer`: znaczniki czasu + dosypywanie ciszy |
| `src/wsparcie_rozmowa/audio/capture.py` | `CaptureManager`: mikrofon + loopback WASAPI |
| `src/wsparcie_rozmowa/audio/null.py` | `NullCapture` (tryb demo) |
| `src/wsparcie_rozmowa/stt/base.py` | `Token`, `SttUpdate`, `SttStatus`, `SttGap`, `Transcriber` |
| `src/wsparcie_rozmowa/stt/soniox_protocol.py` | `build_config`, `parse_response` |
| `src/wsparcie_rozmowa/stt/soniox.py` | `SonioxTranscriber` |
| `src/wsparcie_rozmowa/stt/fake.py` | `FakeTranscriber` (tryb demo) |
| `src/wsparcie_rozmowa/transcript/model.py` | `Utterance`, `Gap`, `Transcript` |
| `src/wsparcie_rozmowa/storage/writer.py` | `SessionWriter`, `create_session_dir`, `fmt_time` |
| `src/wsparcie_rozmowa/config.py` | `Settings`, ustawienia w JSON, klucz w keyring |
| `src/wsparcie_rozmowa/session.py` | `Session`: orkiestracja sesji |
| `src/wsparcie_rozmowa/ui/render.py` | transkrypt → HTML |
| `src/wsparcie_rozmowa/ui/dialogs.py` | okna modalne bez zagnieżdżonej pętli |
| `src/wsparcie_rozmowa/ui/settings.py` | `SettingsDialog` |
| `src/wsparcie_rozmowa/ui/overlay.py` | `OverlayWindow` |
| `src/wsparcie_rozmowa/app.py` | `main()`, logowanie, tryb `--demo` |
| `scripts/sprawdz_audio.py` | ręczny test przechwytu |
| `scripts/test_soniox_plik.py` | ręczny test Soniox na pliku WAV |
| `tests/test_*.py` | testy (płaski katalog, unikalne nazwy) |

Wszystkie polecenia uruchamiaj w katalogu `D:\claude\Wsparcie_rozmowa`.

---

### Task 1: Szkielet projektu

**Files:**
- Create: `pyproject.toml`, `.python-version`, `src/wsparcie_rozmowa/__init__.py`, `src/wsparcie_rozmowa/__main__.py`, puste `__init__.py` w `audio/`, `stt/`, `transcript/`, `storage/`, `ui/`
- Test: `tests/test_smoke.py`

- [ ] **Step 1: Zainstaluj uv (jeśli brak)**

Run: `uv --version`
Jeśli „command not found”: poproś użytkownika o uruchomienie w PowerShell `winget install --id astral-sh.uv -e`, a potem otwarcie nowego terminala. Expected po instalacji: `uv 0.x.y`.

- [ ] **Step 2: Utwórz `pyproject.toml`**

```toml
[project]
name = "wsparcie-rozmowa"
version = "0.1.0"
description = "Asystent rozmów: transkrypcja na żywo (część 1: rdzeń)"
requires-python = ">=3.12"
dependencies = [
    "PySide6>=6.8",
    "qasync>=0.27",
    "PyAudioWPatch>=0.2.12; sys_platform == 'win32'",
    "numpy>=2.0",
    "soxr>=0.5",
    "websockets>=14",
    "keyring>=25",
    "platformdirs>=4",
]

[project.scripts]
wsparcie-rozmowa = "wsparcie_rozmowa.app:main"

[dependency-groups]
dev = ["pytest>=8", "pytest-asyncio>=0.24"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/wsparcie_rozmowa"]

[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
```

- [ ] **Step 3: Utwórz `.python-version`**

```
3.12
```

- [ ] **Step 4: Utwórz pakiet**

`src/wsparcie_rozmowa/__init__.py`:
```python
__version__ = "0.1.0"
```

`src/wsparcie_rozmowa/__main__.py`:
```python
from .app import main

main()
```

Puste pliki: `src/wsparcie_rozmowa/audio/__init__.py`, `src/wsparcie_rozmowa/stt/__init__.py`, `src/wsparcie_rozmowa/transcript/__init__.py`, `src/wsparcie_rozmowa/storage/__init__.py`, `src/wsparcie_rozmowa/ui/__init__.py`.

- [ ] **Step 5: Napisz test dymny**

`tests/test_smoke.py`:
```python
from wsparcie_rozmowa import __version__


def test_version():
    assert __version__ == "0.1.0"
```

- [ ] **Step 6: Zainstaluj zależności i uruchom test**

Run: `uv sync && uv run pytest -q`
Expected: `1 passed`

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml .python-version uv.lock src tests
git commit -m "chore: szkielet projektu (uv, pakiet, pytest)"
```

---

### Task 2: Typy audio i konwersja do 16 kHz mono

**Files:**
- Create: `src/wsparcie_rozmowa/audio/types.py`, `src/wsparcie_rozmowa/audio/convert.py`
- Test: `tests/test_convert.py`

- [ ] **Step 1: Napisz testy**

`tests/test_convert.py`:
```python
import numpy as np

from wsparcie_rozmowa.audio.convert import Downmixer, rms_level
from wsparcie_rozmowa.audio.types import AudioChunk


def _sine(rate, seconds, freq=440.0, amp=16384):
    t = np.arange(int(rate * seconds)) / rate
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.int16)


def test_chunk_duration_and_end():
    c = AudioChunk(1.0, bytes(3200))
    assert c.duration == 0.1
    assert c.t_end == 1.1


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
```

- [ ] **Step 2: Uruchom — ma się nie udać**

Run: `uv run pytest tests/test_convert.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wsparcie_rozmowa.audio.convert'`

- [ ] **Step 3: Implementacja**

`src/wsparcie_rozmowa/audio/types.py`:
```python
from dataclasses import dataclass

SAMPLE_RATE = 16_000
BYTES_PER_SAMPLE = 2


class CaptureError(RuntimeError):
    """Nie da się uruchomić przechwytu dźwięku (brak urządzenia, błąd WASAPI)."""


@dataclass(frozen=True)
class AudioChunk:
    """Fragment PCM s16le, 16 kHz, mono, z czasem startu na osi sesji (sekundy)."""

    t_start: float
    pcm: bytes

    @property
    def duration(self) -> float:
        return len(self.pcm) / (SAMPLE_RATE * BYTES_PER_SAMPLE)

    @property
    def t_end(self) -> float:
        return self.t_start + self.duration
```

`src/wsparcie_rozmowa/audio/convert.py`:
```python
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
```

- [ ] **Step 4: Uruchom — ma przejść**

Run: `uv run pytest tests/test_convert.py -v`
Expected: `5 passed`

- [ ] **Step 5: Commit**

```bash
git add src/wsparcie_rozmowa/audio tests/test_convert.py
git commit -m "feat(audio): typy audio i konwersja do 16 kHz mono"
```

---

### Task 3: Pacer — oś czasu i dosypywanie ciszy

**Files:**
- Create: `src/wsparcie_rozmowa/audio/pacer.py`
- Test: `tests/test_pacer.py`

- [ ] **Step 1: Napisz testy**

`tests/test_pacer.py`:
```python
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
```

- [ ] **Step 2: Uruchom — ma się nie udać**

Run: `uv run pytest tests/test_pacer.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implementacja**

`src/wsparcie_rozmowa/audio/pacer.py`:
```python
from typing import Callable

from .types import BYTES_PER_SAMPLE, SAMPLE_RATE, AudioChunk


class Pacer:
    """Utrzymuje oś czasu audio kanału zgodną z zegarem sesji.

    Loopback WASAPI nie dostarcza danych w ciszy. Gdy oś kanału opóźnia się
    o więcej niż MAX_LAG, dosypujemy ciszę - dzięki temu czasy zwracane przez
    dostawcę transkrypcji odpowiadają czasowi sesji, a połączenie nie wygasa.
    """

    MAX_LAG = 0.3
    TARGET_LAG = 0.1

    def __init__(self, emit: Callable[[AudioChunk], None]) -> None:
        self._emit = emit
        self._samples = 0

    @property
    def position(self) -> float:
        return self._samples / SAMPLE_RATE

    def push(self, pcm: bytes) -> None:
        if not pcm:
            return
        chunk = AudioChunk(self.position, pcm)
        self._samples += len(pcm) // BYTES_PER_SAMPLE
        self._emit(chunk)

    def tick(self, now: float) -> None:
        """now: sekundy od startu sesji."""
        if now - self.position <= self.MAX_LAG:
            return
        missing = int((now - self.TARGET_LAG - self.position) * SAMPLE_RATE)
        step = SAMPLE_RATE // 10
        while missing > 0:
            n = min(step, missing)
            self.push(bytes(n * BYTES_PER_SAMPLE))
            missing -= n
```

- [ ] **Step 4: Uruchom — ma przejść**

Run: `uv run pytest tests/test_pacer.py -v`
Expected: `4 passed`

- [ ] **Step 5: Commit**

```bash
git add src/wsparcie_rozmowa/audio/pacer.py tests/test_pacer.py
git commit -m "feat(audio): Pacer - oś czasu kanału i dosypywanie ciszy"
```

---

### Task 4: Interfejs transkrypcji i protokół Soniox

**Files:**
- Create: `src/wsparcie_rozmowa/stt/base.py`, `src/wsparcie_rozmowa/stt/soniox_protocol.py`
- Test: `tests/test_soniox_protocol.py`

- [ ] **Step 1: Napisz testy**

`tests/test_soniox_protocol.py`:
```python
import json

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
    assert [(t.text, t.t_start, t.t_end, t.speaker) for t in r.update.final] == [("Dzień", 10.1, 10.4, "1")]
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
```

- [ ] **Step 2: Uruchom — ma się nie udać**

Run: `uv run pytest tests/test_soniox_protocol.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implementacja**

`src/wsparcie_rozmowa/stt/base.py`:
```python
from dataclasses import dataclass
from typing import Callable, Literal, Protocol

from ..audio.types import AudioChunk

Channel = Literal["mic", "loopback"]


@dataclass(frozen=True)
class Token:
    """Fragment tekstu z czasem na osi sesji (sekundy). Tekst zawiera wiodące spacje."""

    text: str
    t_start: float
    t_end: float
    speaker: str | None = None


@dataclass(frozen=True)
class SttUpdate:
    """Jedna odpowiedź dostawcy.

    final   - nowe tokeny ostateczne (dopisywane; każdy przychodzi tylko raz),
    partial - bieżący ogon wstępny (zastępuje poprzedni),
    endpoint - dostawca wykrył koniec wypowiedzi.
    """

    final: tuple[Token, ...] = ()
    partial: tuple[Token, ...] = ()
    endpoint: bool = False


@dataclass(frozen=True)
class SttStatus:
    state: Literal["connecting", "connected", "reconnecting", "stopped", "error"]
    message: str = ""


@dataclass(frozen=True)
class SttGap:
    """Audio z tego przedziału zostało utracone (nie zostanie przetranskrybowane)."""

    t_start: float
    t_end: float


SttEvent = SttUpdate | SttStatus | SttGap
OnSttEvent = Callable[[SttEvent], None]


class Transcriber(Protocol):
    async def start(self) -> None: ...

    def send_audio(self, chunk: AudioChunk) -> None: ...

    async def stop(self, timeout: float = 10.0) -> None: ...


# (kanał, język, diaryzacja, on_event) -> Transcriber
TranscriberFactory = Callable[[Channel, str, bool, OnSttEvent], Transcriber]
```

`src/wsparcie_rozmowa/stt/soniox_protocol.py`:
```python
import json
from dataclasses import dataclass

from .base import SttUpdate, Token

EU_URL = "wss://stt-rt.eu.soniox.com/transcribe-websocket"
MODEL = "stt-rt-v6"
FATAL_ERROR_CODES = frozenset({400, 401, 402, 403})
END_TOKEN = "<end>"
FIN_TOKEN = "<fin>"


def build_config(language: str, diarization: bool) -> str:
    return json.dumps({
        "model": MODEL,
        "audio_format": "pcm_s16le",
        "sample_rate": 16000,
        "num_channels": 1,
        "language_hints": [language],
        "language_hints_strict": True,
        "enable_speaker_diarization": diarization,
        "enable_endpoint_detection": True,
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
```

- [ ] **Step 4: Uruchom — ma przejść**

Run: `uv run pytest tests/test_soniox_protocol.py -v`
Expected: `5 passed`

- [ ] **Step 5: Commit**

```bash
git add src/wsparcie_rozmowa/stt tests/test_soniox_protocol.py
git commit -m "feat(stt): interfejs transkrypcji i protokół Soniox"
```

---

### Task 5: SonioxTranscriber — połączenie, bufor, ponowne łączenie

> **Uwaga:** uwzględnij poprawki B (pkt 2) i D z sekcji „Poprawki po przeglądzie zadań 1–4” na końcu planu.

**Files:**
- Create: `src/wsparcie_rozmowa/stt/soniox.py`
- Test: `tests/test_soniox.py`

- [ ] **Step 1: Napisz testy z lokalnym serwerem udającym Soniox**

`tests/test_soniox.py`:
```python
import asyncio
import json
from contextlib import asynccontextmanager

from websockets.asyncio.server import serve

from wsparcie_rozmowa.audio.types import AudioChunk
from wsparcie_rozmowa.stt.base import SttGap, SttStatus, SttUpdate
from wsparcie_rozmowa.stt.soniox import SonioxTranscriber

CHUNK = bytes(3200)  # 100 ms


def chunk(i):
    return AudioChunk(i * 0.1, CHUNK)


class FakeSoniox:
    """Serwer udający Soniox. behaviours[i] obsługuje i-te połączenie."""

    def __init__(self, behaviours):
        self.behaviours = behaviours
        self.configs, self.auth, self.audio_bytes = [], [], []

    async def handler(self, ws):
        idx = len(self.configs)
        self.configs.append(json.loads(await ws.recv()))
        self.auth.append(ws.request.headers.get("Authorization"))
        self.audio_bytes.append(0)
        await self.behaviours[idx](self, idx, ws)


async def echo_words(server, idx, ws):
    """Na każdy fragment audio odpowiada jednym słowem ostatecznym."""
    async for msg in ws:
        ms = server.audio_bytes[idx] // 32
        if isinstance(msg, bytes):
            server.audio_bytes[idx] += len(msg)
            ms = server.audio_bytes[idx] // 32
            await ws.send(json.dumps({
                "tokens": [{"text": " słowo", "start_ms": ms - 100, "end_ms": ms, "is_final": True, "speaker": "1"}],
                "final_audio_proc_ms": ms,
                "total_audio_proc_ms": ms,
            }))
        elif msg == "":
            await ws.send(json.dumps({"tokens": [], "final_audio_proc_ms": ms, "total_audio_proc_ms": ms, "finished": True}))
            return


async def reject_key(server, idx, ws):
    await ws.send(json.dumps({"tokens": [], "error_code": 401, "error_type": "unauthenticated", "error_message": "Invalid API key"}))
    await ws.close()


async def swallow_then_drop(server, idx, ws):
    """Przyjmuje 2 fragmenty bez odpowiedzi i zrywa połączenie."""
    count = 0
    async for msg in ws:
        if isinstance(msg, bytes):
            server.audio_bytes[idx] += len(msg)
            count += 1
            if count == 2:
                await ws.close(code=1011)
                return


@asynccontextmanager
async def running(server):
    async with serve(server.handler, "127.0.0.1", 0) as srv:
        port = list(srv.sockets)[0].getsockname()[1]
        yield f"ws://127.0.0.1:{port}"


async def wait_for(pred, timeout=3.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not pred():
        if loop.time() > deadline:
            raise AssertionError("timeout")
        await asyncio.sleep(0.01)


def finals(events):
    return [tok for e in events if isinstance(e, SttUpdate) for tok in e.final]


async def test_streams_audio_and_emits_final_tokens():
    server = FakeSoniox([echo_words])
    events = []
    async with running(server) as url:
        t = SonioxTranscriber("test-key", "pl", True, events.append, url=url)
        await t.start()
        for i in range(3):
            t.send_audio(chunk(i))
        await wait_for(lambda: len(finals(events)) == 3)
        await t.stop(timeout=2)
    assert server.auth == ["Bearer test-key"]
    cfg = server.configs[0]
    assert cfg["language_hints"] == ["pl"]
    assert cfg["enable_speaker_diarization"] is True
    assert cfg["audio_format"] == "pcm_s16le" and cfg["sample_rate"] == 16000
    assert [round(tok.t_end, 2) for tok in finals(events)] == [0.1, 0.2, 0.3]
    assert SttStatus("connected") in events
    assert events[-1] == SttStatus("stopped")


async def test_invalid_key_is_fatal_and_not_retried():
    server = FakeSoniox([reject_key, echo_words])
    events = []
    async with running(server) as url:
        t = SonioxTranscriber("bad", "pl", False, events.append, url=url, backoff=(0.01,))
        await t.start()
        await wait_for(lambda: any(isinstance(e, SttStatus) and e.state == "error" for e in events))
        await t.stop(timeout=1)
    assert len(server.configs) == 1
    err = next(e for e in events if isinstance(e, SttStatus) and e.state == "error")
    assert "401" in err.message


async def test_reconnect_resends_unfinalized_audio_with_correct_offset():
    server = FakeSoniox([swallow_then_drop, echo_words])
    events = []
    async with running(server) as url:
        t = SonioxTranscriber("k", "pl", False, events.append, url=url, backoff=(0.01,))
        await t.start()
        t.send_audio(chunk(0))
        t.send_audio(chunk(1))
        await wait_for(lambda: len(server.configs) == 2)
        t.send_audio(chunk(2))
        await wait_for(lambda: len(server.audio_bytes) == 2 and server.audio_bytes[1] == 3 * len(CHUNK))
        await wait_for(lambda: len(finals(events)) == 3)
        await t.stop(timeout=2)
    assert [round(tok.t_end, 2) for tok in finals(events)] == [0.1, 0.2, 0.3]
    assert any(isinstance(e, SttStatus) and e.state == "reconnecting" for e in events)


def test_buffer_overflow_reports_single_gap():
    events = []
    t = SonioxTranscriber("k", "pl", False, events.append, url="ws://127.0.0.1:9")
    t.BUFFER_SECONDS = 0.5
    for i in range(10):
        t.send_audio(chunk(i))
    assert sum(c.duration for c in t._pending) <= 0.5 + 1e-9
    t._flush_dropped()
    gaps = [e for e in events if isinstance(e, SttGap)]
    assert len(gaps) == 1
    assert gaps[0].t_start == 0.0 and abs(gaps[0].t_end - 0.5) < 1e-9
```

- [ ] **Step 2: Uruchom — ma się nie udać**

Run: `uv run pytest tests/test_soniox.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wsparcie_rozmowa.stt.soniox'`

- [ ] **Step 3: Implementacja**

`src/wsparcie_rozmowa/stt/soniox.py`:
```python
import asyncio
import logging
from collections import deque
from contextlib import suppress

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from ..audio.types import AudioChunk
from .base import OnSttEvent, SttGap, SttStatus, SttUpdate
from .soniox_protocol import EU_URL, FATAL_ERROR_CODES, build_config, parse_response

log = logging.getLogger(__name__)


class FatalSttError(Exception):
    """Błąd, którego ponawianie nie naprawi (zły klucz, brak środków, brak dostępu)."""


class RetryableSttError(Exception):
    """Przejściowy błąd usługi lub zerwane połączenie."""


class SonioxTranscriber:
    """Transkrypcja strumieniowa jednego kanału przez Soniox (WebSocket).

    Bufor (wysłane-niesfinalizowane + niewysłane) obejmuje do BUFFER_SECONDS audio.
    Po zerwaniu połączenia niesfinalizowane audio jest wysyłane ponownie.
    """

    BUFFER_SECONDS = 30.0

    def __init__(
        self,
        api_key: str,
        language: str,
        diarization: bool,
        on_event: OnSttEvent,
        url: str = EU_URL,
        backoff: tuple[float, ...] = (1, 2, 4, 8, 10),
    ) -> None:
        self._api_key = api_key
        self._language = language
        self._diarization = diarization
        self._on_event = on_event
        self._url = url
        self._backoff = backoff
        self._pending: deque[AudioChunk] = deque()
        self._inflight: deque[AudioChunk] = deque()
        self._dropped: tuple[float, float] | None = None
        self._offset: float | None = None
        self._attempt = 0
        self._closing = False
        self._wakeup = asyncio.Event()
        self._finished = asyncio.Event()
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="soniox")

    def send_audio(self, chunk: AudioChunk) -> None:
        if self._closing:
            return
        self._pending.append(chunk)
        self._trim_buffer()
        self._wakeup.set()

    async def stop(self, timeout: float = 10.0) -> None:
        self._closing = True
        self._wakeup.set()
        if self._task is None:
            return
        try:
            await asyncio.wait_for(self._finished.wait(), timeout)
        except asyncio.TimeoutError:
            log.warning("Soniox nie zakończył strumienia w %.0f s", timeout)
            lost = list(self._inflight) + list(self._pending)
            if lost:
                self._note_dropped(lost[0].t_start, lost[-1].t_end)
            self._flush_dropped()
        finally:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
            self._on_event(SttStatus("stopped"))

    # --- bufor ---------------------------------------------------------

    def _trim_buffer(self) -> None:
        total = sum(c.duration for c in self._inflight) + sum(c.duration for c in self._pending)
        while total > self.BUFFER_SECONDS + 1e-9:
            queue = self._inflight if self._inflight else self._pending
            c = queue.popleft()
            total -= c.duration
            self._note_dropped(c.t_start, c.t_end)

    def _note_dropped(self, t_start: float, t_end: float) -> None:
        if self._dropped is None:
            self._dropped = (t_start, t_end)
        else:
            self._dropped = (min(self._dropped[0], t_start), max(self._dropped[1], t_end))

    def _flush_dropped(self) -> None:
        if self._dropped is not None:
            self._on_event(SttGap(*self._dropped))
            self._dropped = None

    # --- połączenie ------------------------------------------------------

    async def _run(self) -> None:
        while True:
            self._on_event(SttStatus("connecting" if self._attempt == 0 else "reconnecting"))
            try:
                await self._session()
                return
            except FatalSttError as e:
                log.error("Soniox: błąd krytyczny: %s", e)
                self._on_event(SttStatus("error", str(e)))
                self._finished.set()
                return
            except InvalidStatus as e:
                code = e.response.status_code
                if code in FATAL_ERROR_CODES:
                    self._on_event(SttStatus("error", f"Soniox {code}: odmowa połączenia"))
                    self._finished.set()
                    return
                log.warning("Soniox: odrzucone połączenie (%s)", code)
            except (OSError, ConnectionClosed, RetryableSttError, asyncio.TimeoutError) as e:
                log.warning("Soniox: połączenie przerwane: %s", e)
            if self._closing and not self._pending and not self._inflight:
                self._finished.set()
                return
            delay = self._backoff[min(self._attempt, len(self._backoff) - 1)]
            self._attempt += 1
            self._on_event(SttUpdate())  # czyści tekst wstępny w UI
            await asyncio.sleep(delay)

    async def _session(self) -> None:
        headers = {"Authorization": f"Bearer {self._api_key}"}
        async with connect(self._url, additional_headers=headers, open_timeout=10) as ws:
            await ws.send(build_config(self._language, self._diarization))
            self._pending.extendleft(reversed(self._inflight))
            self._inflight.clear()
            self._offset = None
            self._attempt = 0
            self._on_event(SttStatus("connected"))
            self._flush_dropped()
            sender = asyncio.create_task(self._sender(ws))
            try:
                await self._receiver(ws)
            finally:
                sender.cancel()
                with suppress(asyncio.CancelledError, ConnectionClosed):
                    await sender

    async def _sender(self, ws: ClientConnection) -> None:
        while True:
            while self._pending:
                chunk = self._pending[0]
                if self._offset is None:
                    self._offset = chunk.t_start
                await ws.send(chunk.pcm)
                self._pending.popleft()
                self._inflight.append(chunk)
            if self._closing:
                await ws.send("")  # koniec strumienia
                return
            self._wakeup.clear()
            await self._wakeup.wait()

    async def _receiver(self, ws: ClientConnection) -> None:
        async for raw in ws:
            if isinstance(raw, bytes):
                continue
            resp = parse_response(raw, self._offset or 0.0)
            if resp.error_code is not None:
                message = f"Soniox {resp.error_code}: {resp.error_message}"
                if resp.error_code in FATAL_ERROR_CODES:
                    raise FatalSttError(message)
                raise RetryableSttError(message)
            if resp.final_audio_s is not None and self._offset is not None:
                done = self._offset + resp.final_audio_s
                while self._inflight and self._inflight[0].t_end <= done + 1e-6:
                    self._inflight.popleft()
            self._on_event(resp.update)
            if resp.finished:
                self._inflight.clear()
                self._finished.set()
                return
        raise RetryableSttError("Połączenie zamknięte przez serwer")
```

- [ ] **Step 4: Uruchom — ma przejść**

Run: `uv run pytest tests/test_soniox.py -v`
Expected: `4 passed`

- [ ] **Step 5: Uruchom wszystkie testy**

Run: `uv run pytest -q`
Expected: wszystkie przechodzą

- [ ] **Step 6: Commit**

```bash
git add src/wsparcie_rozmowa/stt/soniox.py tests/test_soniox.py
git commit -m "feat(stt): SonioxTranscriber z buforem i ponownym łączeniem"
```

---

### Task 6: Atrapy do trybu demo (transkrypcja i przechwyt)

**Files:**
- Create: `src/wsparcie_rozmowa/stt/fake.py`, `src/wsparcie_rozmowa/audio/null.py`
- Test: `tests/test_fake_stt.py`

- [ ] **Step 1: Napisz test**

`tests/test_fake_stt.py`:
```python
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
```

- [ ] **Step 2: Uruchom — ma się nie udać**

Run: `uv run pytest tests/test_fake_stt.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implementacja**

`src/wsparcie_rozmowa/stt/fake.py`:
```python
import asyncio
from contextlib import suppress

from ..audio.types import AudioChunk
from .base import Channel, OnSttEvent, SttStatus, SttUpdate, Token

Line = tuple[float, str | None, str]  # (czas startu [s], id mówcy, zdanie)

DEMO_SCRIPT: dict[str, list[Line]] = {
    "loopback": [
        (1.0, "1", "Dzień dobry, jak wygląda u państwa proces wdrożenia i ile on trwa?"),
        (12.0, "2", "A czy w tym czasie są przewidziane szkolenia dla naszego zespołu bezpieczeństwa?"),
    ],
    "mic": [
        (6.0, None, "Standardowo zajmuje to od czterech do sześciu tygodni, zależnie od zakresu."),
        (18.0, None, "Tak, szkolenia są częścią każdego wdrożenia."),
    ],
}
WORD_SECONDS = 0.3


class FakeTranscriber:
    """Odtwarza scenariusz rozmowy słowo po słowie - bez sieci i bez audio."""

    def __init__(
        self,
        channel: Channel,
        language: str,
        diarization: bool,
        on_event: OnSttEvent,
        script: list[Line] | None = None,
        speed: float = 1.0,
    ) -> None:
        self._on_event = on_event
        self._script = script if script is not None else DEMO_SCRIPT[channel]
        self._speed = speed
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        self._on_event(SttStatus("connected"))
        self._task = asyncio.create_task(self._play())

    def send_audio(self, chunk: AudioChunk) -> None:
        pass

    async def stop(self, timeout: float = 10.0) -> None:
        if self._task is not None:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        self._on_event(SttStatus("stopped"))

    async def _play(self) -> None:
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        for at, speaker, sentence in self._script:
            delay = at / self._speed - (loop.time() - t0)
            if delay > 0:
                await asyncio.sleep(delay)
            tokens: list[Token] = []
            for i, word in enumerate(sentence.split(" ")):
                start = at + i * WORD_SECONDS
                text = word if i == 0 else " " + word
                tokens.append(Token(text, start, start + WORD_SECONDS * 0.8, speaker))
                self._on_event(SttUpdate(partial=tuple(tokens)))
                await asyncio.sleep(WORD_SECONDS / self._speed)
            self._on_event(SttUpdate(final=tuple(tokens), endpoint=True))
```

`src/wsparcie_rozmowa/audio/null.py`:
```python
from typing import Callable


class NullCapture:
    """Przechwyt, który nic nie nagrywa (tryb demo)."""

    def __init__(self, on_mic: Callable[[bytes], None], on_loopback: Callable[[bytes], None]) -> None:
        pass

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def restart(self) -> None:
        pass

    def healthy(self) -> bool:
        return True
```

- [ ] **Step 4: Uruchom — ma przejść**

Run: `uv run pytest tests/test_fake_stt.py -v`
Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add src/wsparcie_rozmowa/stt/fake.py src/wsparcie_rozmowa/audio/null.py tests/test_fake_stt.py
git commit -m "feat: atrapy transkrypcji i przechwytu do trybu demo"
```

---

### Task 7: Transkrypt — składanie wypowiedzi

> **Uwaga:** uwzględnij poprawki C (pkt 1) z sekcji „Poprawki po przeglądzie zadań 1–4” na końcu planu.

**Files:**
- Create: `src/wsparcie_rozmowa/transcript/model.py`
- Test: `tests/test_transcript.py`

- [ ] **Step 1: Napisz testy**

`tests/test_transcript.py`:
```python
from wsparcie_rozmowa.stt.base import SttGap, SttUpdate, Token
from wsparcie_rozmowa.transcript.model import Gap, Transcript, Utterance


def tok(text, t, speaker=None, dur=0.3):
    return Token(text, t, t + dur, speaker)


def test_endpoint_finalizes_mic_utterance():
    tr = Transcript()
    done = []
    tr.subscribe(on_finalized=done.append)
    tr.apply("mic", SttUpdate(final=(tok("Dzień", 0.0), tok(" dobry", 0.3))))
    assert done == []
    tr.apply("mic", SttUpdate(endpoint=True))
    assert done == [Utterance("mic", "Ja", "Dzień dobry", "", 0.0, 0.6, True)]
    assert tr.entries() == done


def test_speaker_change_splits_loopback_utterances():
    tr = Transcript()
    tr.apply("loopback", SttUpdate(
        final=(tok("Tak", 0.0, "1"), tok(" jasne", 0.3, "1"), tok("A", 0.7, "2")), endpoint=True))
    assert [(u.speaker, u.text) for u in tr.entries()] == [("Rozmówca 1", "Tak jasne"), ("Rozmówca 2", "A")]


def test_pause_splits_utterance():
    tr = Transcript()
    tr.apply("mic", SttUpdate(final=(tok("Raz", 0.0), tok(" dwa", 2.0)), endpoint=True))
    assert [u.text for u in tr.entries()] == ["Raz", "dwa"]


def test_partial_is_replaced_not_appended():
    tr = Transcript()
    tr.apply("mic", SttUpdate(partial=(tok("Dzi", 0.0),)))
    tr.apply("mic", SttUpdate(partial=(tok("Dzień", 0.0), tok(" do", 0.3))))
    [u] = tr.open_utterances()
    assert (u.text, u.partial_text, u.is_final) == ("", "Dzień do", False)


def test_open_utterance_combines_final_and_partial():
    tr = Transcript()
    tr.apply("mic", SttUpdate(final=(tok("Dzień", 0.0),), partial=(tok(" dobry", 0.3),)))
    [u] = tr.open_utterances()
    assert (u.text, u.partial_text) == ("Dzień", " dobry")


def test_entries_are_ordered_by_start_time_across_channels():
    tr = Transcript()
    tr.apply("loopback", SttUpdate(final=(tok("Później", 1.0, "1"),), endpoint=True))
    tr.apply("mic", SttUpdate(final=(tok("Wcześniej", 0.0),), endpoint=True))
    assert [u.text for u in tr.entries()] == ["Wcześniej", "Później"]


def test_gap_is_added_and_announced():
    tr = Transcript()
    done = []
    tr.subscribe(on_finalized=done.append)
    tr.apply("loopback", SttGap(10.0, 42.0))
    assert done == [Gap("loopback", 10.0, 42.0)]
    assert tr.entries() == done


def test_finalize_all_flushes_current_and_drops_partial():
    tr = Transcript()
    tr.apply("mic", SttUpdate(final=(tok("Koniec", 0.0),), partial=(tok(" rozm", 0.3),)))
    tr.finalize_all()
    assert [u.text for u in tr.entries()] == ["Koniec"]
    assert tr.open_utterances() == []


def test_speakers_numbered_by_first_appearance():
    tr = Transcript()
    tr.apply("loopback", SttUpdate(
        final=(tok("A", 0.0, "7"), tok("B", 1.0, "3"), tok("C", 2.0, "7")), endpoint=True))
    assert [u.speaker for u in tr.entries()] == ["Rozmówca 1", "Rozmówca 2", "Rozmówca 1"]


def test_changed_callback_fires_on_every_update():
    tr = Transcript()
    calls = []
    tr.subscribe(on_changed=lambda: calls.append(1))
    tr.apply("mic", SttUpdate(partial=(tok("x", 0.0),)))
    tr.apply("mic", SttGap(1.0, 2.0))
    assert len(calls) == 2
```

- [ ] **Step 2: Uruchom — ma się nie udać**

Run: `uv run pytest tests/test_transcript.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implementacja**

`src/wsparcie_rozmowa/transcript/model.py`:
```python
from bisect import insort
from dataclasses import dataclass, field
from typing import Callable

from ..stt.base import Channel, SttEvent, SttGap, SttUpdate, Token

ME = "Ja"
PAUSE_SPLIT = 1.5  # s - dłuższa przerwa zaczyna nową wypowiedź


@dataclass(frozen=True)
class Utterance:
    channel: Channel
    speaker: str
    text: str          # tekst ostateczny
    partial_text: str  # tekst wstępny (tylko wypowiedzi otwarte)
    t_start: float
    t_end: float
    is_final: bool


@dataclass(frozen=True)
class Gap:
    channel: Channel
    t_start: float
    t_end: float


Entry = Utterance | Gap


@dataclass
class _ChannelState:
    current: list[Token] = field(default_factory=list)
    partial: list[Token] = field(default_factory=list)
    speakers: dict[str, str] = field(default_factory=dict)


class Transcript:
    """Łączy zdarzenia transkrypcji obu kanałów w uporządkowaną listę wpisów."""

    def __init__(self) -> None:
        self._entries: list[Entry] = []
        self._channels: dict[Channel, _ChannelState] = {"mic": _ChannelState(), "loopback": _ChannelState()}
        self._finalized_cbs: list[Callable[[Entry], None]] = []
        self._changed_cbs: list[Callable[[], None]] = []

    def subscribe(
        self,
        on_finalized: Callable[[Entry], None] | None = None,
        on_changed: Callable[[], None] | None = None,
    ) -> None:
        if on_finalized is not None:
            self._finalized_cbs.append(on_finalized)
        if on_changed is not None:
            self._changed_cbs.append(on_changed)

    def entries(self) -> list[Entry]:
        return list(self._entries)

    def apply(self, channel: Channel, event: SttEvent) -> None:
        if isinstance(event, SttGap):
            self._add(Gap(channel, event.t_start, event.t_end))
        elif isinstance(event, SttUpdate):
            self._apply_update(channel, event)
        else:
            return
        self._notify_changed()

    def finalize_all(self) -> None:
        for channel, state in self._channels.items():
            self._finalize_current(channel)
            state.partial = []
        self._notify_changed()

    def label(self, channel: Channel, speaker_id: str | None) -> str:
        if channel == "mic":
            return ME
        if speaker_id is None:
            return "Rozmówca"
        speakers = self._channels[channel].speakers
        if speaker_id not in speakers:
            speakers[speaker_id] = f"Rozmówca {len(speakers) + 1}"
        return speakers[speaker_id]

    def open_utterances(self) -> list[Utterance]:
        result: list[Utterance] = []
        for channel, state in self._channels.items():
            groups: list[tuple[str, list[tuple[Token, bool]]]] = []
            tagged = [(t, True) for t in state.current] + [(t, False) for t in state.partial]
            for token, is_final in tagged:
                label = self.label(channel, token.speaker)
                if groups and groups[-1][0] == label:
                    groups[-1][1].append((token, is_final))
                else:
                    groups.append((label, [(token, is_final)]))
            for label, items in groups:
                text = "".join(t.text for t, f in items if f)
                partial = "".join(t.text for t, f in items if not f)
                if text:
                    text = text.lstrip()
                else:
                    partial = partial.lstrip()
                result.append(Utterance(channel, label, text, partial, items[0][0].t_start, items[-1][0].t_end, False))
        return sorted(result, key=lambda u: u.t_start)

    def _apply_update(self, channel: Channel, update: SttUpdate) -> None:
        state = self._channels[channel]
        for token in update.final:
            if state.current and self._splits(channel, state.current[-1], token):
                self._finalize_current(channel)
            state.current.append(token)
        if update.endpoint:
            self._finalize_current(channel)
        state.partial = list(update.partial)

    def _splits(self, channel: Channel, prev: Token, token: Token) -> bool:
        return (
            self.label(channel, prev.speaker) != self.label(channel, token.speaker)
            or token.t_start - prev.t_end >= PAUSE_SPLIT
        )

    def _finalize_current(self, channel: Channel) -> None:
        state = self._channels[channel]
        tokens, state.current = state.current, []
        text = "".join(t.text for t in tokens).strip()
        if not text:
            return
        speaker = self.label(channel, tokens[0].speaker)
        self._add(Utterance(channel, speaker, text, "", tokens[0].t_start, tokens[-1].t_end, True))

    def _add(self, entry: Entry) -> None:
        insort(self._entries, entry, key=lambda e: e.t_start)
        for cb in self._finalized_cbs:
            cb(entry)

    def _notify_changed(self) -> None:
        for cb in self._changed_cbs:
            cb()
```

- [ ] **Step 4: Uruchom — ma przejść**

Run: `uv run pytest tests/test_transcript.py -v`
Expected: `10 passed`

- [ ] **Step 5: Commit**

```bash
git add src/wsparcie_rozmowa/transcript tests/test_transcript.py
git commit -m "feat(transcript): składanie wypowiedzi z tokenów obu kanałów"
```

---

### Task 8: Zapis transkryptu na dysk

**Files:**
- Create: `src/wsparcie_rozmowa/storage/writer.py`
- Test: `tests/test_writer.py`

- [ ] **Step 1: Napisz testy**

`tests/test_writer.py`:
```python
import json
from datetime import datetime

from wsparcie_rozmowa.storage.writer import SessionWriter, create_session_dir, fmt_time
from wsparcie_rozmowa.transcript.model import Gap, Utterance

START = datetime(2026, 12, 3, 14, 30, 5)


def test_fmt_time():
    assert fmt_time(0) == "00:00"
    assert fmt_time(65.9) == "01:05"
    assert fmt_time(3725) == "1:02:05"


def test_session_dir_is_unique(tmp_path):
    a = create_session_dir(tmp_path, START)
    b = create_session_dir(tmp_path, START)
    assert a.name == "2026-12-03_1430"
    assert b.name == "2026-12-03_1430_2"
    assert a.is_dir() and b.is_dir()


def test_add_writes_markdown_and_jsonl_immediately(tmp_path):
    w = SessionWriter(tmp_path, START, "pl", "soniox-eu", "0.1.0")
    w.add(Utterance("loopback", "Rozmówca 1", "Dzień dobry", "", 61.0, 62.5, True))
    md = (tmp_path / "transkrypt.md").read_text(encoding="utf-8")
    assert "**[01:01] Rozmówca 1:** Dzień dobry" in md
    rec = json.loads((tmp_path / "transkrypt.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert rec == {
        "type": "utterance", "t_start": 61.0, "t_end": 62.5,
        "channel": "loopback", "speaker": "Rozmówca 1", "text": "Dzień dobry",
    }
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    assert meta["language"] == "pl"
    assert meta["duration_s"] is None
    assert meta["started"] == "2026-12-03T14:30:05"
    w.close(70.0)


def test_close_rewrites_markdown_in_time_order_with_duration(tmp_path):
    w = SessionWriter(tmp_path, START, "en", "soniox-eu", "0.1.0")
    w.add(Utterance("loopback", "Rozmówca 1", "Druga", "", 5.0, 6.0, True))
    w.add(Utterance("mic", "Ja", "Pierwsza", "", 1.0, 2.0, True))
    w.add(Gap("loopback", 10.0, 40.0))
    w.close(125.0)
    md = (tmp_path / "transkrypt.md").read_text(encoding="utf-8")
    assert md.index("Pierwsza") < md.index("Druga")
    assert "- Czas trwania: 02:05" in md
    assert "- Język: EN" in md
    assert "*[przerwa w transkrypcji (Rozmówcy) 00:10–00:40]*" in md
    assert json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))["duration_s"] == 125.0
    assert not (tmp_path / "transkrypt.md.tmp").exists()
```

- [ ] **Step 2: Uruchom — ma się nie udać**

Run: `uv run pytest tests/test_writer.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implementacja**

`src/wsparcie_rozmowa/storage/writer.py`:
```python
import json
from datetime import datetime
from pathlib import Path

from ..transcript.model import Entry, Gap

CHANNEL_NAMES = {"mic": "Ja", "loopback": "Rozmówcy"}


def fmt_time(seconds: float) -> str:
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def create_session_dir(root: Path, started: datetime) -> Path:
    base = started.strftime("%Y-%m-%d_%H%M")
    path = root / base
    n = 2
    while path.exists():
        path = root / f"{base}_{n}"
        n += 1
    path.mkdir(parents=True)
    return path


def md_line(entry: Entry) -> str:
    if isinstance(entry, Gap):
        return (f"*[przerwa w transkrypcji ({CHANNEL_NAMES[entry.channel]}) "
                f"{fmt_time(entry.t_start)}–{fmt_time(entry.t_end)}]*")
    return f"**[{fmt_time(entry.t_start)}] {entry.speaker}:** {entry.text}"


def json_record(entry: Entry) -> dict:
    record = {
        "type": "gap" if isinstance(entry, Gap) else "utterance",
        "t_start": round(entry.t_start, 3),
        "t_end": round(entry.t_end, 3),
        "channel": entry.channel,
    }
    if not isinstance(entry, Gap):
        record["speaker"] = entry.speaker
        record["text"] = entry.text
    return record


class SessionWriter:
    """Zapisuje transkrypt przyrostowo: każdy wpis od razu trafia na dysk."""

    def __init__(self, folder: Path, started: datetime, language: str, provider: str, app_version: str) -> None:
        self.folder = folder
        self._started = started
        self._language = language
        self._entries: list[Entry] = []
        self._meta = {
            "started": started.isoformat(timespec="seconds"),
            "language": language,
            "stt_provider": provider,
            "app_version": app_version,
            "duration_s": None,
        }
        self._write_meta()
        self._md = open(folder / "transkrypt.md", "a", encoding="utf-8")
        self._jsonl = open(folder / "transkrypt.jsonl", "a", encoding="utf-8")
        self._md.write(self._header(None))
        self._md.flush()

    def add(self, entry: Entry) -> None:
        self._entries.append(entry)
        self._md.write(md_line(entry) + "\n\n")
        self._md.flush()
        self._jsonl.write(json.dumps(json_record(entry), ensure_ascii=False) + "\n")
        self._jsonl.flush()

    def close(self, duration: float) -> None:
        self._md.close()
        self._jsonl.close()
        ordered = sorted(self._entries, key=lambda e: e.t_start)
        body = "".join(md_line(e) + "\n\n" for e in ordered)
        tmp = self.folder / "transkrypt.md.tmp"
        tmp.write_text(self._header(duration) + body, encoding="utf-8")
        tmp.replace(self.folder / "transkrypt.md")
        self._meta["duration_s"] = round(duration, 1)
        self._write_meta()

    def _header(self, duration: float | None) -> str:
        lines = [f"# Transkrypt rozmowy {self._started:%Y-%m-%d %H:%M}", "", f"- Język: {self._language.upper()}"]
        if duration is not None:
            lines.append(f"- Czas trwania: {fmt_time(duration)}")
        return "\n".join(lines) + "\n\n"

    def _write_meta(self) -> None:
        (self.folder / "meta.json").write_text(json.dumps(self._meta, ensure_ascii=False, indent=2), encoding="utf-8")
```

- [ ] **Step 4: Uruchom — ma przejść**

Run: `uv run pytest tests/test_writer.py -v`
Expected: `4 passed`

- [ ] **Step 5: Commit**

```bash
git add src/wsparcie_rozmowa/storage tests/test_writer.py
git commit -m "feat(storage): przyrostowy zapis transkryptu (md, jsonl, meta)"
```

---

### Task 9: Ustawienia i klucz API

**Files:**
- Create: `src/wsparcie_rozmowa/config.py`
- Test: `tests/test_config.py`

- [ ] **Step 1: Napisz testy**

`tests/test_config.py`:
```python
import keyring
import pytest
from keyring.backend import KeyringBackend

from wsparcie_rozmowa.config import (
    Settings, default_output_dir, get_soniox_key, load_settings, save_settings, set_soniox_key,
)


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.store = {}

    def get_password(self, service, username):
        return self.store.get((service, username))

    def set_password(self, service, username, password):
        self.store[(service, username)] = password

    def delete_password(self, service, username):
        self.store.pop((service, username), None)


@pytest.fixture
def memory_keyring():
    previous = keyring.get_keyring()
    keyring.set_keyring(MemoryKeyring())
    yield
    keyring.set_keyring(previous)


def test_missing_file_gives_defaults(tmp_path):
    s = load_settings(tmp_path / "brak.json")
    assert s == Settings()
    assert s.output_path == default_output_dir()


def test_roundtrip(tmp_path):
    path = tmp_path / "cfg" / "config.json"
    s = Settings(language="en", output_dir=str(tmp_path), window_geometry="abc", headphones_reminder=False)
    save_settings(s, path)
    assert load_settings(path) == s


def test_unknown_keys_ignored_and_corrupted_file_gives_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"language": "en", "obcy": 1}', encoding="utf-8")
    assert load_settings(path).language == "en"
    path.write_text("{to nie json", encoding="utf-8")
    assert load_settings(path) == Settings()


def test_soniox_key_roundtrip(memory_keyring):
    assert get_soniox_key() is None
    set_soniox_key("  abc  ")
    assert get_soniox_key() == "abc"
```

- [ ] **Step 2: Uruchom — ma się nie udać**

Run: `uv run pytest tests/test_config.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implementacja**

`src/wsparcie_rozmowa/config.py`:
```python
import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

import keyring
from keyring.errors import KeyringError
from platformdirs import user_config_dir, user_documents_dir, user_log_dir

log = logging.getLogger(__name__)

APP_NAME = "Wsparcie_rozmowa"
KEYRING_SERVICE = "wsparcie_rozmowa"
SONIOX_KEY_NAME = "soniox_api_key"


def config_path() -> Path:
    return Path(user_config_dir(APP_NAME, appauthor=False, roaming=True)) / "config.json"


def log_dir() -> Path:
    return Path(user_log_dir(APP_NAME, appauthor=False))


def default_output_dir() -> Path:
    return Path(user_documents_dir()) / APP_NAME


@dataclass
class Settings:
    language: str = "pl"
    output_dir: str = ""          # pusty = domyślny folder w Dokumentach
    window_geometry: str = ""     # base64 z QWidget.saveGeometry()
    headphones_reminder: bool = True

    @property
    def output_path(self) -> Path:
        return Path(self.output_dir) if self.output_dir else default_output_dir()


def load_settings(path: Path | None = None) -> Settings:
    path = path or config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return Settings()
    known = {k: v for k, v in data.items() if k in Settings.__dataclass_fields__}
    return Settings(**known)


def save_settings(settings: Settings, path: Path | None = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8")


def get_soniox_key() -> str | None:
    try:
        return keyring.get_password(KEYRING_SERVICE, SONIOX_KEY_NAME)
    except KeyringError:
        log.exception("Nie udało się odczytać klucza z Menedżera poświadczeń")
        return None


def set_soniox_key(key: str) -> None:
    keyring.set_password(KEYRING_SERVICE, SONIOX_KEY_NAME, key.strip())
```

- [ ] **Step 4: Uruchom — ma przejść**

Run: `uv run pytest tests/test_config.py -v`
Expected: `4 passed`

- [ ] **Step 5: Commit**

```bash
git add src/wsparcie_rozmowa/config.py tests/test_config.py
git commit -m "feat(config): ustawienia w JSON i klucz API w Menedżerze poświadczeń"
```

---

### Task 10: Sesja rozmowy — orkiestracja

> **Uwaga:** uwzględnij poprawki C (pkt 2) z sekcji „Poprawki po przeglądzie zadań 1–4” na końcu planu.
> **Uwaga:** uwzględnij też poprawkę G (pkt 1) na końcu planu.

**Files:**
- Create: `src/wsparcie_rozmowa/session.py`
- Test: `tests/test_session.py`

- [ ] **Step 1: Napisz testy**

`tests/test_session.py`:
```python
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
```

- [ ] **Step 2: Uruchom — ma się nie udać**

Run: `uv run pytest tests/test_session.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wsparcie_rozmowa.session'`

- [ ] **Step 3: Implementacja**

`src/wsparcie_rozmowa/session.py`:
```python
import asyncio
import functools
import logging
import time
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Callable, Protocol

from . import __version__
from .audio.convert import rms_level
from .audio.pacer import Pacer
from .audio.types import CaptureError
from .stt.base import Channel, SttEvent, SttStatus, Transcriber, TranscriberFactory
from .storage.writer import SessionWriter, create_session_dir
from .transcript.model import Transcript

log = logging.getLogger(__name__)

CHANNELS: tuple[Channel, ...] = ("mic", "loopback")


class AudioCapture(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def restart(self) -> None: ...
    def healthy(self) -> bool: ...


# (on_mic, on_loopback) -> AudioCapture; wywołania zwrotne dostają PCM 16 kHz mono
CaptureFactory = Callable[[Callable[[bytes], None], Callable[[bytes], None]], AudioCapture]


class Session:
    """Jedna rozmowa: przechwyt -> Pacer -> Transcriber -> Transcript -> zapis/UI."""

    TICK = 0.1
    HEALTH_EVERY = 10   # co ile ticków sprawdzać przechwyt (~1 s)
    LEVEL_HOLD = 0.3    # s - po tym czasie bez danych poziom spada do zera

    def __init__(
        self,
        *,
        language: str,
        output_root: Path,
        transcriber_factory: TranscriberFactory,
        capture_factory: CaptureFactory,
        provider_name: str,
        on_changed: Callable[[], None],
        on_status: Callable[[], None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._language = language
        self._output_root = Path(output_root)
        self._transcriber_factory = transcriber_factory
        self._capture_factory = capture_factory
        self._provider = provider_name
        self._on_changed = on_changed
        self._on_status = on_status
        self._clock = clock
        self.transcript = Transcript()
        self.levels: dict[Channel, float] = {ch: 0.0 for ch in CHANNELS}
        self.statuses: dict[Channel, SttStatus] = {ch: SttStatus("connecting") for ch in CHANNELS}
        self.capture_message = ""
        self.folder: Path | None = None
        self._transcribers: dict[Channel, Transcriber] = {}
        self._pacers: dict[Channel, Pacer] = {}
        self._last_pcm: dict[Channel, float] = {ch: 0.0 for ch in CHANNELS}
        self._capture: AudioCapture | None = None
        self._writer: SessionWriter | None = None
        self._ticker: asyncio.Task | None = None
        self._t0: float | None = None
        self._stopping = False

    def elapsed(self) -> float:
        return 0.0 if self._t0 is None else self._clock() - self._t0

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        started = datetime.now()
        self.folder = create_session_dir(self._output_root, started)
        self._writer = SessionWriter(self.folder, started, self._language, self._provider, __version__)
        self.transcript.subscribe(on_finalized=self._writer.add, on_changed=self._on_changed)
        try:
            for ch in CHANNELS:
                transcriber = self._transcriber_factory(
                    ch, self._language, ch == "loopback", functools.partial(self._on_stt, ch))
                self._transcribers[ch] = transcriber
                self._pacers[ch] = Pacer(transcriber.send_audio)
            for transcriber in self._transcribers.values():
                await transcriber.start()
            self._t0 = self._clock()
            self._capture = self._capture_factory(
                lambda pcm: loop.call_soon_threadsafe(self._on_pcm, "mic", pcm),
                lambda pcm: loop.call_soon_threadsafe(self._on_pcm, "loopback", pcm),
            )
            self._capture.start()
        except Exception:
            await self._shutdown()
            raise
        self._ticker = asyncio.create_task(self._tick_loop(), name="session-tick")
        log.info("Sesja rozpoczęta: %s", self.folder.name)

    async def stop(self) -> None:
        if self._stopping:
            return
        await self._shutdown()
        log.info("Sesja zakończona po %.0f s", self.elapsed())

    def restart_capture(self) -> None:
        if self._capture is None or self._stopping:
            return
        try:
            self._capture.restart()
            self.capture_message = ""
        except CaptureError as e:
            self.capture_message = str(e)
            log.warning("Restart przechwytu nieudany: %s", e)
        self._on_status()

    async def _shutdown(self) -> None:
        self._stopping = True
        if self._ticker is not None:
            self._ticker.cancel()
            with suppress(asyncio.CancelledError):
                await self._ticker
        if self._capture is not None:
            self._capture.stop()
        duration = self.elapsed()
        await asyncio.gather(*(t.stop() for t in self._transcribers.values()))
        self.transcript.finalize_all()
        if self._writer is not None:
            self._writer.close(duration)

    def _on_pcm(self, channel: Channel, pcm: bytes) -> None:
        if self._stopping:
            return
        self.levels[channel] = rms_level(pcm)
        self._last_pcm[channel] = self.elapsed()
        self._pacers[channel].push(pcm)

    def _on_stt(self, channel: Channel, event: SttEvent) -> None:
        if isinstance(event, SttStatus):
            self.statuses[channel] = event
            self._on_status()
            return
        self.transcript.apply(channel, event)

    async def _tick_loop(self) -> None:
        ticks = 0
        while True:
            await asyncio.sleep(self.TICK)
            now = self.elapsed()
            for ch in CHANNELS:
                self._pacers[ch].tick(now)
                if now - self._last_pcm[ch] > self.LEVEL_HOLD:
                    self.levels[ch] = 0.0
            ticks += 1
            if ticks % self.HEALTH_EVERY == 0 and self._capture is not None and not self._capture.healthy():
                log.warning("Przechwyt audio niesprawny - restart urządzeń")
                self.restart_capture()
```

- [ ] **Step 4: Uruchom — ma przejść**

Run: `uv run pytest tests/test_session.py -v`
Expected: `4 passed`

- [ ] **Step 5: Uruchom wszystkie testy**

Run: `uv run pytest -q`
Expected: wszystkie przechodzą

- [ ] **Step 6: Commit**

```bash
git add src/wsparcie_rozmowa/session.py tests/test_session.py
git commit -m "feat: Session - orkiestracja przechwytu, transkrypcji i zapisu"
```

---

### Task 11: Przechwyt audio (WASAPI) i ręczny test nagrania

**Files:**
- Create: `src/wsparcie_rozmowa/audio/capture.py`, `scripts/sprawdz_audio.py`

Ten moduł wymaga sprzętu — weryfikacja ręczna skryptem.

- [ ] **Step 1: Implementacja**

`src/wsparcie_rozmowa/audio/capture.py`:
```python
import logging
import time
from typing import Callable

import pyaudiowpatch as pyaudio

from .convert import Downmixer
from .types import CaptureError

log = logging.getLogger(__name__)

OnPcm = Callable[[bytes], None]
MIC_SILENCE_LIMIT = 2.0  # s - mikrofon zawsze dostarcza dane; brak = urządzenie padło


class CaptureManager:
    """Przechwytuje mikrofon (Ja) i loopback domyślnego wyjścia (rozmówcy) przez WASAPI.

    Wywołania zwrotne dostają PCM 16 kHz mono i działają w wątkach PortAudio.
    """

    def __init__(self, on_mic: OnPcm, on_loopback: OnPcm) -> None:
        self._on_mic = on_mic
        self._on_loopback = on_loopback
        self._pa: pyaudio.PyAudio | None = None
        self._streams: list = []
        self._last_mic = 0.0
        self.mic_name = ""
        self.loopback_name = ""

    def start(self) -> None:
        self._pa = pyaudio.PyAudio()
        try:
            try:
                wasapi = self._pa.get_host_api_info_by_type(pyaudio.paWASAPI)
            except OSError as e:
                raise CaptureError("Interfejs dźwięku WASAPI jest niedostępny") from e
            if wasapi["defaultInputDevice"] < 0:
                raise CaptureError("Nie znaleziono mikrofonu")
            mic = self._pa.get_device_info_by_index(wasapi["defaultInputDevice"])
            try:
                loopback = self._pa.get_default_wasapi_loopback()
            except (OSError, LookupError) as e:
                raise CaptureError("Nie znaleziono urządzenia wyjściowego (słuchawek)") from e
            if not loopback:
                raise CaptureError("Nie znaleziono urządzenia wyjściowego (słuchawek)")
            self.mic_name = mic["name"]
            self.loopback_name = loopback["name"]
            self._last_mic = time.monotonic()
            self._streams = [
                self._open(mic, self._on_mic, is_mic=True),
                self._open(loopback, self._on_loopback, is_mic=False),
            ]
        except CaptureError:
            self.stop()
            raise
        except OSError as e:
            self.stop()
            raise CaptureError(f"Nie udało się otworzyć urządzenia audio: {e}") from e
        log.info("Przechwyt: mikrofon=%s, wyjście=%s", self.mic_name, self.loopback_name)

    def stop(self) -> None:
        for stream in self._streams:
            try:
                stream.stop_stream()
                stream.close()
            except OSError:
                log.warning("Błąd zamykania strumienia audio", exc_info=True)
        self._streams = []
        if self._pa is not None:
            self._pa.terminate()
            self._pa = None

    def restart(self) -> None:
        """Ponowna inicjalizacja PortAudio - odświeża listę urządzeń i domyślne urządzenia."""
        self.stop()
        self.start()

    def healthy(self) -> bool:
        if not self._streams:
            return False
        try:
            if not all(s.is_active() for s in self._streams):
                return False
        except OSError:
            return False
        return time.monotonic() - self._last_mic < MIC_SILENCE_LIMIT

    def _open(self, info: dict, on_pcm: OnPcm, is_mic: bool):
        channels = int(info["maxInputChannels"]) or 1
        rate = int(info["defaultSampleRate"])
        mixer = Downmixer(rate, channels)

        def callback(in_data, frame_count, time_info, status):
            if is_mic:
                self._last_mic = time.monotonic()
            try:
                on_pcm(mixer.process(in_data))
            except Exception:
                log.exception("Błąd przetwarzania audio")
            return (None, pyaudio.paContinue)

        return self._pa.open(
            format=pyaudio.paInt16,
            channels=channels,
            rate=rate,
            input=True,
            input_device_index=int(info["index"]),
            frames_per_buffer=rate // 10,
            stream_callback=callback,
        )
```

- [ ] **Step 2: Skrypt ręcznego testu**

`scripts/sprawdz_audio.py`:
```python
"""Nagrywa mikrofon i dźwięk systemu do mic.wav i loopback.wav (16 kHz mono, 16 bit).

Użycie: uv run python scripts/sprawdz_audio.py [--sekundy 5] [--folder .]
"""
import argparse
import time
import wave
from pathlib import Path

from wsparcie_rozmowa.audio.capture import CaptureManager


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sekundy", type=float, default=5.0)
    parser.add_argument("--folder", type=Path, default=Path("."))
    args = parser.parse_args()

    buffers = {"mic": bytearray(), "loopback": bytearray()}
    capture = CaptureManager(buffers["mic"].extend, buffers["loopback"].extend)
    capture.start()
    print(f"Mikrofon: {capture.mic_name}")
    print(f"Wyjście:  {capture.loopback_name}")
    print(f"Nagrywam {args.sekundy:.0f} s - mów coś i puść dźwięk w słuchawkach...")
    time.sleep(args.sekundy)
    print("Przechwyt sprawny:", capture.healthy())
    capture.stop()

    args.folder.mkdir(parents=True, exist_ok=True)
    for name, data in buffers.items():
        path = args.folder / f"{name}.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(bytes(data))
        print(f"{path}: {len(data) / 32000:.1f} s audio")


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Ręczna weryfikacja (z użytkownikiem)**

Poproś użytkownika, żeby założył słuchawki, puścił w nich dowolny dźwięk (np. film) i mówił do mikrofonu, a następnie uruchom:

Run: `uv run python scripts/sprawdz_audio.py --sekundy 5 --folder nagrania_test`
Expected:
- wypisane nazwy mikrofonu i słuchawek,
- `Przechwyt sprawny: True`,
- `nagrania_test/mic.wav` ok. 5 s; `nagrania_test/loopback.wav` ok. 5 s, jeśli dźwięk grał cały czas (mniej, jeśli była cisza — to oczekiwane, w aplikacji lukę wypełnia `Pacer`).

Użytkownik odsłuchuje oba pliki: w `mic.wav` jest jego głos, w `loopback.wav` dźwięk z filmu, bez przyspieszeń i trzasków.

- [ ] **Step 4: Dodaj katalog nagrań testowych do .gitignore i commit**

Dopisz na końcu `.gitignore`:
```
# Nagrania testowe
nagrania_test/
*.wav
```

```bash
git add src/wsparcie_rozmowa/audio/capture.py scripts/sprawdz_audio.py .gitignore
git commit -m "feat(audio): przechwyt mikrofonu i loopback WASAPI + skrypt testowy"
```

---

### Task 12: Renderowanie transkryptu do HTML

**Files:**
- Create: `src/wsparcie_rozmowa/ui/render.py`
- Test: `tests/test_render.py`

- [ ] **Step 1: Napisz testy**

`tests/test_render.py`:
```python
from wsparcie_rozmowa.transcript.model import Gap, Utterance
from wsparcie_rozmowa.ui.render import MAX_ENTRIES, render_html, speaker_color


def utt(text, t, channel="loopback", speaker="Rozmówca 1", partial="", final=True):
    return Utterance(channel, speaker, text, partial, t, t + 1, final)


def test_escapes_html():
    assert "&lt;script&gt;" in render_html([utt("<script>", 0)], [])


def test_partial_text_is_grey_italic():
    out = render_html([], [utt("Dzień", 0, partial=" dobry", final=False)])
    assert "Dzień" in out
    assert "<i> dobry</i>" in out


def test_gap_is_rendered():
    out = render_html([Gap("loopback", 65, 70)], [])
    assert "przerwa w transkrypcji (Rozmówcy) 01:05–01:10" in out


def test_mic_utterances_have_background():
    assert 'bgcolor="#F1EFE8"' in render_html([utt("x", 0, channel="mic", speaker="Ja")], [])


def test_entries_sorted_by_time():
    out = render_html([utt("drugie", 5)], [utt("pierwsze", 1, final=False)])
    assert out.index("pierwsze") < out.index("drugie")


def test_old_entries_truncated_with_note():
    entries = [utt(f"w{i}", i) for i in range(MAX_ENTRIES + 5)]
    out = render_html(entries, [])
    assert "Starsze wypowiedzi" in out
    assert "w0<" not in out
    assert f"w{MAX_ENTRIES + 4}<" in out


def test_speaker_colors_differ():
    assert speaker_color("Rozmówca 1") != speaker_color("Rozmówca 2")
    assert speaker_color("Ja") != speaker_color("Rozmówca 1")
```

- [ ] **Step 2: Uruchom — ma się nie udać**

Run: `uv run pytest tests/test_render.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implementacja**

`src/wsparcie_rozmowa/ui/render.py`:
```python
import html
from collections.abc import Iterable

from ..storage.writer import CHANNEL_NAMES, fmt_time
from ..transcript.model import ME, Entry, Gap, Utterance

MAX_ENTRIES = 300
SPEAKER_COLORS = ("#534AB7", "#0F6E56", "#993C1D", "#993556", "#185FA5")
ME_COLOR = "#5F5E5A"
ME_BG = "#F1EFE8"
MUTED = "#888780"


def speaker_color(label: str) -> str:
    if label == ME:
        return ME_COLOR
    digits = "".join(c for c in label if c.isdigit())
    index = int(digits) - 1 if digits else 0
    return SPEAKER_COLORS[index % len(SPEAKER_COLORS)]


def render_entry(entry: Entry) -> str:
    if isinstance(entry, Gap):
        return (f'<p style="color:{MUTED}"><i>[przerwa w transkrypcji ({CHANNEL_NAMES[entry.channel]}) '
                f"{fmt_time(entry.t_start)}–{fmt_time(entry.t_end)}]</i></p>")
    head = (f'<span style="color:{speaker_color(entry.speaker)}; font-weight:600">'
            f"{html.escape(entry.speaker)} · {fmt_time(entry.t_start)}</span>")
    body = html.escape(entry.text)
    if entry.partial_text:
        body += f'<span style="color:{MUTED}"><i>{html.escape(entry.partial_text)}</i></span>'
    bg = f' bgcolor="{ME_BG}"' if entry.channel == "mic" else ""
    return f'<table width="100%" cellpadding="4" cellspacing="0"{bg}><tr><td>{head}<br>{body}</td></tr></table>'


def render_html(final_entries: Iterable[Entry], open_utterances: Iterable[Utterance]) -> str:
    entries = list(final_entries)
    note = ""
    if len(entries) > MAX_ENTRIES:
        entries = entries[-MAX_ENTRIES:]
        note = f'<p style="color:{MUTED}"><i>Starsze wypowiedzi są w pliku transkrypt.md</i></p>'
    combined = sorted(entries + list(open_utterances), key=lambda e: e.t_start)
    return note + "".join(render_entry(e) for e in combined)
```

- [ ] **Step 4: Uruchom — ma przejść**

Run: `uv run pytest tests/test_render.py -v`
Expected: `7 passed`

- [ ] **Step 5: Commit**

```bash
git add src/wsparcie_rozmowa/ui/render.py tests/test_render.py
git commit -m "feat(ui): renderowanie transkryptu do HTML"
```

---

### Task 13: Okienko, ustawienia, punkt startowy i tryb demo

> **Uwaga:** uwzględnij poprawki B (pkt 3) z sekcji „Poprawki po przeglądzie zadań 1–4” na końcu planu.
> **Uwaga:** uwzględnij też poprawkę H (pkt 1–5) na końcu planu — pkt 1–2 zrób PRZED Step 1 zadania 13.

**Files:**
- Create: `src/wsparcie_rozmowa/ui/dialogs.py`, `src/wsparcie_rozmowa/ui/settings.py`, `src/wsparcie_rozmowa/ui/overlay.py`, `src/wsparcie_rozmowa/app.py`, `uruchom.bat`
- Test: `tests/test_overlay_smoke.py`

- [ ] **Step 1: Napisz test dymny okna**

`tests/test_overlay_smoke.py`:
```python
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from wsparcie_rozmowa.config import Settings  # noqa: E402
from wsparcie_rozmowa.ui.overlay import OverlayWindow  # noqa: E402


def test_overlay_constructs(tmp_path):
    app = QApplication.instance() or QApplication([])
    w = OverlayWindow(Settings(language="en", output_dir=str(tmp_path)), session_factory=lambda *a: None, key_required=False)
    assert w.start_btn.text() == "Start"
    assert w.lang_combo.currentData() == "en"
    assert not w.refresh_btn.isEnabled()
    assert str(tmp_path) in w.footer.text()
    w.deleteLater()
    app.processEvents()
```

- [ ] **Step 2: Uruchom — ma się nie udać**

Run: `uv run pytest tests/test_overlay_smoke.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'wsparcie_rozmowa.ui.overlay'`

- [ ] **Step 3: Okna modalne zgodne z qasync**

`src/wsparcie_rozmowa/ui/dialogs.py`:
```python
import asyncio

from PySide6.QtWidgets import QDialog, QMessageBox, QWidget


async def run_dialog(dialog: QDialog) -> int:
    """Otwiera okno modalnie bez zagnieżdżonej pętli zdarzeń (bezpieczne z qasync).

    Zwraca kod wyniku z sygnału finished (dla QDialog: 1 = zaakceptowano).
    """
    future = asyncio.get_running_loop().create_future()

    def done(result: int) -> None:
        if not future.done():
            future.set_result(result)

    dialog.finished.connect(done)
    dialog.open()
    return await future


async def show_message(parent: QWidget, title: str, text: str,
                       icon: QMessageBox.Icon = QMessageBox.Icon.Information) -> None:
    box = QMessageBox(icon, title, text, QMessageBox.StandardButton.Ok, parent)
    await run_dialog(box)
```

- [ ] **Step 4: Okno ustawień**

`src/wsparcie_rozmowa/ui/settings.py`:
```python
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit,
    QPushButton, QWidget,
)

from ..config import Settings, default_output_dir, get_soniox_key, save_settings, set_soniox_key


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Ustawienia")
        self.setMinimumWidth(460)
        self._settings = settings

        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText(
            "Klucz zapisany - wpisz nowy, aby zmienić" if get_soniox_key()
            else "Wklej klucz API projektu Soniox w regionie UE"
        )
        self.dir_edit = QLineEdit(str(settings.output_path))
        browse = QPushButton("Wybierz…")
        browse.clicked.connect(self._browse)
        self.reminder = QCheckBox("Przypominaj o słuchawkach przed startem")
        self.reminder.setChecked(settings.headphones_reminder)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)

        dir_row = QHBoxLayout()
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(browse)
        form = QFormLayout(self)
        form.addRow("Klucz API Soniox:", self.key_edit)
        form.addRow("Folder zapisu:", dir_row)
        form.addRow(self.reminder)
        form.addRow(buttons)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Folder zapisu", self.dir_edit.text())
        if path:
            self.dir_edit.setText(path)

    def _save(self) -> None:
        key = self.key_edit.text().strip()
        if key:
            set_soniox_key(key)
        chosen = self.dir_edit.text().strip()
        self._settings.output_dir = "" if chosen in ("", str(default_output_dir())) else chosen
        self._settings.headphones_reminder = self.reminder.isChecked()
        save_settings(self._settings)
        self.accept()
```

- [ ] **Step 5: Okienko główne**

`src/wsparcie_rozmowa/ui/overlay.py`:
```python
import asyncio
import html
import logging
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QByteArray, Qt, QTimer, QUrl
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton,
    QTextBrowser, QVBoxLayout, QWidget,
)
from qasync import asyncSlot

from ..audio.types import CaptureError
from ..config import Settings, get_soniox_key, save_settings
from ..session import Session
from ..storage.writer import fmt_time
from .dialogs import run_dialog, show_message
from .render import render_html
from .settings import SettingsDialog

log = logging.getLogger(__name__)

# (język, folder bazowy, on_changed, on_status) -> Session
SessionFactory = Callable[[str, Path, Callable[[], None], Callable[[], None]], Session]
LANGUAGES = (("PL", "pl"), ("EN", "en"))
IDLE_TEXT = "Gotowe. Wybierz język i kliknij Start."
OK_COLOR, WARN_COLOR, ERR_COLOR = "#3B6D11", "#854F0B", "#A32D2D"


class OverlayWindow(QWidget):
    REFRESH_MS = 100
    RENDER_EVERY = 2     # render co 2 odświeżenia = 200 ms
    LEVEL_GAIN = 300     # mowa ma niski RMS - wzmacniamy skalę wskaźnika

    def __init__(self, settings: Settings, session_factory: SessionFactory, key_required: bool) -> None:
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("Wsparcie rozmowy")
        self._settings = settings
        self._session_factory = session_factory
        self._key_required = key_required
        self._session: Session | None = None
        self._busy = False
        self._dirty = False
        self._ticks = 0
        self._error_shown = False
        self._close_after_stop = False
        self._build_ui()
        self._timer = QTimer(self)
        self._timer.setInterval(self.REFRESH_MS)
        self._timer.timeout.connect(self._refresh)
        if settings.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(settings.window_geometry.encode("ascii")))
        else:
            self.resize(400, 520)

    # --- budowa UI ---------------------------------------------------------

    def _build_ui(self) -> None:
        self.start_btn = QPushButton("Start")
        self.start_btn.clicked.connect(self._on_start_stop_clicked)
        self.lang_combo = QComboBox()
        for label, code in LANGUAGES:
            self.lang_combo.addItem(label, code)
        self.lang_combo.setCurrentIndex(max(self.lang_combo.findData(self._settings.language), 0))
        self.mic_bar = self._level_bar("Poziom mikrofonu (Ty)")
        self.loop_bar = self._level_bar("Poziom dźwięku rozmówców")
        self.time_label = QLabel("00:00")
        self.refresh_btn = self._icon_button("↻", "Przełącz na bieżące urządzenia audio")
        self.refresh_btn.setEnabled(False)
        self.refresh_btn.clicked.connect(self._on_refresh_devices)
        self.settings_btn = self._icon_button("⚙", "Ustawienia")
        self.settings_btn.clicked.connect(self._on_settings_clicked)

        top = QHBoxLayout()
        for widget in (self.start_btn, self.lang_combo, QLabel("🎤"), self.mic_bar, QLabel("🎧"), self.loop_bar):
            top.addWidget(widget)
        top.addStretch(1)
        for widget in (self.time_label, self.refresh_btn, self.settings_btn):
            top.addWidget(widget)

        self.status_label = QLabel(IDLE_TEXT)
        self.status_label.setWordWrap(True)
        self.view = QTextBrowser()
        self.footer = QLabel()
        self.footer.setTextFormat(Qt.TextFormat.RichText)
        self.footer.setOpenExternalLinks(True)
        self._show_footer_path(self._settings.output_path, link=False)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.status_label)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.footer)

    def _level_bar(self, tooltip: str) -> QProgressBar:
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setTextVisible(False)
        bar.setFixedSize(40, 8)
        bar.setToolTip(tooltip)
        return bar

    def _icon_button(self, text: str, tooltip: str) -> QPushButton:
        button = QPushButton(text)
        button.setToolTip(tooltip)
        button.setFixedWidth(28)
        return button

    def _show_footer_path(self, path: Path, link: bool) -> None:
        if link:
            url = QUrl.fromLocalFile(str(path)).toString()
            self.footer.setText(f'<a href="{url}">Otwórz folder z transkryptem</a> — {html.escape(str(path))}')
        else:
            self.footer.setText(f"Zapis: {html.escape(str(path))}")

    # --- start / stop ------------------------------------------------------

    @asyncSlot()
    async def _on_start_stop_clicked(self) -> None:
        if self._busy:
            return
        if self._session is None:
            await self._start()
        else:
            await self._stop()

    async def _start(self) -> None:
        if self._key_required and not get_soniox_key():
            await show_message(self, "Brak klucza", "Wpisz klucz API Soniox (projekt w regionie UE) w ustawieniach.")
            await self._edit_settings()
            return
        if self._settings.headphones_reminder and not await self._confirm_headphones():
            return
        language = self.lang_combo.currentData()
        self._settings.language = language
        save_settings(self._settings)

        session = self._session_factory(language, self._settings.output_path, self._mark_dirty, self._on_status)
        self._session = session
        self._busy = True
        self._error_shown = False
        self.start_btn.setEnabled(False)
        self.status_label.setText("Łączenie…")
        try:
            await session.start()
        except (CaptureError, OSError, RuntimeError) as e:
            log.exception("Nie udało się rozpocząć sesji")
            self._session = None
            self.status_label.setText(IDLE_TEXT)
            await show_message(self, "Nie udało się rozpocząć", str(e), QMessageBox.Icon.Warning)
            return
        finally:
            self._busy = False
            self.start_btn.setEnabled(True)

        self.start_btn.setText("Stop")
        self.lang_combo.setEnabled(False)
        self.settings_btn.setEnabled(False)
        self.refresh_btn.setEnabled(True)
        self.view.clear()
        self._show_footer_path(session.folder, link=False)
        self._timer.start()
        self._on_status()

    async def _stop(self) -> None:
        session = self._session
        if session is None:
            return
        self._busy = True
        self.start_btn.setEnabled(False)
        self.start_btn.setText("Kończenie…")
        try:
            await session.stop()
        finally:
            self._busy = False
            self._timer.stop()
            self._session = None
            self.start_btn.setEnabled(True)
            self.start_btn.setText("Start")
            self.lang_combo.setEnabled(True)
            self.settings_btn.setEnabled(True)
            self.refresh_btn.setEnabled(False)
            self.mic_bar.setValue(0)
            self.loop_bar.setValue(0)
        self._render(session)
        self.status_label.setText("Sesja zakończona. Transkrypt zapisany.")
        self._show_footer_path(session.folder, link=True)
        if self._close_after_stop:
            self.close()

    async def _confirm_headphones(self) -> bool:
        box = QMessageBox(self)
        box.setWindowTitle("Słuchawki")
        box.setText("Używaj słuchawek. Bez nich mikrofon nagra też rozmówców i transkrypt będzie zdublowany.")
        box.setStandardButtons(QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        check = QCheckBox("Nie pokazuj ponownie")
        box.setCheckBox(check)
        await run_dialog(box)
        ok = box.clickedButton() == box.button(QMessageBox.StandardButton.Ok)
        if ok and check.isChecked():
            self._settings.headphones_reminder = False
            save_settings(self._settings)
        return ok

    async def _fatal_error(self, message: str) -> None:
        await self._stop()
        await show_message(
            self, "Transkrypcja zatrzymana",
            f"Usługa transkrypcji zgłosiła błąd:\n{message}\n\n"
            "Sprawdź klucz API Soniox oraz dostęp projektu do regionu UE.",
            QMessageBox.Icon.Warning,
        )

    # --- ustawienia i urządzenia ---------------------------------------------

    @asyncSlot()
    async def _on_settings_clicked(self) -> None:
        await self._edit_settings()

    async def _edit_settings(self) -> None:
        dialog = SettingsDialog(self._settings, self)
        if await run_dialog(dialog) == QDialog.DialogCode.Accepted.value:
            self._show_footer_path(self._settings.output_path, link=False)

    def _on_refresh_devices(self) -> None:
        if self._session is not None:
            self._session.restart_capture()

    # --- odświeżanie -------------------------------------------------------

    def _mark_dirty(self) -> None:
        self._dirty = True

    def _on_status(self) -> None:
        session = self._session
        if session is None:
            return
        states = list(session.statuses.values())
        errors = [s.message for s in states if s.state == "error"]
        if errors:
            self.status_label.setText(f"<span style='color:{ERR_COLOR}'>Błąd transkrypcji: {html.escape(errors[0])}</span>")
            if not self._error_shown and not self._busy:
                self._error_shown = True
                asyncio.ensure_future(self._fatal_error(errors[0]))
            return
        if session.capture_message:
            text = f"<span style='color:{WARN_COLOR}'>Problem z audio: {html.escape(session.capture_message)}</span>"
        elif any(s.state in ("connecting", "reconnecting") for s in states):
            text = f"<span style='color:{WARN_COLOR}'>Łączenie z usługą transkrypcji…</span>"
        elif any(s.state == "stopped" for s in states):
            text = "Zatrzymywanie…"
        else:
            text = f"<span style='color:{OK_COLOR}'>Transkrypcja działa</span>"
        self.status_label.setText(text)

    def _refresh(self) -> None:
        session = self._session
        if session is None:
            return
        self.mic_bar.setValue(min(100, int(session.levels["mic"] * self.LEVEL_GAIN)))
        self.loop_bar.setValue(min(100, int(session.levels["loopback"] * self.LEVEL_GAIN)))
        self.time_label.setText(fmt_time(session.elapsed()))
        self._ticks += 1
        if self._dirty and self._ticks % self.RENDER_EVERY == 0:
            self._dirty = False
            self._render(session)

    def _render(self, session: Session) -> None:
        bar = self.view.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 4
        previous = bar.value()
        self.view.setHtml(render_html(session.transcript.entries(), session.transcript.open_utterances()))
        bar.setValue(bar.maximum() if at_bottom else previous)

    # --- zamykanie ---------------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._session is not None:
            event.ignore()
            self._close_after_stop = True
            if not self._busy:
                asyncio.ensure_future(self._stop())
            return
        self._settings.window_geometry = self.saveGeometry().toBase64().data().decode("ascii")
        save_settings(self._settings)
        event.accept()
```

- [ ] **Step 6: Punkt startowy**

`src/wsparcie_rozmowa/app.py`:
```python
import argparse
import asyncio
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import qasync
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from .audio.null import NullCapture
from .config import get_soniox_key, load_settings, log_dir
from .session import CaptureFactory, Session
from .stt.base import OnSttEvent, TranscriberFactory
from .stt.fake import FakeTranscriber
from .stt.soniox import SonioxTranscriber
from .ui.overlay import OverlayWindow, SessionFactory


def setup_logging() -> None:
    folder = log_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler, logging.StreamHandler()])
    logging.getLogger("websockets").setLevel(logging.WARNING)


def make_session_factory(demo: bool) -> SessionFactory:
    transcriber_factory: TranscriberFactory
    capture_factory: CaptureFactory
    if demo:
        transcriber_factory = FakeTranscriber
        capture_factory = NullCapture
        provider = "demo"
    else:
        from .audio.capture import CaptureManager

        def transcriber_factory(channel, language: str, diarization: bool, on_event: OnSttEvent):
            key = get_soniox_key()
            if not key:
                raise RuntimeError("Brak klucza API Soniox - wpisz go w ustawieniach.")
            return SonioxTranscriber(key, language, diarization, on_event)

        capture_factory = CaptureManager
        provider = "soniox-eu"

    def session_factory(language: str, output_root: Path, on_changed, on_status) -> Session:
        return Session(
            language=language,
            output_root=output_root,
            transcriber_factory=transcriber_factory,
            capture_factory=capture_factory,
            provider_name=provider,
            on_changed=on_changed,
            on_status=on_status,
        )

    return session_factory


def main() -> None:
    parser = argparse.ArgumentParser(prog="wsparcie-rozmowa")
    parser.add_argument("--demo", action="store_true", help="tryb demonstracyjny: bez mikrofonu i bez Soniox")
    args = parser.parse_args()

    setup_logging()
    app = QApplication(sys.argv)
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)
    closed = asyncio.Event()
    app.aboutToQuit.connect(closed.set)

    window = OverlayWindow(load_settings(), make_session_factory(args.demo), key_required=not args.demo)
    window.show()
    with loop:
        loop.run_until_complete(closed.wait())
```

`uruchom.bat`:
```bat
@echo off
cd /d "%~dp0"
uv run wsparcie-rozmowa %*
```

- [ ] **Step 7: Uruchom test dymny i wszystkie testy**

Run: `uv run pytest -q`
Expected: wszystkie przechodzą (w tym `test_overlay_constructs`)

- [ ] **Step 8: Ręczna weryfikacja trybu demo (z użytkownikiem)**

Run (w tle, okno otworzy się na pulpicie): `uv run wsparcie-rozmowa --demo`

Poproś użytkownika o sprawdzenie:
- okno jest nad innymi oknami, da się je przesunąć i zmienić rozmiar,
- po Start pojawia się przypomnienie o słuchawkach,
- w ciągu ~20 s pojawiają się kolejno: Rozmówca 1, Ja (na szarym tle), Rozmówca 2, Ja — słowa najpierw szare kursywą, potem zwykłe,
- licznik czasu rośnie,
- po Stop w stopce jest link „Otwórz folder z transkryptem”, a w folderze są `transkrypt.md`, `transkrypt.jsonl`, `meta.json` z 4 wypowiedziami w kolejności czasowej,
- po zamknięciu i ponownym otwarciu okno wraca w to samo miejsce.

- [ ] **Step 9: Commit**

```bash
git add src/wsparcie_rozmowa/ui src/wsparcie_rozmowa/app.py uruchom.bat tests/test_overlay_smoke.py
git commit -m "feat(ui): okienko na wierzchu, ustawienia, punkt startowy i tryb demo"
```

---

### Task 14: Test Soniox na pliku i konfiguracja konta (z użytkownikiem)

> **Uwaga:** uwzględnij poprawki B (pkt 4) z sekcji „Poprawki po przeglądzie zadań 1–4” na końcu planu.
> **Uwaga:** uwzględnij też poprawkę F (pkt 7 i 10) oraz poprawkę G (pkt 2) na końcu planu.

**Files:**
- Create: `scripts/test_soniox_plik.py`
- Modify: `docs/superpowers/specs/2026-12-03-rdzen-transkrypcja-design.md` (sekcja 10 — wyniki)

- [ ] **Step 1: Skrypt testu na pliku**

`scripts/test_soniox_plik.py`:
```python
"""Przepuszcza plik WAV (16 kHz, mono, 16 bit) przez Soniox (region UE).

Użycie: uv run python scripts/test_soniox_plik.py PLIK.wav [--jezyk pl] [--diaryzacja] [--szybko]
  --szybko  wysyła audio bez czekania (sprawdza, czy Soniox przyjmuje szybciej niż w czasie rzeczywistym)
"""
import argparse
import asyncio
import time
import wave

from wsparcie_rozmowa.audio.types import AudioChunk
from wsparcie_rozmowa.config import get_soniox_key
from wsparcie_rozmowa.stt.base import SttUpdate
from wsparcie_rozmowa.stt.soniox import SonioxTranscriber


async def run(path: str, language: str, diarization: bool, fast: bool) -> None:
    key = get_soniox_key()
    if not key:
        raise SystemExit("Brak klucza - zapisz go w ustawieniach aplikacji (⚙).")
    t0 = time.monotonic()
    buffer = []

    def on_event(event) -> None:
        if not isinstance(event, SttUpdate):
            print(event)
            return
        buffer.extend(event.final)
        if event.endpoint and buffer:
            lag = (time.monotonic() - t0) - buffer[-1].t_end
            speakers = ",".join(sorted({tok.speaker or "-" for tok in buffer}))
            text = "".join(tok.text for tok in buffer).strip()
            print(f"[{buffer[0].t_start:6.1f} s | mówcy {speakers} | opóźnienie {lag:4.1f} s] {text}")
            buffer.clear()

    transcriber = SonioxTranscriber(key, language, diarization, on_event)
    await transcriber.start()
    with wave.open(path, "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (16000, 1, 2):
            raise SystemExit("Wymagany WAV 16 kHz, mono, 16 bit (np. z scripts/sprawdz_audio.py)")
        position = 0.0
        while data := w.readframes(1600):
            chunk = AudioChunk(position, data)
            transcriber.send_audio(chunk)
            position = chunk.t_end
            await asyncio.sleep(0 if fast else chunk.duration)
    await transcriber.stop(timeout=30)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("plik")
    parser.add_argument("--jezyk", default="pl", choices=["pl", "en"])
    parser.add_argument("--diaryzacja", action="store_true")
    parser.add_argument("--szybko", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.plik, args.jezyk, args.diaryzacja, args.szybko))


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Commit skryptu**

```bash
git add scripts/test_soniox_plik.py
git commit -m "test: ręczny skrypt testu Soniox na pliku WAV"
```

- [ ] **Step 3: Konto Soniox (robi użytkownik)**

Przekaż użytkownikowi instrukcję:
1. Załóż konto na soniox.com i zaloguj się do konsoli.
2. Security & compliance → Region access → zamów dostęp do regionu EU (czekaj na akceptację).
3. Po akceptacji utwórz projekt w regionie EU i wygeneruj w nim klucz API.
4. Uruchom aplikację (`uruchom.bat`), kliknij ⚙ i wklej klucz.

- [ ] **Step 4: Test jakości i opóźnień (z użytkownikiem)**

Nagraj próbkę rozmowy kilku osób: użytkownik puszcza w słuchawkach polski wywiad/podcast z 2–3 osobami i uruchamia:

Run: `uv run python scripts/sprawdz_audio.py --sekundy 60 --folder nagrania_test`

Następnie:

Run: `uv run python scripts/test_soniox_plik.py nagrania_test/loopback.wav --jezyk pl --diaryzacja`
Expected: linie z tekstem, różne numery mówców dla różnych osób, `opóźnienie` zwykle ≤ ~3 s, na końcu `SttStatus(state='stopped')`.

Run: `uv run python scripts/test_soniox_plik.py nagrania_test/loopback.wav --jezyk pl --diaryzacja --szybko`
Expected: albo te same wyniki szybciej (Soniox przyjmuje audio szybciej niż w czasie rzeczywistym — dosyłanie bufora po zerwaniu działa), albo błąd/rozłączenie (wtedy dosyłanie bufora wymaga ograniczenia tempa — zanotuj).

- [ ] **Step 5: Zapisz wyniki w specyfikacji**

W sekcji 10 specyfikacji zamień punkty „Czy Soniox przyjmuje dosyłanie…” i „Jakość diaryzacji…” na wyniki (np. „Zweryfikowano 2026-12-xx: …”), dopisz zmierzone typowe opóźnienie.

```bash
git add docs/superpowers/specs/2026-12-03-rdzen-transkrypcja-design.md
git commit -m "docs: wyniki weryfikacji Soniox (UE, opóźnienia, diaryzacja)"
```

---

### Task 15: Test akceptacyjny w prawdziwej rozmowie (z użytkownikiem)

**Files:**
- Modify: `docs/superpowers/specs/2026-12-03-rdzen-transkrypcja-design.md` (sekcja 7 — wynik)

- [ ] **Step 1: Pełna lista testów automatycznych**

Run: `uv run pytest -q`
Expected: wszystkie przechodzą

- [ ] **Step 2: Rozmowa testowa (robi użytkownik)**

Użytkownik uruchamia `uruchom.bat`, wybiera PL, klika Start i prowadzi ~10 min rozmowę z 2–3 znajomymi:
- raz w Teams (aplikacja desktopowa), raz w Teams lub Meet w przeglądarce,
- w trakcie odłącza i podłącza słuchawki (sprawdzenie automatycznego restartu; jeśli dźwięk nie wraca — przycisk ↻),
- na chwilę wyłącza Wi-Fi na ~10 s (sprawdzenie ponownego łączenia — po powrocie transkrypcja się wznawia, tekst z przerwy pojawia się z opóźnieniem).

- [ ] **Step 3: Ocena kryteriów (sekcja 7 specyfikacji)**

Sprawdź z użytkownikiem:
1. tekst wstępny pojawia się w ~1 s, ostateczny w ~3 s,
2. rozmówcy są rozróżniani w stopniu użytecznym,
3. działa w Teams desktop i w przeglądarce,
4. po Stop `transkrypt.md` jest kompletny i w kolejności czasowej; zabicie procesu w Menedżerze zadań w trakcie rozmowy nie traci wcześniejszych wypowiedzi (sprawdź `transkrypt.jsonl`),
5. testy automatyczne przechodzą.

Jeśli log jest potrzebny do diagnozy: `%LOCALAPPDATA%\Wsparcie_rozmowa\Logs\app.log`.

- [ ] **Step 4: Zapisz wynik i commit**

Dopisz w sekcji 7 specyfikacji wynik testu akceptacyjnego (data, co działa, znalezione problemy).

```bash
git add docs/superpowers/specs/2026-12-03-rdzen-transkrypcja-design.md
git commit -m "docs: wynik testu akceptacyjnego części 1"
```

---

## Poprawki po przeglądzie zadań 1–4 (obowiązują)

Przegląd (Opus) zadań 1–4 wykazał dwa ryzyka i dwie luki w zadaniu 5. Poniższe poprawki **zastępują** odpowiadające im fragmenty zadań. Zadania, których dotyczą, mają na początku odsyłacz do tej sekcji.

### Poprawka A — Pacer: cisza tylko, gdy kanał milczy (zmienia Task 3)

Problem: przy opóźnionej dostawie z mikrofonu `tick` wstawiał ciszę w środek ciągłej mowy, a oś czasu mikrofonu zostawała trwale przesunięta. Rozwiązanie: dosypujemy ciszę tylko wtedy, gdy od `IDLE` s nie przyszły nowe dane.

`src/wsparcie_rozmowa/audio/pacer.py` — pełna nowa treść:
```python
from typing import Callable

from .types import BYTES_PER_SAMPLE, SAMPLE_RATE, AudioChunk


class Pacer:
    """Utrzymuje oś czasu audio kanału zgodną z zegarem sesji.

    Loopback WASAPI nie dostarcza danych w ciszy. Gdy kanał milczy od IDLE s,
    a jego oś opóźnia się o więcej niż MAX_LAG, dosypujemy ciszę - dzięki temu
    czasy zwracane przez dostawcę transkrypcji odpowiadają czasowi sesji,
    a połączenie nie wygasa. Spóźnione (ale płynące) dane nie są dopełniane.
    """

    MAX_LAG = 0.3
    TARGET_LAG = 0.1
    IDLE = 0.4

    def __init__(self, emit: Callable[[AudioChunk], None]) -> None:
        self._emit = emit
        self._samples = 0
        self._seen = 0
        self._last_data = 0.0

    @property
    def position(self) -> float:
        return self._samples / SAMPLE_RATE

    def push(self, pcm: bytes) -> None:
        if not pcm:
            return
        chunk = AudioChunk(self.position, pcm)
        self._samples += len(pcm) // BYTES_PER_SAMPLE
        self._emit(chunk)

    def tick(self, now: float) -> None:
        """now: sekundy od startu sesji."""
        if self._samples != self._seen:
            self._seen = self._samples
            self._last_data = now
        if now - self.position <= self.MAX_LAG or now - self._last_data < self.IDLE:
            return
        missing = int((now - self.TARGET_LAG - self.position) * SAMPLE_RATE)
        step = SAMPLE_RATE // 10
        while missing > 0:
            n = min(step, missing)
            self.push(bytes(n * BYTES_PER_SAMPLE))
            missing -= n
        self._seen = self._samples  # własna cisza nie liczy się jako nowe dane
```

`tests/test_pacer.py` — pełna nowa treść (asercje na liczbach zmiennoprzecinkowych przez `pytest.approx`):
```python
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
```

Commit: `fix(audio): Pacer dosypuje ciszę tylko, gdy kanał milczy`

### Poprawka B — wykrywanie końca wypowiedzi wyłączane per kanał (zmienia Task 4, 5, 13, 14)

Dokumentacja Soniox: wykrywanie końca wypowiedzi pogarsza dokładność diaryzacji. Domyślnie: mikrofon — włączone, kanał rozmówców (diaryzacja) — wyłączone; do porównania w Task 14.

1. `src/wsparcie_rozmowa/stt/soniox_protocol.py` — `build_config` dostaje parametr:
```python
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
```
Test dopisany w `tests/test_soniox_protocol.py`:
```python
def test_build_config_can_disable_endpoint_detection():
    cfg = json.loads(build_config("pl", diarization=True, endpoint_detection=False))
    assert cfg["enable_endpoint_detection"] is False
```
W tym samym pliku w `test_parse_splits_final_and_partial_and_applies_offset` zamień asercję na tokenach ostatecznych na:
```python
    [final] = r.update.final
    assert (final.text, final.speaker) == ("Dzień", "1")
    assert (final.t_start, final.t_end) == pytest.approx((10.1, 10.4))
```
i dodaj `import pytest` na górze. Commit: `feat(stt): wykrywanie końca wypowiedzi konfigurowane per kanał`

2. Task 5: `SonioxTranscriber.__init__` dostaje parametr `endpoint_detection: bool = True` (po `on_event`, przed `url`), zapisuje go w `self._endpoint_detection` i przekazuje w `_session`: `build_config(self._language, self._diarization, self._endpoint_detection)`.

3. Task 13 (`app.py`, gałąź nie-demo): `return SonioxTranscriber(key, language, diarization, on_event, endpoint_detection=not diarization)`.

4. Task 14 (`scripts/test_soniox_plik.py`): dodaj argument `parser.add_argument("--endpoint", choices=["auto", "on", "off"], default="auto")`; w `run` przyjmij parametr `endpoint: str` i utwórz transkrypcję z `endpoint_detection = (not diarization) if endpoint == "auto" else endpoint == "on"`. W skrypcie wypowiedź jest wypisywana przy `endpoint` **albo** gdy od ostatniego tokenu minęło ≥ 1,5 s (bez `<end>` skrypt inaczej nic by nie wypisał) — zastąp warunek `if event.endpoint and buffer:` przez:
```python
        gap = len(buffer) >= 2 and buffer[-1].t_start - buffer[-2].t_end >= 1.5
        if (event.endpoint or gap) and buffer:
```
W kroku 4 Task 14 uruchom test dwukrotnie: `--diaryzacja --endpoint off` oraz `--diaryzacja --endpoint on`, i porównaj rozróżnianie mówców oraz opóźnienie.

### Poprawka C — Transkrypt zamyka „zastygłe” wypowiedzi (zmienia Task 7 i 10)

Bez `<end>` wypowiedź rozmówcy zamykała się dopiero przy następnym tokenie. Dodajemy zamykanie po `STALE_AFTER` s bez nowych tokenów.

1. Task 7, `src/wsparcie_rozmowa/transcript/model.py`: obok `PAUSE_SPLIT` dodaj stałą `STALE_AFTER = 3.0  # s bez nowych tokenów - wypowiedź uznajemy za zakończoną`, a w klasie `Transcript` (po `finalize_all`) metodę:
```python
    def finalize_stale(self, now: float) -> None:
        """Zamyka wypowiedzi, do których od STALE_AFTER s nie przybyły tokeny (np. bez <end>)."""
        changed = False
        for channel, state in self._channels.items():
            if state.current and not state.partial and now - state.current[-1].t_end >= STALE_AFTER:
                self._finalize_current(channel)
                changed = True
        if changed:
            self._notify_changed()
```
Testy dopisane w `tests/test_transcript.py`:
```python
def test_finalize_stale_closes_quiet_utterance():
    tr = Transcript()
    tr.apply("loopback", SttUpdate(final=(tok("Tak", 0.0, "1"),)))
    tr.finalize_stale(2.0)
    assert tr.entries() == []
    tr.finalize_stale(3.5)
    assert [u.text for u in tr.entries()] == ["Tak"]


def test_finalize_stale_waits_while_partial_pending():
    tr = Transcript()
    tr.apply("loopback", SttUpdate(final=(tok("Tak", 0.0, "1"),), partial=(tok(" i", 0.4, "1"),)))
    tr.finalize_stale(10.0)
    assert tr.entries() == []
```
Oczekiwany wynik Task 7 po poprawce: `12 passed`.

2. Task 10, `src/wsparcie_rozmowa/session.py`, w `_tick_loop` zaraz po pętli `for ch in CHANNELS:` dodaj linię:
```python
            self.transcript.finalize_stale(now)
```

### Poprawka D — SonioxTranscriber: granica sfinalizowanego audio i odporność (zmienia Task 5)

1. Fragment audio przecinający granicę `final_audio_proc_ms` był w całości wysyłany ponownie po zerwaniu połączenia, co dublowało słowa. Wydziel zwalnianie bufora do metody i przycinaj fragment graniczny. W `soniox.py` dodaj import `from ..audio.types import BYTES_PER_SAMPLE, SAMPLE_RATE, AudioChunk` (zamiast samego `AudioChunk`), dodaj metodę w sekcji „bufor”:
```python
    def _release_finalized(self, done: float) -> None:
        """Zwalnia audio sfinalizowane przez serwer; fragment na granicy jest przycinany."""
        while self._inflight:
            c = self._inflight[0]
            if c.t_end <= done + 1e-6:
                self._inflight.popleft()
                continue
            if c.t_start < done:
                cut = int(round((done - c.t_start) * SAMPLE_RATE)) * BYTES_PER_SAMPLE
                self._inflight[0] = AudioChunk(c.t_start + cut / (SAMPLE_RATE * BYTES_PER_SAMPLE), c.pcm[cut:])
            break
```
a w `_receiver` zastąp blok `if resp.final_audio_s is not None and self._offset is not None: ...` przez:
```python
            if resp.final_audio_s is not None and self._offset is not None:
                self._release_finalized(self._offset + resp.final_audio_s)
```

2. Niezrozumiała odpowiedź serwera nie może zabić transkrypcji. W `_receiver` zastąp linię `resp = parse_response(raw, self._offset or 0.0)` przez:
```python
            try:
                resp = parse_response(raw, self._offset or 0.0)
            except (ValueError, AttributeError, TypeError):
                log.warning("Soniox: pominięto niezrozumiałą odpowiedź")
                continue
```

3. Nieprzewidziany wyjątek nie może zostawić cichego, martwego zadania. W `_run`, po ostatnim `except (OSError, ConnectionClosed, RetryableSttError, asyncio.TimeoutError) ...` dodaj:
```python
            except Exception as e:
                log.exception("Soniox: nieoczekiwany błąd")
                self._on_event(SttStatus("error", f"Nieoczekiwany błąd transkrypcji: {e}"))
                self._finished.set()
                return
```

4. Testy dopisane w `tests/test_soniox.py` (dodaj `import pytest` na górze):
```python
async def garbage_then_echo(server, idx, ws):
    await ws.send("to nie jest json")
    await echo_words(server, idx, ws)


async def test_malformed_response_is_skipped():
    server = FakeSoniox([garbage_then_echo])
    events = []
    async with running(server) as url:
        t = SonioxTranscriber("k", "pl", False, events.append, url=url)
        await t.start()
        t.send_audio(chunk(0))
        await wait_for(lambda: len(finals(events)) == 1)
        await t.stop(timeout=2)
    assert len(server.configs) == 1
    assert not any(isinstance(e, SttStatus) and e.state == "error" for e in events)


async def test_endpoint_detection_flag_reaches_config():
    server = FakeSoniox([echo_words])
    async with running(server) as url:
        t = SonioxTranscriber("k", "pl", True, lambda e: None, endpoint_detection=False, url=url)
        await t.start()
        await wait_for(lambda: len(server.configs) == 1)
        await t.stop(timeout=2)
    assert server.configs[0]["enable_endpoint_detection"] is False


def test_release_finalized_trims_straddling_chunk():
    t = SonioxTranscriber("k", "pl", False, lambda e: None, url="ws://127.0.0.1:9")
    t._inflight.extend([chunk(0), chunk(1)])
    t._release_finalized(0.15)
    assert len(t._inflight) == 1
    c = t._inflight[0]
    assert c.t_start == pytest.approx(0.15)
    assert c.duration == pytest.approx(0.05)
```
Oczekiwany wynik Task 5 po poprawkach: `7 passed`.

### Poprawka E — dokładniejsze testy konwersji (zmienia Task 2)

W `tests/test_convert.py`:
- dodaj `import pytest` na górze;
- w `test_chunk_duration_and_end` użyj `pytest.approx(0.1)` i `pytest.approx(1.1)`;
- na końcu `test_stereo_48k_becomes_mono_16k` dodaj `assert abs(rms_level(out) - 0.3536) < 0.03`;
- dopisz test:
```python
def test_mono_48k_becomes_16k():
    d = Downmixer(in_rate=48_000, channels=1)
    out = b"".join(d.process(_sine(48_000, 0.1).tobytes()) for _ in range(10))
    assert 14_000 <= len(out) // 2 <= 16_000
```
Commit: `test(audio): dokładniejsze testy konwersji`

### Poprawka F — po przeglądzie zadania 5 (WDROŻONA 2026-12-04; zmienia `stt/soniox.py`, `stt/base.py`, `tests/test_soniox.py`, Task 14)

> **Stan:** wdrożona (commity 80fe551–397e494) i zatwierdzona w przeglądzie. Pole `_finished` usunięto (pkt 8) — fragmenty Task 5 i Poprawki D, które się do niego odwołują, są nieaktualne; źródłem prawdy dla `stt/soniox.py` jest kod w repo. Pkt 7 i 10 mają jeszcze część do zrobienia w Task 14.

Stan: zadanie 5 wdrożone (commit 2cd41be, 26 testów przechodzi). Przegląd Opus: **DO POPRAWY**. Poniższe poprawki zostały sprawdzone przez recenzenta na kopii kodu (26/26 testów, każdy błąd znika). Każdą wprowadź z testem.

1. **(krytyczne) Zerwanie w trakcie handshake = błąd krytyczny zamiast ponawiania.** `websockets` rzuca wtedy `InvalidMessage` (podklasa `InvalidHandshake`, nie `OSError`) → trafia do `except Exception` → `SttStatus("error")` → okno zatrzymuje sesję z komunikatem o kluczu API. Narusza spec. 5. Poprawka: import `InvalidHandshake`; `except InvalidStatus` zostaje PRZED nim; w krotce ponawianych wyjątków dodaj `InvalidHandshake`:
```python
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus
...
            except (OSError, ConnectionClosed, InvalidHandshake, RetryableSttError, asyncio.TimeoutError) as e:
```
Test: serwer `asyncio.start_server`, który od razu zamyka połączenie, `backoff=(0.01,)`; po 0,3 s ≥ 2 próby połączenia i brak statusu `error`.

2. **Backoff nie rośnie przy błędzie JSON po połączeniu** (np. 503): `self._attempt = 0` zeruje się w `_session` zaraz po wysłaniu konfiguracji → łączenie co 1 s bez końca, status miga. Poprawka: usuń zerowanie z `_session`; w `_receiver` po sprawdzeniu `error_code` dodaj `self._attempt = 0  # serwer przyjął strumień`. Test: serwer odsyłający błąd 503 JSON, `backoff=(0.2, 0.4, 0.8)` → rosnące odstępy między próbami.

3. **Wolny stop i późne wykrywanie martwego połączenia** (domyślne `close_timeout=10`, `ping_interval=20`, `ping_timeout=20`; `stop(timeout=1)` trwał 11 s; połączenie półotwarte wykrywane po 20–40 s, więcej niż bufor 30 s). Poprawka:
```python
        async with connect(self._url, additional_headers=headers, open_timeout=10,
                           ping_interval=5, ping_timeout=10, close_timeout=2) as ws:
```

4. **Nieoczekiwane `finished` kończy transkrypcję po cichu.** W `_receiver`:
```python
            if resp.finished:
                if not self._closing:  # niesfinalizowane audio zostaje w _inflight i pójdzie ponownie
                    raise RetryableSttError("Soniox zakończył strumień bez żądania")
                self._inflight.clear()
                return
```

5. **Stop w trakcie backoffu czeka do końca backoffu** (do 10 s, bufor przepada). Dodaj `self._stop_requested = asyncio.Event()` w `__init__`, `self._stop_requested.set()` w `stop()`, a w `_run` zamiast `await asyncio.sleep(delay)`:
```python
            if self._closing:
                await asyncio.sleep(delay)
            else:
                with suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self._stop_requested.wait(), delay)
```

6. **Nadawca zdejmuje fragment z `_pending` po `await ws.send`** — `_trim_buffer` może w tym czasie zdjąć ten sam fragment i `popleft()` usunie następny (utrata bez `SttGap`, przesunięcie czasów). Poprawka w `_sender`:
```python
                chunk = self._pending.popleft()
                if self._offset is None:
                    self._offset = chunk.t_start
                self._inflight.append(chunk)
                await ws.send(chunk.pcm)
```

7. **`_note_dropped` skleja rozłączne przedziały** (jeden `SttGap` mógłby objąć poprawnie przetranskrybowane audio). Na początku `_note_dropped`:
```python
        if self._dropped is not None and t_start > self._dropped[1] + 1e-6:
            self._flush_dropped()  # nieciągły epizod - nie scalać
```
W Task 14 sprawdzić, czy Soniox przesuwa `final_audio_proc_ms` w ciszy.

8. **`stop()` czeka na `_finished`, a nie na zadanie** — wyjątek z `on_event` poza `try` w `_run` zabija zadanie bez `_finished`, `stop()` czeka pełny limit, potem rzuca wyjątek dalej (Session nie domknie plików). Poprawka: w `stop()` `done, _ = await asyncio.wait({self._task}, timeout=timeout)`; pusty `done` → ścieżka limitu czasu (jak dotąd); w `finally` przy `await self._task` łap też `Exception` z `log.exception(...)`. Jeśli `_finished` przestanie być potrzebne — usuń je.

9. **Testy:** w `test_invalid_key_is_fatal_and_not_retried` dodaj `await asyncio.sleep(0.1)` przed `stop()` (inaczej może przejść mimo ponawiania). Dopisz testy: ponawianie po błędzie JSON 503 ze wzrostem backoffu (pkt 2); HTTP 401 przy handshake (`InvalidStatus`) → błąd krytyczny; ścieżka limitu czasu w `stop()` wysyłająca `SttGap`; `SttGap` wysyłany po ponownym połączeniu (bez ręcznego `_flush_dropped`); przypadek z pkt 1.

10. **Dokumentacja i Task 14:** w docstringu `Transcriber.send_audio` (`stt/base.py`) dopisz, że metodę wolno wołać tylko z wątku pętli zdarzeń. Dodaj w `SonioxTranscriber` właściwość `buffered_seconds` (suma długości `_inflight` + `_pending`). W Task 14 (`scripts/test_soniox_plik.py`) przy `--szybko` zamiast `sleep(0)` dawkuj według bufora: `while transcriber.buffered_seconds > 10: await asyncio.sleep(0.05)` — inaczej plik > 30 s przepełni lokalny bufor i test pokaże `SttGap` zamiast zachowania Soniox.

Po wdrożeniu: przegląd Opus samej poprawki F, potem zadania 6–7.

### Poprawka G — po przeglądzie poprawki F i zadań 6–7 (zmienia Task 10, 14)

Przegląd Opus (2026-12-04): **ZATWIERDZONE Z UWAGAMI**. Już wdrożone (kod z przeglądu, sprawdzony na kopii):
- 6fb2274 — `self._attempt = 0` dopiero po zwykłej odpowiedzi (nie po `finished`); testy: offset liczony od pierwszego ponownie wysłanego fragmentu, `SttGap` dopiero po odzyskaniu połączenia;
- 497bb27 — atrapa przy Stop finalizuje rozpoczęte zdanie (jak Soniox) i nie przepuszcza wyjątku z `stop()`;
- 9bf28cb — `open_utterances()` nie nadaje numerów mówcom na stałe (numeracja w pliku nie zależy od odświeżania UI).

Do zrobienia:

1. **Task 10 — wyjątek z obsługi zdarzenia nie może trafić do transkrypcji.** Wyjątek rzucony w `on_event` (np. `OSError` z `SessionWriter` przy pełnym dysku) wraca do `SonioxTranscriber._receiver` i jest traktowany jak zerwanie połączenia: pętla ponownych połączeń, wpisy nie trafiają do pliku, brak komunikatu. W `session.py` zastąp `_on_stt` przez:
```python
    def _on_stt(self, channel: Channel, event: SttEvent) -> None:
        try:
            if isinstance(event, SttStatus):
                self.statuses[channel] = event
                self._on_status()
                return
            self.transcript.apply(channel, event)
        except Exception as e:
            log.exception("Błąd obsługi zdarzenia transkrypcji (%s)", channel)
            self.statuses[channel] = SttStatus("error", f"Błąd zapisu lub wyświetlania: {e}")
            self._on_status()
```
Test w `tests/test_session.py`: subskrybent transkryptu (lub zapis) rzucający `OSError` → `_on_stt` nie rzuca, `session.statuses[kanał].state == "error"`.

2. **Task 14 — dodatkowe obserwacje na prawdziwym Soniox** (zapisz wyniki w raporcie z zadania):
   - plik WAV z ≥ 5 s ciszy na końcu, kanał rozmówców bez wykrywania końca wypowiedzi: czy ostatnie tokeny stają się ostateczne (inaczej `finalize_stale` ich nie zamknie, bo czeka na brak tekstu wstępnego);
   - czy `final_audio_proc_ms` przesuwa się w ciszy (poprawka F pkt 7 — inaczej bufor 30 s rośnie w długiej ciszy);
   - czy przy diaryzacji każdy token ma `speaker` (token bez mówcy rozbiłby wypowiedź na „Rozmówca 1 / Rozmówca / Rozmówca 1”).

### Poprawka H — po przeglądzie zadań 8–10 i decyzji o folderze zapisu (zmienia Task 9, 13; spec 3.5)

Przegląd Opus zadań 8–10 (2026-12-04): **DO POPRAWY** → poprawki z przeglądu już wdrożone (4f14caa `session.py`: pętla sesji i Stop odporne na błędy zapisu; fd2af94 `writer.py`: atomowy zapis z ponawianiem na Windows; e067495 `config.py`: odporny odczyt i atomowy zapis). Kod w repo jest źródłem prawdy dla tych plików.

Decyzja użytkownika (2026-12-04): transkrypty **nie** w Dokumentach (u użytkownika Dokumenty są w OneDrive → synchronizacja do chmury, sprzeczna z „dane tylko w UE”), tylko **w katalogu aplikacji**, z możliwością zmiany w Ustawieniach (pole „Folder zapisu” już jest w `SettingsDialog`). Obawa o brak miejsca po długiej rozmowie: aplikacja nie zapisuje audio, tylko tekst (~0,5 MB na godzinę), zapisywany przyrostowo w trakcie rozmowy — kompresja nic nie da; zamiast niej sprawdzenie wolnego miejsca przy Start.

1. **Task 9 — domyślny folder w katalogu aplikacji.** W `src/wsparcie_rozmowa/config.py`:
```python
import sys
...
def app_dir() -> Path:
    """Katalog aplikacji: folder pliku .exe po spakowaniu, katalog projektu przy uruchomieniu ze źródeł."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").exists():
            return parent
    return here.parents[2]


def default_output_dir() -> Path:
    return app_dir() / "Rozmowy"
```
Usuń nieużywany import `user_documents_dir`; komentarz pola `output_dir` → `# pusty = domyślny folder Rozmowy w katalogu aplikacji`. W `.gitignore` dopisz sekcję `# Transkrypty rozmów (dane osobowe)` z linią `Rozmowy/`. Testy w `tests/test_config.py`: `default_output_dir() == app_dir() / "Rozmowy"`, `(app_dir() / "pyproject.toml").exists()` (uruchomienie ze źródeł), `Settings().output_path == default_output_dir()`.

2. **Sprawdzenie wolnego miejsca.** W `src/wsparcie_rozmowa/storage/writer.py`:
```python
import shutil
...
MIN_FREE_MB = 100


def free_space_mb(path: Path) -> float:
    """Wolne miejsce (MB) na dysku folderu lub jego najbliższego istniejącego rodzica."""
    p = path
    while not p.exists() and p.parent != p:
        p = p.parent
    return shutil.disk_usage(p).free / 1_000_000
```
Test w `tests/test_writer.py`: `free_space_mb(tmp_path / "nie" / "ma") > 0`.
W Task 13, `OverlayWindow._start`: po potwierdzeniu słuchawek, przed utworzeniem sesji:
```python
        free = free_space_mb(self._settings.output_path)
        if free < MIN_FREE_MB and not await self._confirm_low_space(free):
            return
```
`_confirm_low_space(free) -> bool` jak `_confirm_headphones` (QMessageBox z ikoną Warning, Ok/Cancel, przez `run_dialog`), tekst: `f"Na dysku folderu zapisu zostało tylko {free:.0f} MB. Transkrypt zajmuje ok. 0,5 MB na godzinę, ale przy pełnym dysku zapis się zatrzyma. Rozpocząć mimo to?"`.

3. **Task 13 — `_stop` nie może się wysypać na błędzie zapisu.** Po poprawce 4f14caa `session.stop()` rzuca już tylko błąd końcowego zamknięcia plików. W `_stop`:
```python
        error: Exception | None = None
        try:
            await session.stop()
        except Exception as e:
            log.exception("Błąd kończenia sesji")
            error = e
        finally:
            ...  # bez zmian
        self._render(session)
        if error is None:
            self.status_label.setText("Sesja zakończona. Transkrypt zapisany.")
        else:
            self.status_label.setText(
                f"<span style='color:{ERR_COLOR}'>Sesja zakończona, ale zapis się nie powiódł: {html.escape(str(error))}</span>")
```
(`log = logging.getLogger(__name__)` w `overlay.py`, jeśli go nie ma.)

4. **Task 13 — `_fatal_error` z właściwą podpowiedzią** (nie zawsze „sprawdź klucz”):
```python
    async def _fatal_error(self, message: str) -> None:
        await self._stop()
        if message.startswith("Błąd zapisu"):
            hint = "Sprawdź wolne miejsce i dostęp do folderu zapisu (Ustawienia)."
        elif message.startswith("Soniox 40"):
            hint = "Sprawdź klucz API Soniox oraz dostęp projektu do regionu UE."
        else:
            hint = "Szczegóły w pliku logu aplikacji."
        await show_message(self, "Transkrypcja zatrzymana", f"Wystąpił błąd:\n{message}\n\n{hint}", QMessageBox.Icon.Warning)
```

5. **Task 13 — testy nie mogą dotykać prawdziwego systemu.** `SettingsDialog` woła `get_soniox_key()`, a `_start` woła `save_settings()` bez ścieżki. Dodaj `tests/conftest.py` z fixturą `autouse=True`, która: ustawia keyring w pamięci (jak fixture w `tests/test_config.py` — przenieś ją do conftest i usuń duplikat), przekierowuje `config_path` i `default_output_dir` do `tmp_path` (patchuj tam, gdzie nazwa jest używana — także moduły, które zrobiły `from ..config import ...`). Testy z `test_config.py` sprawdzające `app_dir()`/`default_output_dir()` (pkt 1) muszą widzieć prawdziwe funkcje — daj im możliwość wyłączenia przekierowania (np. marker lub osobna fixture).

6. **Do zrobienia w Task 11 z użytkownikiem:** przy ręcznym teście sprawdzić wyciszony mikrofon (czy nie powoduje restartu przechwytu co 2 s) i czy restart PortAudio nie przycina okna.

### Poprawka I — stan na koniec 2026-12-04 i następne kroki

**Zrobione (gałąź `feature/rdzen`, 106 testów przechodzi):** zadania 1–13 wraz z poprawkami A–H. Przeglądy Opus zatwierdzone: zadania 1–12 (poprawki z przeglądów wdrożone: m.in. 4f14caa, fd2af94, e067495 dla 8–10 oraz łatka przechwytu audio dla 11–12). Zadanie 13 (c8d4290, cdbf5ca, 52c2482, 377ba1e) — **przegląd Opus przerwany, do powtórzenia**.

**Ręczny test audio (Task 11 Step 3) z użytkownikiem — wynik:** Jabra Link 390 (mikrofon i „Głośniki … [Loopback]”), polskie znaki poprawne, `Przechwyt sprawny: True`, oba pliki po 10,0 s, odsłuch bez zniekształceń. Start przechwytu 250 ms, stop 24 ms.

Do zrobienia (w tej kolejności):

1. **Przegląd Opus zadania 13** (zakres jak wyżej). Uwzględnić propozycje z przeglądu 11–12: (a) w `OverlayWindow._start` zamienić krotkę `(CaptureError, OSError, RuntimeError)` na `except Exception` (inaczej np. `ValueError` zostawia martwą sesję); (b) w `_render` pomijać odświeżenie, gdy `view.textCursor().hasSelection()` (`setHtml` co 200 ms kasuje zaznaczenie — nie da się skopiować tekstu w trakcie rozmowy). Sprawdzić też `QFileDialog.getExistingDirectory` wołane synchronicznie wewnątrz dialogu otwartego przez `run_dialog` (qasync).

2. **Rzadsze ponawianie restartu przechwytu** (pomiar: start PortAudio 250 ms > próg 150 ms — przy braku urządzenia restart co ~1 s przycinałby okno). W `Session`: po nieudanym restarcie kolejne próby po 1 → 2 → 5 s (dalej co 5 s); licznik zerowany po udanym restarcie i przy ręcznym „↻” (`restart_capture` wywołane z UI próbuje od razu). Log „Przechwyt audio niesprawny” tylko przy zmianie stanu (nie co próbę). Testy z atrapą przechwytu i sztucznym zegarem.

3. **Ręcznie z użytkownikiem:** (a) wyciszony mikrofon w Windows/na słuchawkach → `sprawdz_audio.py` daje `True` i 10 s ciszy w `mic.wav`; w aplikacji brak powtarzanego „Przechwyt audio niesprawny”; (b) tryb demo — lista z Task 13 Step 8 + „Wybierz…” w Ustawieniach bez zawieszenia, folder w `Rozmowy\`; (c) odłączenie/podłączenie słuchawek w trakcie sesji i „↻”.

4. Przegląd końcowy całości (Opus), potem Task 14 (konto Soniox w regionie UE — użytkownik; uwzględnić F pkt 7 i 10, G pkt 2) i Task 15 (test w Teams; w Teams/Meet głośnik i mikrofon = urządzenia domyślne Windows, także „domyślne komunikacyjne”; sprawdzić log „Opóźnienie osi audio przy Stop”).
