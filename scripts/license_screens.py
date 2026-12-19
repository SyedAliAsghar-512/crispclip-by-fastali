"""Render the license screens and Key Maker with demo data (local order-sheet stand-in, demo IBAN).

Usage: python scripts/license_screens.py OUT_DIR
Nothing touches the real Key Maker folder or license state.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="cc_screens_")
os.environ["CRISPCLIP_STATE_DIRS"] = os.path.join(TMP, "state")
os.environ["CRISPCLIP_KEYMAKER_DIR"] = os.path.join(TMP, "keymaker")
os.environ["CRISPCLIP_MACHINE_ID"] = "A2E9-567D-3439-DCE0"

from PySide6.QtWidgets import QApplication  # noqa: E402

from crispclip.licensing import config, orders  # noqa: E402
from crispclip.ui import theme  # noqa: E402


def settle(app, seconds=0.5):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    harness = subprocess.Popen(["node", os.path.join(ROOT, "tests", "gas_harness.js")], stdout=subprocess.PIPE, text=True)
    base = "http://127.0.0.1:" + harness.stdout.readline().split()[1]
    token = json.load(urllib.request.urlopen(base + "/__setup"))["token"]
    for name, plan, ref in (("Ahmed Raza", "lifetime", "NP-554120"), ("Hira Malik", "monthly", "RAAST-88213"),
                            ("Usman Tariq", "monthly", "IBFT-20931")):
        orders.submit(base, name=name, email=name.split()[0].lower() + "@example.com", phone="+92300" + ref[-7:],
                      plan=plan, amount_pkr=config.plan_price(plan), machine_id="A2E9-567D-3439-DCE0",
                      transaction_id=ref)

    real = config.load()
    demo = json.loads(json.dumps(real))
    demo["payment"]["iban"] = "PK00 DEMO 0000 0000 0000 0000"
    demo["orders_url"] = base
    demo["support_email"] = "orders@example.com"
    config.load.cache_clear()
    config.load = lambda: demo  # type: ignore[assignment]

    from keymaker import signing
    from keymaker.app import KeyMakerWindow
    from crispclip.licensing.manager import LicenseManager
    from crispclip.ui.license_dialog import LicenseDialog

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(theme.app_font())
    app.setStyleSheet(theme.STYLESHEET + theme.extra_stylesheet())

    private = signing.load_or_create()
    demo["public_key"] = signing.public_key_b64(private)  # demo keys come from this throwaway signing key
    m = LicenseManager(public_key_b64=signing.public_key_b64(private))
    for _ in range(3):
        m.record_export()

    d = LicenseDialog(m)
    d.resize(620, 520)
    d.show()

    def snap(widget, name):
        settle(app)
        widget.grab().save(os.path.join(out, name))

    snap(d, "license_1_plans.png")
    d._fill_pay()
    d.stack.setCurrentWidget(d.pages["pay"])
    snap(d, "license_2_pay.png")
    d.stack.setCurrentWidget(d.pages["details"])
    d.name.setText("Ali Khan")
    d.email.setText("ali@example.com")
    d.phone.setText("+92 300 1234567")
    d.txn.setText("NP-778812")
    snap(d, "license_3_details.png")
    d._show_pending({"order_id": "CC-7K2PQM", "plan": "monthly", "via": "sheet"})
    d.stack.setCurrentWidget(d.pages["sent"])
    snap(d, "license_4_sent.png")
    d.stack.setCurrentWidget(d.pages["activate"])
    key, _ = signing.issue(private, m.machine_id, "lifetime", None, name="Ali Khan")
    d.key_edit.setPlainText(key)
    snap(d, "license_5_activate.png")
    d._activate()
    d.stack.setCurrentWidget(d.pages["active"])
    snap(d, "license_6_active_lifetime.png")
    d.close()

    # a monthly license with 12 days left, renewing, and moving a key from another computer
    from datetime import date, timedelta
    TMP2 = os.path.join(TMP, "state2")
    from crispclip.licensing.store import Store
    m2 = LicenseManager(public_key_b64=signing.public_key_b64(private),
                        store=Store(m.machine_id, paths=[os.path.join(TMP2, "license.dat")], use_registry=False))
    monthly, _ = signing.issue(private, m.machine_id, "monthly", date.today() + timedelta(days=12), name="Ali Khan")
    m2.activate(monthly)
    d = LicenseDialog(m2)
    d.resize(620, 560)
    d.show()
    snap(d, "license_7_active_monthly.png")
    d.renew()
    d.stack.setCurrentWidget(d.pages["plans"])
    snap(d, "license_8_renew.png")
    d.close()

    m3 = LicenseManager(public_key_b64=signing.public_key_b64(private),
                        store=Store(m.machine_id, paths=[os.path.join(TMP, "state3", "license.dat")], use_registry=False))
    other_key, _ = signing.issue(private, "1111-2222-3333-4444", "lifetime", None, name="Ali Khan",
                                 email="ali@example.com")
    d = LicenseDialog(m3, start="activate")
    d.resize(620, 560)
    d.show()
    d.key_edit.setPlainText(other_key)
    d._activate()
    d.stack.setCurrentWidget(d.pages["move"])
    d.move_name.setText("Ali Khan")
    d.move_email.setText("ali@example.com")
    snap(d, "license_9_move_here.png")
    d._show_pending({"order_id": "CC-M0V3XY", "plan": "lifetime", "via": "sheet", "move": True})
    d.stack.setCurrentWidget(d.pages["sent"])
    snap(d, "license_10_move_sent.png")
    d.close()
    orders.transfer(base, name="Ali Khan", email="ali@example.com", old_key=other_key,
                    old_key_id=d.move_license.key_id, plan="lifetime", expires=None, machine_id=m.machine_id)

    signing.save_settings({"orders_url": base, "admin_token": token, "site_repo": ""})
    km = KeyMakerWindow()
    km.resize(1180, 720)
    km.show()
    settle(app, 1.5)
    snap(km, "keymaker_1_orders.png")
    km._tab("Make Key", animate=False)
    km.mk_machine.setText("A2E9-567D-3439-DCE0")
    km.mk_name.setText("Bilal Ahmed")
    km._make()
    snap(km, "keymaker_2_make.png")
    km._tab("Issued Keys", animate=False)
    snap(km, "keymaker_3_issued.png")
    km._tab("Settings", animate=False)
    snap(km, "keymaker_4_settings.png")
    km._tab("Orders", animate=False)
    km.refresh_orders()
    settle(app, 1.5)
    for r, o in enumerate(km.orders):
        if o.get("type") == "transfer":
            km.table.selectRow(r)
    snap(km, "keymaker_5_move_request.png")
    harness.terminate()
    print("saved to", out)


if __name__ == "__main__":
    main()
