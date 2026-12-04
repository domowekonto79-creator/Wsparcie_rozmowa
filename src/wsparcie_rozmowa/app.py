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
            return SonioxTranscriber(key, language, diarization, on_event, endpoint_detection=not diarization)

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
