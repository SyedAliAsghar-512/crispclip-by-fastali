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


def test_free_exports_counted_per_computer_on_the_server(sheet, tmp_path):
    from crispclip.licensing import trial
    base, _ = sheet
    ids = ["A" * 16, "B" * 20]
    assert trial.call(base, ids, use=False) == {"used": 0, "left": 3, "allowed": True, "limit": 3}
    for n in range(1, 4):
        assert trial.call(base, ids, use=True)["used"] == n
    assert trial.call(base, ids, use=True)["allowed"] is False  # a 4th free export is refused
    # Reinstalling, deleting the app's files or changing one hardware ID doesn't reset the count.
    assert trial.call(base, ["C" * 16, "B" * 20], use=False)["left"] == 0
    assert trial.call(base, ["C" * 16], use=False)["left"] == 0  # linked through the earlier match
    assert trial.call(base, ["D" * 16], use=False)["left"] == 3  # a genuinely different computer
    with pytest.raises(trial.TrialServerError):
        trial.call(base, ["not-hex"], use=False)


def test_old_server_without_free_export_counting_is_detected(tmp_path):
    from crispclip.licensing import trial
    import http.server, threading  # noqa: E401

    class Old(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok": false, "error": "Unknown action."}')

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), Old)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with pytest.raises(trial.TrialNotSupported):
        trial.call(f"http://127.0.0.1:{srv.server_port}", ["A" * 16], use=False)
    srv.shutdown()


def test_move_license_to_a_new_computer(sheet, tmp_path, keymaker_dir, monkeypatch):
    from keymaker import signing
    base, token = sheet
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(__import__("cryptography.hazmat.primitives.serialization",
                                                          fromlist=["Encoding"]).Encoding.Raw,
                                               __import__("cryptography.hazmat.primitives.serialization",
                                                          fromlist=["PublicFormat"]).PublicFormat.Raw)
    published = []
    monkeypatch.setattr(signing, "publish_revoked", lambda **kw: published.append(kw) or "Published.")
    NEW = "9999-8888-7777-6666"

    # bought on the old computer
    orders.submit(base, name="Ali Khan", email="ali@example.com", phone="", plan="monthly", amount_pkr=1000,
                  machine_id=MACHINE, transaction_id="NP-1")
    old_key, old_id, old_exp = actions.approve(orders.list_orders(base, token)[0], private, base, token)
    old_app = app(tmp_path, private)
    old_app.activate(old_key)

    # the new computer recognises the genuine key and sends a move request
    new_store = Store(NEW, paths=[str(tmp_path / "new" / "license.dat")], use_registry=False)
    new_app = LicenseManager(pub_b64(private), store=new_store, machine_id=NEW, trial_exports=3,
                             clock=Clock(__import__("datetime").datetime(2027, 1, 10, 12)))
    from crispclip.licensing.manager import MoveNeeded
    with pytest.raises(MoveNeeded) as moved:
        new_app.activate(old_key)
    lic = moved.value.license
    order_id = orders.transfer(base, name="Ali Khan", email="ali@example.com", old_key=moved.value.key_text,
                               old_key_id=lic.key_id, plan=lic.plan, expires=lic.expires.isoformat(), machine_id=NEW)
    assert "license move" in emails(base)[-1]["subject"]
    with pytest.raises(orders.OrderError, match="already waiting"):
        orders.transfer(base, name="Ali Khan", email="ali@example.com", old_key=moved.value.key_text,
                        old_key_id=lic.key_id, plan=lic.plan, expires=lic.expires.isoformat(), machine_id=NEW)

    # Key Maker checks it and approves
    order = next(o for o in orders.list_orders(base, token) if o["order_id"] == order_id)
    assert order["type"] == "transfer" and order["old_key"] == moved.value.key_text
    check = actions.check_move(order, public, today=date(2027, 1, 10))
    assert check.ok and not check.warnings and check.old["machine_id"] == MACHINE
    real_check = actions.check_move
    monkeypatch.setattr(actions, "check_move", lambda o, pk=None, today=None: check)
    new_key, new_id, new_exp, note = actions.approve_move(order, private, base, token, public_key=public)
    assert new_exp == old_exp and note == "Published." and published == [{"moved_add": old_id, "site_repo": ""}]
    mail = emails(base)[-1]
    assert mail["to"] == "ali@example.com" and "new computer" in mail["subject"] and new_key in mail["body"]

    # the new computer activates by itself; the old one stops once it sees the moved list
    result = orders.status(base, order_id, NEW)
    assert result["status"] == "sent"
    assert new_app.activate(result["key"]).kind == "active"
    old_app.apply_revoked([], moved=[old_id])
    assert old_app.status().kind == "moved" and not old_app.can_export()
    # the same old key can't be moved twice
    assert any("already moved" in p for p in real_check(order, public, today=date(2027, 1, 10)).problems)
    rows = {r["key_id"]: r for r in signing.read_log()}
    assert rows[old_id]["status"] == "moved" and rows[new_id]["replaces"] == old_id
    assert signing.move_count(new_id) == 1
