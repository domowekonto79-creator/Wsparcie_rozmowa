import asyncio
import functools
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Protocol

from . import __version__
from .audio.convert import rms_level
from .audio.pacer import Pacer
from .audio.types import CaptureError
from .stt.base import Channel, SttEvent, SttStatus, Transcriber, TranscriberFactory
from .storage.writer import SessionWriter, create_session_dir
from .transcript.model import Entry, Transcript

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
        self.transcript.subscribe(on_finalized=self._save_entry, on_changed=self._on_changed)
        try:
            for ch in CHANNELS:
                transcriber = self._transcriber_factory(
                    ch, self._language, ch == "loopback", functools.partial(self._on_stt, ch))
                self._transcribers[ch] = transcriber
                self._pacers[ch] = Pacer(transcriber.send_audio)
            for transcriber in self._transcribers.values():
                await transcriber.start()
            self._t0 = self._clock()
            self._capture = self._capture_factory(self._from_thread(loop, "mic"), self._from_thread(loop, "loopback"))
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
        except Exception as e:  # np. OSError z PortAudio - wołane z pętli sesji, nie może jej zabić
            self.capture_message = f"Nieoczekiwany błąd audio: {e}"
            log.exception("Restart przechwytu nieudany")
        self._on_status()

    async def _shutdown(self) -> None:
        """Sprząta zawsze do końca: błąd jednego kroku nie może pominąć zamknięcia plików."""
        self._stopping = True
        if self._ticker is not None:
            self._ticker.cancel()
            try:
                await self._ticker
            except asyncio.CancelledError:
                pass
            except Exception:
                log.exception("Pętla sesji zakończyła się wyjątkiem")
        if self._capture is not None:
            try:
                self._capture.stop()
            except Exception:
                log.exception("Błąd zatrzymywania przechwytu audio")
        duration = self.elapsed()
        if self._pacers:  # diagnostyka do testu akceptacyjnego: rozjazd osi kanałów względem zegara sesji
            log.info("Opóźnienie osi audio przy Stop: %s",
                     ", ".join(f"{ch}={duration - p.position:.2f} s" for ch, p in self._pacers.items()))
        results = await asyncio.gather(*(t.stop() for t in self._transcribers.values()), return_exceptions=True)
        for ch, result in zip(self._transcribers, results):
            if isinstance(result, BaseException):
                log.error("Błąd zatrzymywania transkrypcji (%s)", ch, exc_info=result)
        try:
            self.transcript.finalize_all()
        except Exception:
            log.exception("Błąd domykania wypowiedzi")
        if self._writer is not None:
            self._writer.close(duration)  # ostatni krok - błąd może wyjść do wywołującego

    def _from_thread(self, loop: asyncio.AbstractEventLoop, channel: Channel) -> Callable[[bytes], None]:
        """Wywołanie zwrotne dla wątku PortAudio: przekazuje PCM do pętli zdarzeń."""
        def deliver(pcm: bytes) -> None:
            try:
                loop.call_soon_threadsafe(self._on_pcm, channel, pcm)
            except RuntimeError:  # pętla już zamknięta (koniec aplikacji) - dane nie mają dokąd trafić
                pass
        return deliver

    def _save_entry(self, entry: Entry) -> None:
        """Zapis wpisu; błąd dysku nie może wyjść do Transcript (zostawiłby go w połowie zmiany)."""
        assert self._writer is not None
        try:
            self._writer.add(entry)
        except Exception as e:
            log.exception("Błąd zapisu transkryptu")
            self._report_error(entry.channel, f"Błąd zapisu transkryptu: {e}")

    def _report_error(self, channel: Channel, message: str) -> None:
        self.statuses[channel] = SttStatus("error", message)
        try:
            self._on_status()
        except Exception:
            log.exception("Błąd obsługi zmiany statusu")

    def _on_pcm(self, channel: Channel, pcm: bytes) -> None:
        if self._stopping:
            return
        self.levels[channel] = rms_level(pcm)
        self._last_pcm[channel] = self.elapsed()
        self._pacers[channel].push(pcm)

    def _on_stt(self, channel: Channel, event: SttEvent) -> None:
        try:
            if isinstance(event, SttStatus):
                self.statuses[channel] = event
                self._on_status()
                return
            self.transcript.apply(channel, event)
        except Exception as e:
            log.exception("Błąd obsługi zdarzenia transkrypcji (%s)", channel)
            self._report_error(channel, f"Błąd zapisu lub wyświetlania: {e}")

    async def _tick_loop(self) -> None:
        """Pętla nie może zginąć po cichu: dosypuje ciszę, domyka wypowiedzi, pilnuje przechwytu."""
        ticks = 0
        failing = False
        while True:
            await asyncio.sleep(self.TICK)
            ticks += 1
            try:
                self._tick(ticks)
                failing = False
            except Exception:
                if not failing:  # nie zalewać logu co 100 ms
                    log.exception("Błąd w pętli sesji")
                failing = True

    def _tick(self, ticks: int) -> None:
        now = self.elapsed()
        for ch in CHANNELS:
            self._pacers[ch].tick(now)
            if now - self._last_pcm[ch] > self.LEVEL_HOLD:
                self.levels[ch] = 0.0
        self.transcript.finalize_stale(now)
        if ticks % self.HEALTH_EVERY == 0 and self._capture is not None and not self._capture.healthy():
            log.warning("Przechwyt audio niesprawny - restart urządzeń")
            self.restart_capture()
