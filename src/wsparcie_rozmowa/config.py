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
