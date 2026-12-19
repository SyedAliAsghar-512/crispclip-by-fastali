"""Opening clips in Veyra (third-party, Windows only): finding the app and the window button."""

import os

import pytest

from crispclip.core import veyra


def test_saved_path_and_name_checks(tmp_path):
    exe = tmp_path / "Veyra.exe"
    exe.write_bytes(b"MZ")
    assert veyra.find(str(exe)) == str(exe)
    assert veyra.find(str(tmp_path / "missing.exe")) in (None, *veyra._guesses())
    assert veyra.looks_like_veyra("C:/Apps/Veyra/Veyra.exe")
    assert not veyra.looks_like_veyra("C:/Windows/notepad.exe")


def test_usual_install_location_is_found(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    target = tmp_path / "Programs" / "Veyra" / "Veyra.exe"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"MZ")
    assert veyra.find(None) == str(target)


def test_button_only_on_windows(monkeypatch, tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    from conftest import make_clip
    from crispclip.core import pipeline
    from crispclip.ui.main_window import MainWindow
    from crispclip.ui.widgets import Button
    app = QApplication.instance() or QApplication([])
    clip = make_clip(tmp_path / "v.mp4", size="1280x720", rate=30, seconds=1)
    analysis = pipeline.analyze(clip)
    from crispclip.core import gpu
    for windows, rtx, enabled in ((False, None, False), (True, None, False), (True, 50, True)):
        monkeypatch.setattr(veyra, "supported", lambda w=windows: w)
        monkeypatch.setattr(gpu, "graphics", lambda r=rtx: gpu.classify([f"NVIDIA GeForce RTX {r}70"] if r else ["Intel UHD"]))
        win = MainWindow(check_updates_on_start=False)
        win._on_analyzed(analysis)
        found = [b for b in win.review_page.findChildren(Button) if "Veyra" in b.text()]
        assert len(found) == 1 and found[0].isEnabled() == enabled  # shown to everyone
        win.close()


def test_export_watcher_waits_for_a_finished_new_file(tmp_path):
    import time
    original = tmp_path / "clip.mov"
    original.write_bytes(b"x" * 10)
    old = tmp_path / "old.mp4"
    old.write_bytes(b"x" * 10)
    os.utime(old, (time.time() - 3600, time.time() - 3600))
    watcher = veyra.ExportWatcher([str(tmp_path)], since=time.time(), exclude=str(original))
    assert watcher.poll() is None  # nothing new yet
    export = tmp_path / "clip_veyra.mp4"
    export.write_bytes(b"x" * 100)
    assert watcher.poll() is None  # first sighting: size not yet known to be stable
    with open(export, "ab") as f:
        f.write(b"x" * 100)  # still being written
    assert watcher.poll() is None
    assert watcher.poll() == str(export)  # stopped growing


def test_watch_folders_include_clip_folder_and_veyra_folder(tmp_path):
    clip = tmp_path / "videos" / "clip.mov"
    clip.parent.mkdir()
    clip.write_bytes(b"x")
    exe_dir = tmp_path / "Veyra"
    (exe_dir / "export").mkdir(parents=True)
    folders = veyra.default_watch_folders(str(clip), str(exe_dir / "Veyra.exe"))
    assert str(clip.parent) in folders and str(exe_dir) in folders and str(exe_dir / "export") in folders


def test_crispclip_outputs_are_never_taken_for_veyra_exports(tmp_path):
    import time
    watcher = veyra.ExportWatcher([str(tmp_path)], since=time.time() - 5)
    for name in ("output.mp4", "output3.mp4", "output-normal.mp4"):
        (tmp_path / name).write_bytes(b"x" * 50)
    assert watcher.poll() is None and watcher.poll() is None


def test_dlss5_look_availability():
    assert veyra.availability(None, windows=False)[0] is False  # Macs
    assert veyra.availability(None, windows=True)[0] is False   # Windows without RTX
    assert veyra.availability(20, windows=True)[0] is False     # too old
    ok30, msg30 = veyra.availability(30, windows=True)
    assert ok30 and "RTX 50" in msg30
    assert veyra.availability(50, windows=True) == (True, "Works on this PC.")
