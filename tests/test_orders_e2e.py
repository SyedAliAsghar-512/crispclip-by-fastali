"""End to end: trial runs out -> order -> sheet -> Key Maker approves -> key emailed -> app activates.

The real server/Code.gs runs in Node with stand-ins for Google's services (tests/gas_harness.js).
"""

import json
import os
import shutil
import subprocess
import urllib.request
from datetime import date

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from crispclip.licensing import orders
from crispclip.licensing.manager import LicenseManager
from crispclip.licensing.store import Store
from keymaker import actions
from test_licensing import Clock, pub_b64

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")
HERE = os.path.dirname(os.path.abspath(__file__))
MACHINE = "AB12-CD34-EF56-7890"


@pytest.fixture
def sheet():
    proc = subprocess.Popen(["node", os.path.join(HERE, "gas_harness.js")], stdout=subprocess.PIPE, text=True)
    line = proc.stdout.readline().strip()
    assert line.startswith("READY"), line
    base = f"http://127.0.0.1:{line.split()[1]}"
    token = json.load(urllib.request.urlopen(base + "/__setup"))["token"]
    yield base, token
    proc.terminate()
    proc.wait(timeout=5)


def emails(base):
    return json.load(urllib.request.urlopen(base + "/__emails"))


@pytest.fixture
def keymaker_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISPCLIP_KEYMAKER_DIR", str(tmp_path / "keymaker"))
    return tmp_path / "keymaker"


def app(tmp_path, private, clock=None):
    store = Store(MACHINE, paths=[str(tmp_path / "state" / "license.dat")], use_registry=False)
    return LicenseManager(pub_b64(private), store=store, machine_id=MACHINE, trial_exports=3,
                          clock=clock or Clock(__import__("datetime").datetime(2027, 1, 10, 12)))


def test_full_purchase_flow(sheet, tmp_path, keymaker_dir):
    base, token = sheet
    private = Ed25519PrivateKey.generate()
    m = app(tmp_path, private)
    for _ in range(3):
        m.record_export()
    assert not m.can_export()

    shot = tmp_path / "paid.png"
    shot.write_bytes(b"\x89PNG fake screenshot")
    order_id = orders.submit(base, name="Ali Khan", email="ali@example.com", phone="+923001234567",
                             plan="lifetime", amount_pkr=10000, machine_id=MACHINE, transaction_id="NP-778812",
                             screenshot_path=str(shot))
    m.set_pending_order({"order_id": order_id, "plan": "lifetime", "via": "sheet"})
    assert order_id.startswith("CC-") and len(order_id) == 9
    assert orders.status(base, order_id, MACHINE)["status"] == "pending"

    owner_mail = emails(base)[-1]
    assert owner_mail["to"] == "owner@example.com" and order_id in owner_mail["subject"]
    assert "Machine ID: " + MACHINE in owner_mail["body"]

    pending = orders.list_orders(base, token)
    assert [o["order_id"] for o in pending] == [order_id]
    order = pending[0]
    assert order["phone"] == "+923001234567" and order["screenshot"].startswith("https://drive.example/")

    key, key_id, expires = actions.approve(order, private, base, token)
    assert expires is None and key.startswith("CRISP-")
    buyer_mail = emails(base)[-1]
    assert buyer_mail["to"] == "ali@example.com" and key in buyer_mail["body"]

    result = orders.status(base, order_id, MACHINE)
    assert result["status"] == "sent" and result["key"] == key
    status = m.activate(result["key"])  # what the app does automatically on launch
    assert status.kind == "active" and status.plan == "lifetime" and m.can_export()
    assert m.pending_order() is None
    assert orders.list_orders(base, token) == []
    log = open(keymaker_dir / "issued_keys.csv").read()
    assert key_id in log and order_id in log


def test_monthly_renewal_adds_30_days_to_time_left(sheet, tmp_path, keymaker_dir):
    base, token = sheet
    private = Ed25519PrivateKey.generate()
    order_id = orders.submit(base, name="Sara", email="sara@example.com", phone="", plan="monthly", amount_pkr=1000,
                             machine_id=MACHINE, transaction_id="REF123", current_expiry="2027-02-09")
    order = orders.list_orders(base, token)[0]
    assert order["order_id"] == order_id and order["current_expiry"] == "2027-02-09"
    _, _, expires = actions.approve(order, private, base, token, today=date(2027, 2, 5))
    assert expires == date(2027, 3, 11)


def test_rejected_order(sheet, tmp_path, keymaker_dir):
    base, token = sheet
    order_id = orders.submit(base, name="Bilal", email="bilal@example.com", phone="", plan="monthly",
                             amount_pkr=1000, machine_id=MACHINE, transaction_id="X1")
    actions.reject(order_id, "Payment not received", base, token)
    result = orders.status(base, order_id, MACHINE)
    assert result["status"] == "rejected" and result["note"] == "Payment not received"
    assert emails(base)[-1]["to"] == "bilal@example.com"


def test_server_refuses_bad_requests(sheet, tmp_path):
    base, token = sheet
    with pytest.raises(orders.OrderError, match="Not authorized"):
        orders.list_orders(base, "wrong-token")
    with pytest.raises(orders.OrderError, match="amount"):
        orders.submit(base, name="Eve", email="eve@example.com", phone="", plan="lifetime", amount_pkr=1,
                      machine_id=MACHINE, transaction_id="X")
    with pytest.raises(orders.OrderError, match="email"):
        orders.submit(base, name="Eve", email="nope", phone="", plan="monthly", amount_pkr=1000,
                      machine_id=MACHINE, transaction_id="X")
    order_id = orders.submit(base, name="Eve", email="eve@example.com", phone="", plan="monthly", amount_pkr=1000,
                             machine_id=MACHINE, transaction_id="X")
    with pytest.raises(orders.OrderError, match="not found"):
        orders.status(base, order_id, "1111-2222-3333-4444")  # someone else's computer can't fetch the key


def test_sheet_never_runs_buyer_text_as_a_formula(sheet):
    base, token = sheet
    orders.submit(base, name='=HYPERLINK("http://evil.example","x")', email="x@example.com", phone="+92300",
                  plan="monthly", amount_pkr=1000, machine_id=MACHINE, transaction_id="=1+1")
    raw = json.load(urllib.request.urlopen(base + "/__raw"))
    row = raw[-1]
    assert row[5].startswith("'=") and row[8].startswith("'=") and row[7] == "'+92300"


def test_too_many_waiting_orders_from_one_computer(sheet):
    base, _ = sheet
    for _ in range(3):
        orders.submit(base, name="Spam", email="s@example.com", phone="", plan="monthly", amount_pkr=1000,
                      machine_id=MACHINE, transaction_id="X")
    with pytest.raises(orders.OrderError, match="already have orders waiting"):
        orders.submit(base, name="Spam", email="s@example.com", phone="", plan="monthly", amount_pkr=1000,
                      machine_id=MACHINE, transaction_id="X")
