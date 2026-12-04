import asyncio
import logging
from collections import deque
from contextlib import suppress

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus

from ..audio.types import BYTES_PER_SAMPLE, SAMPLE_RATE, AudioChunk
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
        endpoint_detection: bool = True,
        url: str = EU_URL,
        backoff: tuple[float, ...] = (1, 2, 4, 8, 10),
    ) -> None:
        self._api_key = api_key
        self._language = language
        self._diarization = diarization
        self._on_event = on_event
        self._endpoint_detection = endpoint_detection
        self._url = url
        self._backoff = backoff
        self._pending: deque[AudioChunk] = deque()
        self._inflight: deque[AudioChunk] = deque()
        self._dropped: tuple[float, float] | None = None
        self._offset: float | None = None
        self._attempt = 0
        self._closing = False
        self._wakeup = asyncio.Event()
        self._stop_requested = asyncio.Event()
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="soniox")

    def send_audio(self, chunk: AudioChunk) -> None:
        if self._closing:
            return
        self._pending.append(chunk)
        self._trim_buffer()
        self._wakeup.set()

    @property
    def buffered_seconds(self) -> float:
        """Długość audio w buforze (wysłane-niesfinalizowane + niewysłane)."""
        return sum(c.duration for c in self._inflight) + sum(c.duration for c in self._pending)

    async def stop(self, timeout: float = 10.0) -> None:
        self._closing = True
        self._stop_requested.set()
        self._wakeup.set()
        if self._task is None:
            return
        try:
            done, _ = await asyncio.wait({self._task}, timeout=timeout)
            if not done:
                log.warning("Soniox nie zakończył strumienia w %.0f s", timeout)
                lost = list(self._inflight) + list(self._pending)
                if lost:
                    self._note_dropped(lost[0].t_start, lost[-1].t_end)
                self._flush_dropped()
        finally:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            except Exception:
                log.exception("Soniox: zadanie zakończyło się wyjątkiem")
            self._on_event(SttStatus("stopped"))

    # --- bufor ---------------------------------------------------------

    def _trim_buffer(self) -> None:
        total = sum(c.duration for c in self._inflight) + sum(c.duration for c in self._pending)
        while total > self.BUFFER_SECONDS + 1e-9:
            queue = self._inflight if self._inflight else self._pending
            c = queue.popleft()
            total -= c.duration
            self._note_dropped(c.t_start, c.t_end)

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

    def _note_dropped(self, t_start: float, t_end: float) -> None:
        if self._dropped is not None and t_start > self._dropped[1] + 1e-6:
            self._flush_dropped()  # nieciągły epizod - nie scalać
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
                return
            except InvalidStatus as e:
                code = e.response.status_code
                if code in FATAL_ERROR_CODES:
                    self._on_event(SttStatus("error", f"Soniox {code}: odmowa połączenia"))
                    return
                log.warning("Soniox: odrzucone połączenie (%s)", code)
            except (OSError, ConnectionClosed, InvalidHandshake, RetryableSttError, asyncio.TimeoutError) as e:
                log.warning("Soniox: połączenie przerwane: %s", e)
            except Exception as e:
                log.exception("Soniox: nieoczekiwany błąd")
                self._on_event(SttStatus("error", f"Nieoczekiwany błąd transkrypcji: {e}"))
                return
            if self._closing and not self._pending and not self._inflight:
                return
            delay = self._backoff[min(self._attempt, len(self._backoff) - 1)]
            self._attempt += 1
            self._on_event(SttUpdate())  # czyści tekst wstępny w UI
            if self._closing:
                await asyncio.sleep(delay)
            else:
                with suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self._stop_requested.wait(), delay)

    async def _session(self) -> None:
        headers = {"Authorization": f"Bearer {self._api_key}"}
        async with connect(self._url, additional_headers=headers, open_timeout=10,
                           ping_interval=5, ping_timeout=10, close_timeout=2) as ws:
            await ws.send(build_config(self._language, self._diarization, self._endpoint_detection))
            self._pending.extendleft(reversed(self._inflight))
            self._inflight.clear()
            self._offset = None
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
                chunk = self._pending.popleft()
                if self._offset is None:
                    self._offset = chunk.t_start
                self._inflight.append(chunk)
                await ws.send(chunk.pcm)
            if self._closing:
                await ws.send("")  # koniec strumienia
                return
            self._wakeup.clear()
            await self._wakeup.wait()

    async def _receiver(self, ws: ClientConnection) -> None:
        async for raw in ws:
            if isinstance(raw, bytes):
                continue
            try:
                resp = parse_response(raw, self._offset or 0.0)
            except (ValueError, AttributeError, TypeError):
                log.warning("Soniox: pominięto niezrozumiałą odpowiedź")
                continue
            if resp.error_code is not None:
                message = f"Soniox {resp.error_code}: {resp.error_message}"
                if resp.error_code in FATAL_ERROR_CODES:
                    raise FatalSttError(message)
                raise RetryableSttError(message)
            if resp.final_audio_s is not None and self._offset is not None:
                self._release_finalized(self._offset + resp.final_audio_s)
            self._on_event(resp.update)
            if resp.finished:
                if not self._closing:
                    raise RetryableSttError("Soniox zakończył strumień bez żądania")
                self._inflight.clear()
                return
            self._attempt = 0  # serwer przyjął strumień
        raise RetryableSttError("Połączenie zamknięte przez serwer")
