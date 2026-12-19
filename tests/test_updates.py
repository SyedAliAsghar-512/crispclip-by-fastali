"""Update checker tests with a fake GitHub API response (no network)."""

import hashlib
import io
import json
import threading

import pytest

from crispclip.core import updates


def test_version_compare():
    assert updates.parse_version("v1.2.3") == (1, 2, 3)
    assert updates.parse_version("1.2") == (1, 2, 0)
    assert updates.is_newer("v1.0.1", "1.0.0")
    assert updates.is_newer("2.0.0", "1.9.9")
    assert not updates.is_newer("v1.0.0", "1.0.0")
    assert not updates.is_newer("0.9.0", "1.0.0")


class FakeResponse(io.BytesIO):
    def __init__(self, data: bytes, headers=None):
        super().__init__(data)
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _release(tag, assets, prerelease=False):
    return json.dumps({"tag_name": tag, "draft": False, "prerelease": prerelease, "body": "Notes",
                       "html_url": "https://example.invalid/r", "assets": assets}).encode()


def test_check_finds_newer_release_for_this_computer(monkeypatch):
    monkeypatch.setattr(updates, "platform_key", lambda: "windows")
    asset = {"name": "CrispClip-Windows-Setup.exe", "browser_download_url": "https://example.invalid/s.exe",
             "size": 5, "digest": "sha256:" + "ab" * 32}
    monkeypatch.setattr(updates.urllib.request, "urlopen", lambda req, timeout: FakeResponse(_release("v9.0.0", [asset])))
    info = updates.check()
    assert info.version == "9.0.0"
    assert info.asset_url.endswith("s.exe") and info.asset_size == 5 and info.asset_sha256 == "ab" * 32


def test_check_ignores_same_or_prerelease(monkeypatch):
    monkeypatch.setattr(updates.urllib.request, "urlopen",
                        lambda req, timeout: FakeResponse(_release("v" + updates.VERSION, [])))
    assert updates.check() is None
    monkeypatch.setattr(updates.urllib.request, "urlopen",
                        lambda req, timeout: FakeResponse(_release("v99.0.0", [], prerelease=True)))
    assert updates.check() is None


def test_check_reports_network_errors(monkeypatch):
    def boom(req, timeout):
        raise OSError("offline")
    monkeypatch.setattr(updates.urllib.request, "urlopen", boom)
    with pytest.raises(updates.UpdateError):
        updates.check()


def test_download_verifies_checksum(monkeypatch, tmp_path):
    payload = b"installer-bytes"
    good = updates.UpdateInfo("9.0.0", "", "", "CrispClip-Windows-Setup.exe", "https://example.invalid/s.exe",
                              len(payload), hashlib.sha256(payload).hexdigest())
    monkeypatch.setattr(updates.urllib.request, "urlopen",
                        lambda req, timeout: FakeResponse(payload, {"Content-Length": str(len(payload))}))
    path = updates.download(good, str(tmp_path), lambda f: None, threading.Event())
    assert open(path, "rb").read() == payload

    bad = updates.UpdateInfo("9.0.0", "", "", "CrispClip-Windows-Setup.exe", "https://example.invalid/s.exe",
                             len(payload), "00" * 32)
    with pytest.raises(updates.UpdateError):
        updates.download(bad, str(tmp_path / "b"), lambda f: None, threading.Event())
    assert not (tmp_path / "b" / "CrispClip-Windows-Setup.exe").exists()


def _site(version, required=False, min_version=None):
    return json.dumps({"version": version, "notes": "## What's new\n- Thing", "required": required,
                       "min_version": min_version, "page_url": "https://example.invalid/r",
                       "assets": {"CrispClip-Windows-Setup.exe": {"url": "https://example.invalid/s.exe", "size": 7,
                                                                  "sha256": "cd" * 32}}}).encode()


def test_website_file_is_read_first(monkeypatch):
    monkeypatch.setattr(updates, "platform_key", lambda: "windows")
    seen = []

    def fake(req, timeout):
        seen.append(req.full_url)
        return FakeResponse(_site("9.1.0"))
    monkeypatch.setattr(updates.urllib.request, "urlopen", fake)
    info = updates.check()
    assert seen[0].startswith(updates.LATEST_JSON) and len(seen) == 1  # no GitHub API call
    assert info.version == "9.1.0" and info.asset_sha256 == "cd" * 32 and info.asset_size == 7
    assert not info.required


def test_website_up_to_date_and_required(monkeypatch):
    monkeypatch.setattr(updates, "platform_key", lambda: "windows")
    monkeypatch.setattr(updates.urllib.request, "urlopen", lambda req, timeout: FakeResponse(_site(updates.VERSION)))
    assert updates.check() is None
    monkeypatch.setattr(updates.urllib.request, "urlopen", lambda req, timeout: FakeResponse(_site("9.2.0", True)))
    assert updates.check().required
    # min_version newer than this app also makes it required
    monkeypatch.setattr(updates.urllib.request, "urlopen",
                        lambda req, timeout: FakeResponse(_site("9.3.0", min_version="9.0.0")))
    assert updates.check().required


def test_falls_back_to_github_when_website_fails(monkeypatch):
    monkeypatch.setattr(updates, "platform_key", lambda: "windows")
    asset = {"name": "CrispClip-Windows-Setup.exe", "browser_download_url": "https://example.invalid/s.exe",
             "size": 5, "digest": "sha256:" + "ab" * 32}

    def fake(req, timeout):
        if req.full_url.startswith(updates.LATEST_JSON):
            raise OSError("site down")
        return FakeResponse(_release("v9.4.0", [asset]))
    monkeypatch.setattr(updates.urllib.request, "urlopen", fake)
    assert updates.check().version == "9.4.0"


def test_update_window_has_no_skip_and_required_quits():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from crispclip.ui.main_window import Button, UpdateDialog
    from PySide6.QtCore import QSettings
    info = updates.UpdateInfo(version="9.0.0", notes="x", page_url="https://example.invalid", asset_name=None,
                              asset_url=None, asset_size=0, asset_sha256=None)
    dialog = UpdateDialog(info, QSettings(QSettings.defaultFormat(), QSettings.UserScope, "CrispClipTest", "t"))
    texts = [b.text() for b in dialog.findChildren(Button)]
    assert not any("Skip" in t for t in texts) and "Later" in texts
    info.required = True
    dialog = UpdateDialog(info, QSettings(QSettings.defaultFormat(), QSettings.UserScope, "CrispClipTest", "t"))
    assert "Quit CrispClip" in [b.text() for b in dialog.findChildren(Button)]


def test_https_setup_trusts_bundled_certificates():
    import certifi
    from crispclip import net
    ctx = net.context()
    assert ctx.cert_store_stats()["x509_ca"] > 50  # certifi's list is loaded even where the system has none
    assert certifi.where()
