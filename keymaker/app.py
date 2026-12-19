"""CrispClip Key Maker window: Orders, Make Key, Issued Keys, Settings."""

from __future__ import annotations

import os
import sys
import threading
from datetime import date

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication, QIcon
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox,
                               QPlainTextEdit, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from crispclip.licensing import config as shop_config
from crispclip.licensing import orders
from crispclip.licensing.machine import normalize
from crispclip.ui import theme
from crispclip.ui.widgets import Button, FadeStack, PropertyList, label, panel

from . import APP_NAME, actions, signing

TABLE_CSS = f"""
QTableWidget {{ background: {theme.PANEL}; border: 1px solid {theme.BORDER}; border-radius: 8px;
                gridline-color: {theme.BORDER}; selection-background-color: {theme.PANEL_3}; selection-color: {theme.TEXT}; }}
QHeaderView::section {{ background: {theme.PANEL_2}; color: {theme.MUTED}; border: none;
                        border-bottom: 1px solid {theme.BORDER}; padding: 6px 8px; font-weight: 600; }}
QTableWidget::item {{ padding: 4px 6px; }}
QComboBox {{ background: {theme.FIELD}; border: 1px solid {theme.BORDER_2}; border-radius: 6px; padding: 6px 8px; }}
QComboBox QAbstractItemView {{ background: {theme.PANEL_2}; selection-background-color: {theme.PANEL_3}; }}
"""


def local_time(iso: str) -> str:
    """Order times arrive in UTC; show them in this computer's time."""
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone().strftime("%d %b %H:%M")
    except ValueError:
        return str(iso)[:16]


def edit(placeholder: str = "", password: bool = False) -> QLineEdit:
    e = QLineEdit()
    e.setObjectName("Path")
    e.setPlaceholderText(placeholder)
    e.setAccessibleName(placeholder)
    if password:
        e.setEchoMode(QLineEdit.Password)
    return e


def mono(widget):
    f = QFont("Menlo")
    f.setStyleHint(QFont.Monospace)
    f.setPixelSize(12)
    widget.setFont(f)
    return widget


class Bridge(QObject):
    listed = Signal(list)
    done = Signal(str)
    failed = Signal(str)


class KeyMakerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(theme.icon_pixmap(256)))
        self.resize(1180, 760)
        self.private = signing.load_or_create()
        self.settings = signing.load_settings()
        self.orders: list[dict] = []
        self.bridge = Bridge()
        self.bridge.listed.connect(self._show_orders)
        self.bridge.done.connect(self._on_done)
        self.bridge.failed.connect(self._on_failed)

        root = QWidget()
        root.setObjectName("Root")
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        bar = QFrame()
        bar.setObjectName("Toolbar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 10, 16, 10)
        logo = QLabel()
        logo.setPixmap(theme.icon_pixmap(26))
        bl.addWidget(logo)
        bl.addWidget(label("Key Maker", "AppName"))
        bl.addWidget(label("CrispClip By FastAli", "AppSub"))
        bl.addSpacing(18)
        self.tabs = {}
        for name in ("Orders", "Make Key", "Issued Keys", "Settings"):
            b = Button(name, "ghost")
            b.clicked.connect(lambda _=False, n=name: self._tab(n))
            bl.addWidget(b)
            self.tabs[name] = b
        bl.addStretch(1)
        v.addWidget(bar)
        self.stack = FadeStack()
        v.addWidget(self.stack, 1)
        status = QFrame()
        status.setObjectName("StatusBar")
        sl = QHBoxLayout(status)
        sl.setContentsMargins(16, 6, 16, 6)
        self.status = label("", "Faint")
        sl.addWidget(self.status, 1)
        sl.addWidget(label("Keep this app and its signing key private", "Faint"))
        v.addWidget(status)
        self.setCentralWidget(root)

        self.pages = {"Orders": self._orders_page(), "Make Key": self._make_page(),
                      "Issued Keys": self._issued_page(), "Settings": self._settings_page()}
        for p in self.pages.values():
            self.stack.addWidget(p)
        first = "Orders" if self._server_ready() else "Settings"
        self._tab(first, animate=False)
        if self._server_ready():
            self.refresh_orders()

    # ----- shared -----
    def _server_ready(self) -> bool:
        return bool(self.settings.get("orders_url") and self.settings.get("admin_token"))

    def _tab(self, name: str, animate: bool = True):
        for n, b in self.tabs.items():
            b.variant = "secondary" if n == name else "ghost"
            b.update()
        if name == "Issued Keys":
            self._fill_issued()
        (self.stack.fade_to if animate else self.stack.setCurrentWidget)(self.pages[name])

    def _run(self, fn, ok_message: str):
        def work():
            try:
                result = fn()
                self.bridge.done.emit(ok_message or (result if isinstance(result, str) else "Done"))
            except Exception as exc:  # noqa: BLE001
                self.bridge.failed.emit(str(exc))
        threading.Thread(target=work, daemon=True).start()

    def _on_done(self, message: str):
        self.status.setText(message)
        self._fill_issued()
        self.refresh_orders()

    def _on_failed(self, message: str):
        self.status.setText(message)
        QMessageBox.warning(self, APP_NAME, message)

    # ----- orders -----
    def _orders_page(self) -> QWidget:
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(20, 18, 20, 18)
        row.setSpacing(16)
        left = QVBoxLayout()
        head = QHBoxLayout()
        head.addWidget(label("Waiting orders", "PageTitle"))
        head.addStretch(1)
        refresh = Button("Refresh", "secondary")
        refresh.clicked.connect(self.refresh_orders)
        head.addWidget(refresh)
        left.addLayout(head)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Order", "Received", "Type", "Plan", "Amount", "Name"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setStyleSheet(TABLE_CSS)
        self.table.itemSelectionChanged.connect(self._show_detail)
        left.addWidget(self.table, 1)
        self.empty_note = label("No orders waiting. New orders also arrive in your email.", "Muted")
        left.addWidget(self.empty_note)
        row.addLayout(left, 1)

        box, self.detail = panel(16, 10)
        box.setFixedWidth(380)
        self.detail_body = QVBoxLayout()
        self.detail.addWidget(label("Order details", "PanelTitle"))
        self.detail.addLayout(self.detail_body)
        self.detail.addStretch(1)
        self.shot_btn = Button("Open Payment Screenshot", "secondary")
        self.shot_btn.clicked.connect(self._open_shot)
        self.detail.addWidget(self.shot_btn)
        self.reject_note = edit("Reason if rejecting (sent to the buyer)")
        self.detail.addWidget(self.reject_note)
        btns = QHBoxLayout()
        self.reject_btn = Button("Reject", "danger")
        self.reject_btn.clicked.connect(self._reject)
        self.approve_btn = Button("Approve and Send Key", "primary")
        self.approve_btn.clicked.connect(self._approve)
        btns.addWidget(self.reject_btn)
        btns.addStretch(1)
        btns.addWidget(self.approve_btn)
        self.detail.addLayout(btns)
        row.addWidget(box)
        self._show_detail()
        return page

    def refresh_orders(self):
        if not self._server_ready():
            self.status.setText("Add the order sheet URL and admin token in Settings.")
            return
        self.status.setText("Loading orders…")
        url, token = self.settings["orders_url"], self.settings["admin_token"]

        def work():
            try:
                self.bridge.listed.emit(orders.list_orders(url, token))
            except Exception as exc:  # noqa: BLE001
                self.bridge.failed.emit(str(exc))
        threading.Thread(target=work, daemon=True).start()

    def _show_orders(self, items: list):
        self.orders = items
        self.table.setRowCount(len(items))
        for r, o in enumerate(items):
            plan = "Lifetime" if o.get("plan") == "lifetime" else "Monthly"
            kind = "Move" if o.get("type") == "transfer" else "Purchase"
            amount = "–" if kind == "Move" else f"Rs {int(o.get('amount') or 0):,}"
            for c, val in enumerate([o["order_id"], local_time(o.get("received", "")), kind, plan, amount,
                                     o.get("name", "")]):
                self.table.setItem(r, c, QTableWidgetItem(str(val)))
        self.empty_note.setVisible(not items)
        self.status.setText(f"{len(items)} order(s) waiting")
        if items:
            self.table.selectRow(0)
        self._show_detail()

    def _selected(self) -> dict | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        return self.orders[rows[0].row()] if rows and rows[0].row() < len(self.orders) else None

    def _show_detail(self):
        while self.detail_body.count():
            w = self.detail_body.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        o = self._selected()
        for w in (self.approve_btn, self.reject_btn, self.shot_btn, self.reject_note):
            w.setEnabled(bool(o))
        if not o:
            self.detail_body.addWidget(label("Select an order.", "Muted"))
            return
        plan = "Lifetime" if o.get("plan") == "lifetime" else "Monthly"
        if o.get("type") == "transfer":
            self._show_move(o, plan)
            return
        self.approve_btn.setText("Approve and Send Key")
        exp = actions.expiry_for(o)
        self.detail_body.addWidget(PropertyList([
            ("Order", o["order_id"]), ("Plan", f"{plan} · Rs {int(o.get('amount') or 0):,}"),
            ("Name", o.get("name", "")), ("Email", o.get("email", "")), ("WhatsApp", o.get("phone", "") or "–"),
            ("Payment ref", o.get("transaction_id", "") or "–"), ("Machine ID", o.get("machine_id", "")),
            ("Key valid until", exp.strftime("%d %b %Y") if exp else "Never expires"),
        ], key_width=110))
        self.shot_btn.setEnabled(bool(o.get("screenshot")))

    def _show_move(self, o: dict, plan: str):
        check = actions.check_move(o)
        lic = check.license
        old_machine = (check.old or {}).get("machine_id", "unknown")
        until = "Never expires" if lic and not lic.expires else (f"{lic.expires:%d %b %Y}" if lic else "–")
        self.detail_body.addWidget(label("Move a license to a new computer", "Strong"))
        self.detail_body.addWidget(PropertyList([
            ("Order", o["order_id"]), ("Plan", plan), ("Old key", lic.key_id if lic else "invalid"),
            ("Name", o.get("name", "")), ("Email", o.get("email", "")),
            ("Old computer", old_machine), ("New computer", o.get("machine_id", "")),
            ("Valid until", until), ("Moved before", f"{check.moves} time(s)"),
        ], key_width=110))
        for text, level in [(p, "problem") for p in check.problems] + [(w, "warning") for w in check.warnings]:
            note = label(("✕ " if level == "problem" else "! ") + text, wrap=True)
            note.setStyleSheet(f"color: {theme.LEVEL_COLORS[level]};")
            self.detail_body.addWidget(note)
        if check.ok and not check.warnings:
            ok = label("✓ Genuine key, sold to this email, not moved before.", wrap=True)
            ok.setStyleSheet(f"color: {theme.LEVEL_COLORS['good']};")
            self.detail_body.addWidget(ok)
        self.shot_btn.setEnabled(False)
        self.approve_btn.setText("Approve Move and Send Key")
        self.approve_btn.setEnabled(check.ok)

    def _open_shot(self):
        o = self._selected()
        if o and o.get("screenshot"):
            QDesktopServices.openUrl(QUrl(o["screenshot"]))

    def _approve(self):
        o = self._selected()
        if not o:
            return
        if o.get("type") == "transfer":
            if QMessageBox.question(self, APP_NAME, f"Move this license to Machine ID {o.get('machine_id')}? "
                                    f"A new key is emailed to {o.get('email')}, and the old computer stops using "
                                    "the license once it's online.") != QMessageBox.Yes:
                return
            url, token = self.settings["orders_url"], self.settings["admin_token"]
            repo = self.settings.get("site_repo", "")
            self.status.setText("Moving the license…")
            self._run(lambda: f"License moved for {o['order_id']}. "
                      + actions.approve_move(o, self.private, url, token, repo)[3], "")
            return
        if QMessageBox.question(self, APP_NAME, f"Did you receive Rs {int(o.get('amount') or 0):,} for order "
                                f"{o['order_id']}? The key will be emailed to {o.get('email')}.") != QMessageBox.Yes:
            return
        url, token = self.settings["orders_url"], self.settings["admin_token"]
        self.status.setText("Making and sending the key…")
        self._run(lambda: actions.approve(o, self.private, url, token), f"Key sent for {o['order_id']}")

    def _reject(self):
        o = self._selected()
        if not o:
            return
        note = self.reject_note.text().strip() or "Payment not received"
        if QMessageBox.question(self, APP_NAME, f"Reject order {o['order_id']}? The buyer is told: \"{note}\"") \
                != QMessageBox.Yes:
            return
        url, token = self.settings["orders_url"], self.settings["admin_token"]
        self._run(lambda: actions.reject(o["order_id"], note, url, token), f"Rejected {o['order_id']}")
        self.reject_note.clear()

    # ----- make key -----
    def _make_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        lay.addWidget(label("Make a key", "PageTitle"))
        lay.addWidget(label("For orders that came by email or WhatsApp. Paste the buyer's Machine ID.", "Muted"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.mk_machine = mono(edit("Machine ID, like AB12-CD34-EF56-7890"))
        self.mk_plan = QComboBox()
        self.mk_plan.addItems(["Monthly (Rs 1,000, 30 days)", "Lifetime (Rs 10,000, never expires)"])
        self.mk_plan.setStyleSheet(TABLE_CSS)
        self.mk_current = edit("Current expiry if renewing early, like 2027-02-09 (optional)")
        self.mk_name = edit("Buyer name (optional)")
        self.mk_email = edit("Buyer email (optional)")
        for r, (k, w) in enumerate([("Machine ID", self.mk_machine), ("Plan", self.mk_plan),
                                    ("Renewing", self.mk_current), ("Name", self.mk_name), ("Email", self.mk_email)]):
            grid.addWidget(label(k, "Key"), r, 0)
            grid.addWidget(w, r, 1)
        lay.addLayout(grid)
        make = Button("Make Key", "primary")
        make.clicked.connect(self._make)
        lay.addWidget(make, 0, Qt.AlignLeft)
        self.mk_out = mono(QPlainTextEdit())
        self.mk_out.setReadOnly(True)
        self.mk_out.setFixedHeight(150)
        self.mk_out.setStyleSheet(f"QPlainTextEdit {{ background: {theme.FIELD}; border: 1px solid {theme.BORDER_2};"
                                  " border-radius: 6px; padding: 6px; }")
        lay.addWidget(self.mk_out)
        row = QHBoxLayout()
        self.copy_key = Button("Copy Key", "secondary")
        self.copy_key.clicked.connect(lambda: QGuiApplication.clipboard().setText(self._last_key or ""))
        self.copy_mail = Button("Copy Email Text", "secondary")
        self.copy_mail.clicked.connect(lambda: QGuiApplication.clipboard().setText(self._last_mail or ""))
        row.addWidget(self.copy_key)
        row.addWidget(self.copy_mail)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        self._last_key = self._last_mail = None
        self.copy_key.setEnabled(False)
        self.copy_mail.setEnabled(False)
        return page

    def _make(self):
        try:
            machine = normalize(self.mk_machine.text())
        except ValueError as exc:
            QMessageBox.warning(self, APP_NAME, str(exc))
            return
        plan = "monthly" if self.mk_plan.currentIndex() == 0 else "lifetime"
        order = {"plan": plan, "current_expiry": self.mk_current.text().strip(), "machine_id": machine}
        expires = actions.expiry_for(order)
        key, key_id = signing.issue(self.private, machine, plan, expires, name=self.mk_name.text().strip(),
                                    email=self.mk_email.text().strip())
        until = "Never expires" if plan == "lifetime" else f"Valid until {expires:%d %b %Y}"
        self._last_key = key
        name = self.mk_name.text().strip() or "there"
        self._last_mail = (f"Hi {name},\n\nThank you for buying CrispClip {'Lifetime' if plan == 'lifetime' else 'Monthly'}. "
                           f"{until}.\n\nYour license key:\n\n{key}\n\nOpen CrispClip > Buy License > I Have a Key, "
                           f"paste the key and click Activate. No internet needed.\n\nCrispClip By FastAli")
        self.mk_out.setPlainText(f"{key}\n\n{key_id} · {until} · Machine {machine}")
        self.copy_key.setEnabled(True)
        self.copy_mail.setEnabled(True)
        self.status.setText(f"Made {key_id}")

    # ----- issued keys -----
    def _issued_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(label("Issued keys", "PageTitle"))
        head.addStretch(1)
        cancel = Button("Cancel Key", "danger")
        cancel.clicked.connect(self._cancel)
        head.addWidget(cancel)
        lay.addLayout(head)
        self.issued = QTableWidget(0, 7)
        self.issued.setHorizontalHeaderLabels(["Issued", "Key ID", "Plan", "Valid until", "Name", "Email", "Status"])
        self.issued.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.issued.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.issued.verticalHeader().setVisible(False)
        self.issued.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.issued.setStyleSheet(TABLE_CSS)
        lay.addWidget(self.issued, 1)
        lay.addWidget(label("Cancelled and moved keys are published to your website automatically; apps check "
                            "once a day when online.", "Faint", wrap=True))
        return page

    def _fill_issued(self):
        rows = list(reversed(signing.read_log()))
        self.issued.setRowCount(len(rows))
        for r, row in enumerate(rows):
            vals = [row["issued_at"].replace("T", " ")[:16], row["key_id"], row["plan"].title(), row["expires"],
                    row["name"], row["email"], row["status"].title()]
            for c, val in enumerate(vals):
                self.issued.setItem(r, c, QTableWidgetItem(val))

    def _cancel(self):
        sel = self.issued.selectionModel().selectedRows()
        if not sel:
            return
        key_id = self.issued.item(sel[0].row(), 1).text()
        if QMessageBox.question(self, APP_NAME, f"Cancel {key_id}? CrispClip stops working with it once the "
                                "website is published.") != QMessageBox.Yes:
            return
        signing.mark_cancelled(key_id)
        self._fill_issued()
        repo = self.settings.get("site_repo", "")
        self.status.setText(f"Cancelling {key_id}…")
        self._run(lambda: f"{key_id} cancelled. " + signing.publish_revoked(revoked_add=key_id, site_repo=repo), "")

    # ----- settings -----
    def _settings_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        lay.addWidget(label("Settings", "PageTitle"))
        lay.addWidget(label("From your order sheet (see server/SETUP.md). Saved only on this computer.", "Muted"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.s_url = edit("Order sheet Web app URL")
        self.s_url.setText(self.settings.get("orders_url", ""))
        self.s_token = edit("Admin token", password=True)
        self.s_token.setText(self.settings.get("admin_token", ""))
        self.s_repo = edit("Website folder (crispclip-site)")
        self.s_repo.setText(self.settings.get("site_repo", ""))
        pick = Button("Choose…", "secondary")
        pick.clicked.connect(self._pick_repo)
        repo_row = QHBoxLayout()
        repo_row.addWidget(self.s_repo, 1)
        repo_row.addWidget(pick)
        for r, (k, w) in enumerate([("Order sheet URL", self.s_url), ("Admin token", self.s_token)]):
            grid.addWidget(label(k, "Key"), r, 0)
            grid.addWidget(w, r, 1)
        grid.addWidget(label("Website folder", "Key"), 2, 0)
        grid.addLayout(repo_row, 2, 1)
        lay.addLayout(grid)
        save = Button("Save", "primary")
        save.clicked.connect(self._save_settings)
        lay.addWidget(save, 0, Qt.AlignLeft)
        lay.addSpacing(10)
        box, bl = panel(16, 8)
        bl.addWidget(label("Signing key", "PanelTitle"))
        bl.addWidget(label("Only this key can make licenses CrispClip accepts. Back it up and keep it private.",
                           "Muted", wrap=True))
        bl.addWidget(PropertyList([("Stored in", signing.data_dir()),
                                   ("Public key", signing.public_key_b64(self.private))], key_width=110))
        match = signing.public_key_b64(self.private) == shop_config.load().get("public_key")
        warn = label("Matches the public key built into CrispClip." if match else
                     "Doesn't match the public key in crispclip/store_config.json. Keys made here won't activate.",
                     wrap=True)
        warn.setStyleSheet(f"color: {theme.LEVEL_COLORS['good' if match else 'problem']};")
        bl.addWidget(warn)
        backup = Button("Back Up Signing Key…", "secondary")
        backup.clicked.connect(self._backup)
        bl.addWidget(backup, 0, Qt.AlignLeft)
        lay.addWidget(box)
        lay.addStretch(1)
        return page

    def _pick_repo(self):
        path = QFileDialog.getExistingDirectory(self, "Website folder", os.path.expanduser("~"))
        if path:
            self.s_repo.setText(path)

    def _save_settings(self):
        self.settings = {"orders_url": self.s_url.text().strip(), "admin_token": self.s_token.text().strip(),
                         "site_repo": self.s_repo.text().strip()}
        signing.save_settings(self.settings)
        self.status.setText("Settings saved")
        if self._server_ready():
            self.refresh_orders()

    def _backup(self):
        dest, _ = QFileDialog.getSaveFileName(self, "Back Up Signing Key",
                                              os.path.join(os.path.expanduser("~"), "crispclip-signing-key.pem"))
        if dest:
            signing.export_backup(dest)
            self.status.setText(f"Signing key backed up to {dest}")


def main() -> int:
    from crispclip import net
    net.setup()  # HTTPS certificates for the order sheet
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    app.setFont(theme.app_font())
    app.setStyleSheet(theme.STYLESHEET + theme.extra_stylesheet())
    win = KeyMakerWindow()
    win.show()
    return app.exec()
