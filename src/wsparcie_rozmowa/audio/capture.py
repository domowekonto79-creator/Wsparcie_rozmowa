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
        """Rzuca wyłącznie CaptureError; po błędzie PortAudio jest zamknięte (inaczej restart
        nie odświeżyłby listy urządzeń - PortAudio skanuje je tylko przy pierwszej inicjalizacji)."""
        try:
            self._pa = pyaudio.PyAudio()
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
        except Exception as e:  # OSError z PortAudio, ale też ValueError/KeyError z PyAudioWPatch
            self.stop()
            raise CaptureError(f"Nie udało się uruchomić przechwytu audio: {e}") from e
        log.info("Przechwyt: mikrofon=%s, wyjście=%s", self.mic_name, self.loopback_name)

    def stop(self) -> None:
        """Nie rzuca wyjątków: restart() musi zawsze dojść do start()."""
        streams, self._streams = self._streams, []
        for stream in streams:
            try:
                stream.stop_stream()
            except Exception:
                log.warning("Błąd zatrzymywania strumienia audio", exc_info=True)
            try:
                stream.close()
            except Exception:
                log.warning("Błąd zamykania strumienia audio", exc_info=True)
        pa, self._pa = self._pa, None
        if pa is not None:
            try:
                pa.terminate()  # zamyka też strumienie otwarte w połowie nieudanego start()
            except Exception:
                log.warning("Błąd zamykania PortAudio", exc_info=True)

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
        status_logged = False

        def callback(in_data, frame_count, time_info, status):
            nonlocal status_logged
            if is_mic:
                self._last_mic = time.monotonic()
            if status and not status_logged:  # np. paInputOverflow - diagnostyka trzasków, raz na strumień
                status_logged = True
                log.warning("Przechwyt %s: flagi PortAudio %#x", info["name"], status)
            try:
                on_pcm(mixer.process(in_data))
            except Exception:
                log.exception("Błąd przetwarzania audio")
            return (None, pyaudio.paContinue)

        try:
            return self._pa.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=rate,
                input=True,
                input_device_index=int(info["index"]),
                frames_per_buffer=rate // 10,
                stream_callback=callback,
            )
        except OSError as e:
            raise CaptureError(f"Nie udało się otworzyć urządzenia „{info['name']}”: {e}") from e
