import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from wsparcie_rozmowa.config import Settings  # noqa: E402
from wsparcie_rozmowa.ui.overlay import OverlayWindow  # noqa: E402


def test_overlay_constructs(tmp_path):
    app = QApplication.instance() or QApplication([])
    w = OverlayWindow(Settings(language="en", output_dir=str(tmp_path)), session_factory=lambda *a: None, key_required=False)
    assert w.start_btn.text() == "Start"
    assert w.lang_combo.currentData() == "en"
    assert not w.refresh_btn.isEnabled()
    assert str(tmp_path) in w.footer.text()
    w.deleteLater()
    app.processEvents()
