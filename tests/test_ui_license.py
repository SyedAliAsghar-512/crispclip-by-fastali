"""The window blocks exports after the free trial and allows them with a key."""

import os
from datetime import date

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from crispclip.licensing import keys  # noqa: E402
from crispclip.licensing.manager import LicenseManager  # noqa: E402
from crispclip.licensing.store import Store  # noqa: E402
from test_licensing import pub_b64  # noqa: E402

MACHINE = "AB12-CD34-EF56-7890"


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_export_gate(qapp, tmp_path, monkeypatch):
    from crispclip.ui.main_window import MainWindow
    private = Ed25519PrivateKey.generate()
    win = MainWindow(check_updates_on_start=False)
    win.license = LicenseManager(pub_b64(private), store=Store(MACHINE, paths=[str(tmp_path / "s" / "l.dat")],
                                                              use_registry=False), machine_id=MACHINE)
    opened = []
    monkeypatch.setattr(win, "open_license", lambda start=None: opened.append(start))

    assert win._license_allows_export() and not opened
    for _ in range(3):
        win.license.record_export()
    win._refresh_license_ui()
    assert win.license_button.text() == "Buy License"
    assert "Free trial used" in win.license_label.text()
    assert not win._license_allows_export() and opened == [None]

    key, _ = keys.make_key(private, MACHINE, "lifetime", date(2027, 1, 1), None)
    win.license.activate(key)
    win._refresh_license_ui()
    assert win._license_allows_export()
    assert win.license_button.text() == "License" and win.license_label.text() == "Lifetime license"
    win.close()
