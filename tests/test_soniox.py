import asyncio
import json
from contextlib import asynccontextmanager, suppress
from http import HTTPStatus

import pytest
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
        await asyncio.sleep(0.1)  # gdyby błąd był ponawiany, drugie połączenie zdążyłoby powstać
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


async def test_handshake_drop_is_retried_not_fatal():
    attempts = []

    async def on_conn(reader, writer):
        attempts.append(1)
        writer.close()

    srv = await asyncio.start_server(on_conn, "127.0.0.1", 0)
    port = srv.sockets[0].getsockname()[1]
    events = []
    try:
        t = SonioxTranscriber("k", "pl", False, events.append, url=f"ws://127.0.0.1:{port}", backoff=(0.01,))
        await t.start()
        await wait_for(lambda: len(attempts) >= 2)
        await t.stop(timeout=1)
    finally:
        srv.close()
        await srv.wait_closed()
    assert not any(isinstance(e, SttStatus) and e.state == "error" for e in events)


async def test_backoff_grows_after_json_error_on_connected_stream():
    times = []

    async def error_503(server, idx, ws):
        times.append(asyncio.get_running_loop().time())
        await ws.send(json.dumps({"tokens": [], "error_code": 503, "error_type": "unavailable", "error_message": "busy"}))
        await ws.close()

    server = FakeSoniox([error_503] * 4)
    events = []
    async with running(server) as url:
        t = SonioxTranscriber("k", "pl", False, events.append, url=url, backoff=(0.2, 0.4, 0.8))
        await t.start()
        await wait_for(lambda: len(times) >= 3, timeout=5)
        await t.stop(timeout=1)
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert gaps[1] > gaps[0] + 0.1
    assert not any(isinstance(e, SttStatus) and e.state == "error" for e in events)


async def test_unexpected_finished_triggers_reconnect():
    async def finish_now(server, idx, ws):
        await ws.send(json.dumps({"tokens": [], "finished": True}))
        await ws.close()

    server = FakeSoniox([finish_now, echo_words])
    events = []
    async with running(server) as url:
        t = SonioxTranscriber("k", "pl", False, events.append, url=url, backoff=(0.01,))
        await t.start()
        t.send_audio(chunk(0))
        await wait_for(lambda: len(finals(events)) == 1)
        await t.stop(timeout=2)
    assert len(server.configs) == 2


async def test_stop_during_backoff_does_not_wait_for_it():
    server = FakeSoniox([swallow_then_drop, echo_words])
    events = []
    async with running(server) as url:
        t = SonioxTranscriber("k", "pl", False, events.append, url=url, backoff=(5.0,))
        await t.start()
        t.send_audio(chunk(0))
        t.send_audio(chunk(1))
        await wait_for(lambda: t._attempt >= 1)  # połączenie zerwane, trwa backoff
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        await t.stop(timeout=3)
        elapsed = loop.time() - t0
    assert elapsed < 1.5
    assert len(finals(events)) == 2
    assert not any(isinstance(e, SttGap) for e in events)


async def test_sender_does_not_lose_chunk_when_trimmed_during_send():
    gate = asyncio.Event()
    sent = []

    class SlowWs:
        async def send(self, data):
            sent.append(data)
            if len(sent) == 1:
                await gate.wait()

    t = SonioxTranscriber("k", "pl", False, lambda e: None, url="ws://127.0.0.1:9")
    t.BUFFER_SECONDS = 0.3
    for i in range(3):
        t.send_audio(chunk(i))
    task = asyncio.create_task(t._sender(SlowWs()))
    await wait_for(lambda: len(sent) == 1)
    t.send_audio(chunk(3))  # przepełnia bufor w trakcie wysyłania
    gate.set()
    await wait_for(lambda: len(sent) == 4 or not t._pending)
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
    # żaden fragment nie może zniknąć bez śladu: każdy jest w buforze albo w przedziale utraconym
    kept = {round(c.t_start, 2) for c in list(t._pending) + list(t._inflight)}
    lost_start, lost_end = t._dropped
    for i in range(4):
        start = round(i * 0.1, 2)
        assert start in kept or lost_start - 1e-9 <= start and start + 0.1 <= lost_end + 1e-9


def test_note_dropped_does_not_merge_disjoint_intervals():
    events = []
    t = SonioxTranscriber("k", "pl", False, events.append, url="ws://127.0.0.1:9")
    t._note_dropped(0.0, 0.1)
    t._note_dropped(0.1, 0.2)  # ciągły - scalany
    t._note_dropped(5.0, 5.1)  # nieciągły - osobny epizod
    t._flush_dropped()
    gaps = [e for e in events if isinstance(e, SttGap)]
    assert [(g.t_start, g.t_end) for g in gaps] == [(0.0, 0.2), (5.0, 5.1)]


async def test_stop_returns_quickly_when_task_died_from_callback_error():
    events = []

    def on_event(e):
        events.append(e)
        if e == SttStatus("connecting"):
            raise RuntimeError("błąd w callbacku")

    t = SonioxTranscriber("k", "pl", False, on_event, url="ws://127.0.0.1:9", backoff=(0.01,))
    await t.start()
    await wait_for(lambda: t._task.done())
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    await t.stop(timeout=5)  # nie może czekać do limitu ani rzucać wyjątku
    assert loop.time() - t0 < 1.0
    assert events[-1] == SttStatus("stopped")


async def test_http_401_on_handshake_is_fatal_and_not_retried():
    attempts = []

    def deny(connection, request):
        attempts.append(1)
        return connection.respond(HTTPStatus.UNAUTHORIZED, "brak dostępu\n")

    events = []
    async with serve(lambda ws: None, "127.0.0.1", 0, process_request=deny) as srv:
        port = list(srv.sockets)[0].getsockname()[1]
        t = SonioxTranscriber("bad", "pl", False, events.append, url=f"ws://127.0.0.1:{port}", backoff=(0.01,))
        await t.start()
        await wait_for(lambda: any(isinstance(e, SttStatus) and e.state == "error" for e in events))
        await asyncio.sleep(0.1)
        await t.stop(timeout=1)
    assert len(attempts) == 1
    err = next(e for e in events if isinstance(e, SttStatus) and e.state == "error")
    assert "401" in err.message


async def silent_sink(server, idx, ws):
    """Przyjmuje audio i nigdy nie odpowiada."""
    async for msg in ws:
        if isinstance(msg, bytes):
            server.audio_bytes[idx] += len(msg)


async def error_503_and_close(server, idx, ws):
    await ws.send(json.dumps({"tokens": [], "error_code": 503, "error_type": "unavailable", "error_message": "busy"}))
    await ws.close()


async def test_stop_timeout_reports_gap_for_unfinalized_audio():
    server = FakeSoniox([silent_sink])
    events = []
    async with running(server) as url:
        t = SonioxTranscriber("k", "pl", False, events.append, url=url)
        await t.start()
        t.send_audio(chunk(0))
        t.send_audio(chunk(1))
        await wait_for(lambda: server.audio_bytes and server.audio_bytes[0] == 2 * len(CHUNK))
        await t.stop(timeout=0.3)
    gaps = [e for e in events if isinstance(e, SttGap)]
    assert len(gaps) == 1
    assert gaps[0].t_start == pytest.approx(0.0) and gaps[0].t_end == pytest.approx(0.2)
    assert events[-1] == SttStatus("stopped")


async def test_gap_is_reported_after_reconnect():
    server = FakeSoniox([error_503_and_close, echo_words])
    events = []
    async with running(server) as url:
        t = SonioxTranscriber("k", "pl", False, events.append, url=url, backoff=(0.3,))
        t.BUFFER_SECONDS = 0.3
        await t.start()
        await wait_for(lambda: t._attempt >= 1)  # trwa backoff, brak połączenia
        for i in range(5):
            t.send_audio(chunk(i))
        await wait_for(lambda: any(isinstance(e, SttGap) for e in events))
        await wait_for(lambda: len(finals(events)) == 3)
        await t.stop(timeout=2)
    gaps = [e for e in events if isinstance(e, SttGap)]
    assert len(gaps) == 1
    assert gaps[0].t_start == pytest.approx(0.0) and gaps[0].t_end == pytest.approx(0.2)
    assert events.index(gaps[0]) > events.index(SttStatus("connected"))


def test_buffered_seconds_sums_inflight_and_pending():
    t = SonioxTranscriber("k", "pl", False, lambda e: None, url="ws://127.0.0.1:9")
    t._inflight.append(chunk(0))
    t._pending.extend([chunk(1), chunk(2)])
    assert t.buffered_seconds == pytest.approx(0.3)


async def finalize_first_then_drop(server, idx, ws):
    """Finalizuje pierwszy fragment, drugi przyjmuje bez odpowiedzi i zrywa połączenie."""
    async for msg in ws:
        if isinstance(msg, bytes):
            server.audio_bytes[idx] += len(msg)
            ms = server.audio_bytes[idx] // 32
            if ms == 100:
                await ws.send(json.dumps({
                    "tokens": [{"text": " słowo", "start_ms": 0, "end_ms": 100, "is_final": True}],
                    "final_audio_proc_ms": 100, "total_audio_proc_ms": 100,
                }))
            else:
                await ws.close(code=1011)
                return


async def test_reconnect_recomputes_offset_from_first_resent_chunk():
    server = FakeSoniox([finalize_first_then_drop, echo_words])
    events = []
    async with running(server) as url:
        t = SonioxTranscriber("k", "pl", False, events.append, url=url, backoff=(0.01,))
        await t.start()
        t.send_audio(chunk(0))
        await wait_for(lambda: len(finals(events)) == 1)
        t.send_audio(chunk(1))
        await wait_for(lambda: len(finals(events)) == 2)
        await t.stop(timeout=2)
    assert server.audio_bytes[1] == len(CHUNK)  # ponownie wysłany tylko niesfinalizowany fragment
    assert [round(tok.t_end, 2) for tok in finals(events)] == [0.1, 0.2]


async def test_gap_is_reported_after_reconnect_strict():
    server = FakeSoniox([error_503_and_close, echo_words])
    events = []
    async with running(server) as url:
        t = SonioxTranscriber("k", "pl", False, events.append, url=url, backoff=(0.3,))
        t.BUFFER_SECONDS = 0.3
        await t.start()
        await wait_for(lambda: t._attempt >= 1)
        for i in range(5):
            t.send_audio(chunk(i))
        await wait_for(lambda: any(isinstance(e, SttGap) for e in events))
        await wait_for(lambda: len(finals(events)) == 3)
        await t.stop(timeout=2)
    gaps = [e for e in events if isinstance(e, SttGap)]
    connected = [i for i, e in enumerate(events) if e == SttStatus("connected")]
    assert len(gaps) == 1 and len(connected) == 2
    assert events.index(gaps[0]) > connected[1]
