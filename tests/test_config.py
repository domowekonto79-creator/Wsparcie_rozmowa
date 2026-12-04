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
