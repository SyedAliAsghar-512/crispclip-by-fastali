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
