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
