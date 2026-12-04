import json
import logging
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import keyring
from keyring.errors import KeyringError
from platformdirs import user_config_dir, user_log_dir

log = logging.getLogger(__name__)

APP_NAME = "Wsparcie_rozmowa"
KEYRING_SERVICE = "wsparcie_rozmowa"
SONIOX_KEY_NAME = "soniox_api_key"


def config_path() -> Path:
    return Path(user_config_dir(APP_NAME, appauthor=False, roaming=True)) / "config.json"


def log_dir() -> Path:
    return Path(user_log_dir(APP_NAME, appauthor=False))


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


@dataclass
class Settings:
    language: str = "pl"
    output_dir: str = ""          # pusty = domyślny folder Rozmowy w katalogu aplikacji
    window_geometry: str = ""     # base64 z QWidget.saveGeometry()
    headphones_reminder: bool = True

    @property
    def output_path(self) -> Path:
        return Path(self.output_dir) if self.output_dir else default_output_dir()


def load_settings(path: Path | None = None) -> Settings:
    path = path or config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))  # -sig: plik zapisany w Notatniku z BOM
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError) as e:  # ValueError obejmuje JSONDecodeError i UnicodeDecodeError
        log.warning("Nieczytelny plik ustawień (%s) - używam domyślnych", type(e).__name__)
        return Settings()
    if not isinstance(data, dict):
        log.warning("Plik ustawień nie zawiera obiektu JSON - używam domyślnych")
        return Settings()
    defaults = Settings()
    known = {
        k: v for k, v in data.items()
        if k in Settings.__dataclass_fields__ and type(v) is type(getattr(defaults, k))
    }
    return Settings(**known)


def save_settings(settings: Settings, path: Path | None = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")  # awaria w trakcie zapisu nie zostawi uciętego pliku
    tmp.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def get_soniox_key() -> str | None:
    try:
        return keyring.get_password(KEYRING_SERVICE, SONIOX_KEY_NAME)
    except KeyringError:
        log.exception("Nie udało się odczytać klucza z Menedżera poświadczeń")
        return None


def set_soniox_key(key: str) -> None:
    keyring.set_password(KEYRING_SERVICE, SONIOX_KEY_NAME, key.strip())
