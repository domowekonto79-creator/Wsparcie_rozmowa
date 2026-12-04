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
from ..storage.writer import MIN_FREE_MB, fmt_time, free_space_mb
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
        free = free_space_mb(self._settings.output_path)
        if free < MIN_FREE_MB and not await self._confirm_low_space(free):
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
        error: Exception | None = None
        try:
            await session.stop()
        except Exception as e:
            log.exception("Błąd kończenia sesji")
            error = e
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
        if error is None:
            self.status_label.setText("Sesja zakończona. Transkrypt zapisany.")
        else:
            self.status_label.setText(
                f"<span style='color:{ERR_COLOR}'>Sesja zakończona, ale zapis się nie powiódł: {html.escape(str(error))}</span>")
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

    async def _confirm_low_space(self, free: float) -> bool:
        box = QMessageBox(
            QMessageBox.Icon.Warning, "Mało miejsca na dysku",
            f"Na dysku folderu zapisu zostało tylko {free:.0f} MB. Transkrypt zajmuje ok. 0,5 MB na godzinę, "
            "ale przy pełnym dysku zapis się zatrzyma. Rozpocząć mimo to?",
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel, self,
        )
        await run_dialog(box)
        return box.clickedButton() == box.button(QMessageBox.StandardButton.Ok)

    async def _fatal_error(self, message: str) -> None:
        await self._stop()
        if message.startswith("Błąd zapisu"):
            hint = "Sprawdź wolne miejsce i dostęp do folderu zapisu (Ustawienia)."
        elif message.startswith("Soniox 40"):
            hint = "Sprawdź klucz API Soniox oraz dostęp projektu do regionu UE."
        else:
            hint = "Szczegóły w pliku logu aplikacji."
        await show_message(self, "Transkrypcja zatrzymana", f"Wystąpił błąd:\n{message}\n\n{hint}", QMessageBox.Icon.Warning)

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
