"""License rules: free trial, offline keys, machine lock, expiry, clock, cancelled keys, pricing."""

import base64
import os
from datetime import date, datetime, timedelta

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from crispclip.licensing import keys, pricing
from crispclip.licensing.machine import normalize
from crispclip.licensing.manager import LicenseError, LicenseManager, monthly_expiry
from crispclip.licensing.store import Store

MACHINE = "AB12-CD34-EF56-7890"
OTHER = "1111-2222-3333-4444"


class Clock:
    def __init__(self, when: datetime):
        self.t = when.timestamp()

    def __call__(self):
        return self.t

    def advance(self, days: float):
        self.t += days * 86400


@pytest.fixture
def signer():
    return Ed25519PrivateKey.generate()


def pub_b64(private):
    raw = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def manager(tmp_path, private, clock=None, machine=MACHINE):
    dirs = [str(tmp_path / "a"), str(tmp_path / "b"), str(tmp_path / "c")]
    store = Store(machine, paths=[os.path.join(d, "license.dat") for d in dirs], use_registry=False)
    return LicenseManager(pub_b64(private), store=store, machine_id=machine, trial_exports=3,
                          clock=clock or Clock(datetime(2027, 1, 10, 12)))


def test_three_free_exports_then_blocked(tmp_path, signer):
    m = manager(tmp_path, signer)
    assert m.status().kind == "trial" and m.status().trial_left == 3
    for left in (2, 1, 0):
        assert m.can_export()
        assert m.record_export().trial_left == left
    assert not m.can_export() and m.status().kind == "trial_over"


def test_reinstall_or_deleting_a_copy_does_not_reset_trial(tmp_path, signer):
    m = manager(tmp_path, signer)
    for _ in range(3):
        m.record_export()
    os.remove(tmp_path / "a" / "license.dat")  # one copy gone, e.g. app folder deleted
    again = manager(tmp_path, signer)  # fresh start, same computer
    assert again.status().kind == "trial_over"


def test_edited_copy_gives_no_free_exports(tmp_path, signer):
    m = manager(tmp_path, signer)
    m.record_export()
    for d in "abc":
        with open(tmp_path / d / "license.dat", "w") as f:
            f.write("dHJ5aW5nIHRvIGNoZWF0")
    assert manager(tmp_path, signer).status().kind == "trial_over"


def test_lifetime_key_works_offline_forever(tmp_path, signer):
    clock = Clock(datetime(2027, 1, 10, 12))
    m = manager(tmp_path, signer, clock)
    key, key_id = keys.make_key(signer, MACHINE, "lifetime", date(2027, 1, 10), None)
    s = m.activate(key)
    assert (s.kind, s.plan, s.expires) == ("active", "lifetime", None)
    clock.advance(3650)
    assert manager(tmp_path, signer, clock).status().kind == "active"


def test_key_for_other_computer_is_rejected(tmp_path, signer):
    key, _ = keys.make_key(signer, OTHER, "lifetime", date(2027, 1, 1), None)
    with pytest.raises(LicenseError, match="different computer"):
        manager(tmp_path, signer).activate(key)


def test_forged_or_edited_or_partial_keys_are_rejected(tmp_path, signer):
    m = manager(tmp_path, signer)
    forger = Ed25519PrivateKey.generate()
    forged, _ = keys.make_key(forger, MACHINE, "lifetime", date(2027, 1, 1), None)
    with pytest.raises(LicenseError):
        m.activate(forged)
    good, _ = keys.make_key(signer, MACHINE, "monthly", date(2027, 1, 1), date(2027, 1, 31))
    edited = good[:-3] + ("A" if good[-3] != "A" else "B") + good[-2:]
    with pytest.raises(LicenseError):
        m.activate(edited)
    with pytest.raises(LicenseError):
        m.activate(good[:40])
    with pytest.raises(LicenseError):
        m.activate("hello")


def test_pasted_key_with_spaces_and_lowercase_works(tmp_path, signer):
    key, _ = keys.make_key(signer, MACHINE, "lifetime", date(2027, 1, 1), None)
    messy = "  " + key.lower().replace("-", " - ") + "\n"
    assert manager(tmp_path, signer).activate(messy).kind == "active"


def test_monthly_key_expires_and_renewal_adds_time(tmp_path, signer):
    clock = Clock(datetime(2027, 1, 10, 12))
    m = manager(tmp_path, signer, clock)
    key, _ = keys.make_key(signer, MACHINE, "monthly", date(2027, 1, 10), date(2027, 2, 9))
    assert m.activate(key).expires == date(2027, 2, 9)
    clock.advance(29)
    assert m.status().kind == "active"
    clock.advance(2)
    assert m.status().kind == "expired" and not m.can_export()
    assert monthly_expiry(date(2027, 2, 9), date(2027, 2, 5)) == date(2027, 3, 11)  # early renewal keeps days left
    assert monthly_expiry(date(2027, 1, 1), date(2027, 2, 5)) == date(2027, 3, 7)


def test_turning_the_clock_back_is_detected(tmp_path, signer):
    clock = Clock(datetime(2027, 3, 1, 12))
    m = manager(tmp_path, signer, clock)
    key, _ = keys.make_key(signer, MACHINE, "monthly", date(2027, 3, 1), date(2027, 3, 31))
    m.activate(key)
    clock.advance(40)  # expired
    assert m.status().kind == "expired"
    clock.advance(-20)  # user moves the date back into the paid month
    assert m.status().kind == "clock" and not m.can_export()


def test_expired_key_cannot_be_activated(tmp_path, signer):
    key, _ = keys.make_key(signer, MACHINE, "monthly", date(2026, 11, 1), date(2026, 12, 1))
    with pytest.raises(LicenseError, match="expired"):
        manager(tmp_path, signer).activate(key)


def test_cancelled_key_stops_working(tmp_path, signer):
    m = manager(tmp_path, signer)
    key, key_id = keys.make_key(signer, MACHINE, "lifetime", date(2027, 1, 1), None)
    m.activate(key)
    m.apply_revoked([key_id])
    assert m.status().kind == "revoked" and not m.can_export()
    with pytest.raises(LicenseError, match="cancelled"):
        m.activate(key)


def test_machine_id_format():
    assert normalize("ab12cd34ef567890") == "AB12-CD34-EF56-7890"
    with pytest.raises(ValueError):
        normalize("123")


def test_price_estimates():
    rates = {"USD": 0.003613, "AED": 0.013267, "INR": 0.333474}
    assert pricing.estimate(1000, "USD", rates) == "≈ 3.61 USD"
    assert pricing.estimate(10000, "INR", rates) == "≈ 3,335 INR"
    assert pricing.estimate(1000, "PKR", rates) is None
    assert pricing.estimate(1000, "XYZ", rates) is None


def test_real_config_has_prices_and_public_key():
    from crispclip.licensing import config
    cfg = config.load()
    assert cfg["plans"]["monthly"]["price"] == 1000 and cfg["plans"]["lifetime"]["price"] == 10000
    assert cfg["default_plan"] == "monthly" and cfg["trial_exports"] == 3
    keys.public_key_from_b64(cfg["public_key"])  # parses
