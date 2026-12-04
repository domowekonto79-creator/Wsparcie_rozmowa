"""Wspólne fixtury: testy nie mogą dotykać prawdziwego Menedżera poświadczeń, %APPDATA% ani folderu Rozmowy."""
import sys

import keyring
import pytest
from keyring.backend import KeyringBackend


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


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "real_paths: test widzi prawdziwe config_path()/default_output_dir() (bez przekierowania do tmp_path)")


@pytest.fixture(autouse=True)
def memory_keyring():
    previous = keyring.get_keyring()
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    yield backend
    keyring.set_keyring(previous)


@pytest.fixture(autouse=True)
def isolated_paths(request, tmp_path_factory, monkeypatch):
    if request.node.get_closest_marker("real_paths"):
        return
    from wsparcie_rozmowa import config
    import wsparcie_rozmowa.ui.settings  # noqa: F401  (te moduły robią from ..config import ...)
    import wsparcie_rozmowa.ui.overlay  # noqa: F401

    base = tmp_path_factory.mktemp("appdata")
    config_file = base / "config" / "config.json"
    output_dir = base / "Rozmowy"
    real_config_path, real_output_dir = config.config_path, config.default_output_dir
    # podmieniamy wszędzie, gdzie nazwa została zaimportowana (także w modułach testów)
    for module in list(sys.modules.values()):
        if getattr(module, "config_path", None) is real_config_path:
            monkeypatch.setattr(module, "config_path", lambda: config_file)
        if getattr(module, "default_output_dir", None) is real_output_dir:
            monkeypatch.setattr(module, "default_output_dir", lambda: output_dir)
