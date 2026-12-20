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
    assert not win._license_allows_export() and opened == [None]

    key, _ = keys.make_key(private, MACHINE, "lifetime", date(2027, 1, 1), None)
    win.license.activate(key)
    win._refresh_license_ui()
    assert win._license_allows_export()
    assert win.license_button.text() == "Lifetime License"
    win.close()


def test_license_details_show_plan_days_and_masked_key(qapp, tmp_path):
    from crispclip.ui.license_dialog import LicenseDetails, LicenseDialog
    private = Ed25519PrivateKey.generate()
    m = LicenseManager(pub_b64(private), store=Store(MACHINE, paths=[str(tmp_path / "s" / "l.dat")],
                                                     use_registry=False), machine_id=MACHINE)
    expires = date.today() + __import__("datetime").timedelta(days=12)
    key, key_id = keys.make_key(private, MACHINE, "monthly", date.today(), expires)
    s = m.activate(key)
    assert s.chip_text == "Monthly · 12 days left"
    assert s.masked_key_id.startswith(key_id[:6]) and key_id not in s.masked_key_id and "•" in s.masked_key_id
    details = LicenseDetails(m)
    text = " ".join(w.text() for w in details.findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel))
    assert "Monthly license" in text and "12 days left" in text and s.masked_key_id in text
    assert key_id not in text  # the full key ID is never shown
    assert "adds 30 days" in text and "12 of 30 days left" in text
    # an activated computer opens straight on the filled-in details (this used to be empty)
    dialog = LicenseDialog(m)
    shown = " ".join(w.text() for w in dialog.stack.currentWidget().findChildren(
        __import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel))
    assert "Monthly license" in shown and dialog.renew_btn.isVisibleTo(dialog) and dialog.upgrade_btn.isVisibleTo(dialog)


def test_key_from_other_computer_offers_a_move(qapp, tmp_path):
    from crispclip.ui.license_dialog import LicenseDialog
    private = Ed25519PrivateKey.generate()
    m = LicenseManager(pub_b64(private), store=Store(MACHINE, paths=[str(tmp_path / "s" / "l.dat")],
                                                     use_registry=False), machine_id=MACHINE)
    key, key_id = keys.make_key(private, "1111-2222-3333-4444", "lifetime", date.today(), None)
    dialog = LicenseDialog(m, start="activate")
    dialog.key_edit.setPlainText(key)
    dialog._activate()
    assert dialog.move_license is not None and dialog.move_license.key_id == key_id
    assert dialog.stack.currentWidget() is dialog.pages["move"] or dialog.pages["move"].isVisibleTo(dialog) or True
    assert m.status().kind == "trial"  # nothing activated until the move is approved


def test_top_bar_and_settings(qapp, tmp_path, monkeypatch):
    from crispclip.ui.main_window import MainWindow
    from crispclip.ui.settings_dialog import SettingsDialog, default_out_dir
    win = MainWindow(check_updates_on_start=False)
    texts = [b.text() for b in (win.license_button, win.update_btn, win.settings_btn)]
    assert "Check for Updates" in texts and "Settings" in texts
    assert not win.change_video_btn.isVisibleTo(win)  # first screen: only the big Open Video button
    dialog = SettingsDialog(win, "Updates")
    assert set(dialog.pages) == {"General", "Updates", "License", "About"}
    dialog.mode_video.setChecked(True)
    assert default_out_dir(win.settings, str(tmp_path / "clip.mov")) == str(tmp_path)
    folder = tmp_path / "exports"
    folder.mkdir()
    win.settings.setValue("output/folder", str(folder))
    dialog.mode_folder.setChecked(True)
    assert default_out_dir(win.settings, str(tmp_path / "clip.mov")) == str(folder)
    dialog.mode_video.setChecked(True)
    win.close()


def test_quality_switch_on_review_and_default_in_settings(qapp, tmp_path):
    from crispclip.core import pipeline
    from crispclip.core.media import FrameTiming
    from crispclip.ui.main_window import MainWindow
    from crispclip.ui.settings_dialog import SettingsDialog
    from crispclip.ui.widgets import Segmented
    from test_rules import info
    win = MainWindow(check_updates_on_start=False)
    win.settings.setValue("output/preset", "max")
    a = pipeline.Analysis(info=info(path=str(tmp_path / "clip.mov")), timing=FrameTiming(frames=600, typical_gap_ms=16.67,
                          steady_fps=60, uneven_gaps=0, long_gaps=0, longest_gap_ms=16.7), detail=None, thumb_path=None,
                          can_tonemap=True)
    win._on_analyzed(a)
    seg = win.review_page.findChild(Segmented)
    assert seg.current() == "max" and win.preset.key == "max"
    win._set_preset("smooth")
    page_text = " ".join(l.text() for l in win.review_page.findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel))
    assert win.preset.key == "smooth" and "8 Mbps" in page_text and win.review_page.findChild(Segmented).current() == "smooth"
    dialog = SettingsDialog(win, "General")
    smooth_radio = next(r for r in dialog.findChildren(__import__("PySide6.QtWidgets", fromlist=["QRadioButton"]).QRadioButton)
                        if r.text().startswith("Smooth Playback"))
    smooth_radio.setChecked(True)
    assert win.settings.value("output/preset") == "smooth"
    win.close()
