"""Buy License: choose a plan, pay by bank transfer, send the order, activate the key."""

from __future__ import annotations

import os
import threading
import urllib.parse
from datetime import date

from PySide6.QtCore import QLocale, QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPlainTextEdit, QVBoxLayout, QWidget)

from ..licensing import config, orders, pricing
from ..licensing.manager import LicenseError, LicenseManager, MoveNeeded, Status, monthly_expiry
from . import theme
from .widgets import Button, FadeStack, SmoothProgress, StatusIcon, label, separator

MAX_SCREENSHOT_MB = 5


def local_currency() -> str:
    code = QLocale.system().currencySymbol(QLocale.CurrencyIsoCode)
    return code or "USD"


class PlanCard(QFrame):
    clicked = Signal(str)

    def __init__(self, key: str, title: str, price: str, per: str, estimate: str | None, blurb: str):
        super().__init__()
        self.key = key
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(f"{title} plan, {price} {per}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        top = QHBoxLayout()
        self.radio = QLabel()
        self.radio.setFixedSize(16, 16)
        top.addWidget(self.radio)
        top.addSpacing(4)
        top.addWidget(label(title, "Strong"))
        top.addStretch(1)
        lay.addLayout(top)
        p = QLabel(f"<span style='font-size:20px; font-weight:600'>{price}</span>"
                   f"<span style='color:{theme.MUTED}'>  {per}</span>")
        lay.addWidget(p)
        if estimate:
            lay.addWidget(label(estimate, "Faint"))
        lay.addWidget(label(blurb, "Muted", wrap=True))
        self.set_selected(False)

    def set_selected(self, on: bool):
        border = theme.ACCENT if on else theme.BORDER_2
        self.setStyleSheet(f"PlanCard {{ background: {theme.PANEL_2 if on else theme.PANEL}; border: 1px solid {border};"
                           " border-radius: 8px; }")
        self.radio.setStyleSheet(f"border: 2px solid {border}; border-radius: 8px;"
                                 f"background: {theme.ACCENT if on else 'transparent'};")

    def mousePressEvent(self, e):
        self.clicked.emit(self.key)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.clicked.emit(self.key)
        else:
            super().keyPressEvent(e)


class CopyRow(QWidget):
    """Label, value and a Copy button that briefly confirms."""

    def __init__(self, key: str, value: str, copy: bool = True, mono: bool = False, copy_value: str | None = None):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(10)
        k = label(key, "Key")
        k.setFixedWidth(110)
        lay.addWidget(k)
        self.value = label(value, "Value", selectable=True)
        if mono:
            f = QFont("Menlo")
            f.setStyleHint(QFont.Monospace)
            f.setPixelSize(13)
            self.value.setFont(f)
        lay.addWidget(self.value, 1)
        if copy:
            self.button = Button("Copy", "ghost")
            self.button.setAccessibleName(f"Copy {key}")
            self.button.clicked.connect(lambda: self._copy(copy_value if copy_value is not None else value))
            lay.addWidget(self.button)

    def _copy(self, value: str):
        QGuiApplication.clipboard().setText(value)
        self.button.setText("Copied")
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1400, lambda: self.button.setText("Copy"))


class LicenseDetails(QWidget):
    """Which license this computer has: plan, status, end date, days left, key ID (partly hidden), Machine ID."""

    def __init__(self, manager: LicenseManager):
        super().__init__()
        self.m = manager
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.icon = StatusIcon("good", 20)
        self.title = label("", "PageTitle")
        head.addWidget(self.icon)
        head.addWidget(self.title)
        head.addStretch(1)
        lay.addLayout(head)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        lay.addLayout(self.rows)
        self.bar = SmoothProgress()
        self.bar.setAccessibleName("Days left")
        lay.addSpacing(2)
        lay.addWidget(self.bar)
        self.bar_text = label("", "Faint")
        lay.addWidget(self.bar_text)
        self.note = label("", "Muted", wrap=True)
        lay.addWidget(self.note)
        self.refresh()

    def refresh(self) -> Status:
        while self.rows.count():
            w = self.rows.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        s = self.m.status()
        today = date.today()
        level, title = {
            "active": ("good", f"{s.plan_name} license"),
            "expired": ("problem", "Monthly license ended"),
            "moved": ("warning", "License moved to another computer"),
            "revoked": ("problem", "License cancelled"),
            "clock": ("warning", "Check your computer's date and time"),
        }.get(s.kind, ("info", "Free trial"))
        self.icon.setPixmap(theme.status_pixmap(level, 20))
        self.title.setText(title)
        if s.kind == "active":
            state = "Active" if s.plan == "lifetime" else f"Active · {s.days_text}"
        elif s.kind == "expired":
            state = f"Ended on {s.expires:%d %b %Y}"
        elif s.kind == "moved":
            state = "Now on another computer"
        elif s.kind == "revoked":
            state = "Cancelled"
        elif s.kind == "clock":
            state = "Can't be checked until the date is right"
        else:
            state = f"{s.trial_left} of 3 free exports left" if s.trial_left else "Free exports used"
        rows = [("Plan", s.plan_name), ("Status", state)]
        if s.plan:
            rows.append(("Valid until", "Never expires" if s.plan == "lifetime" else f"{s.expires:%d %b %Y}"))
        activated = self.m.activated_on() if s.key_id else None
        if activated:
            rows.append(("Activated", f"{activated:%d %b %Y}"))
        if s.key_id:
            rows.append(("Key ID", s.masked_key_id))
        for k, v in rows:
            self.rows.addWidget(CopyRow(k, v, copy=False, mono=k == "Key ID"))
        self.rows.addWidget(CopyRow("Machine ID", self.m.machine_id, mono=True))

        monthly_active = s.kind == "active" and s.plan == "monthly" and s.days_left is not None
        self.bar.setVisible(monthly_active)
        self.bar_text.setVisible(monthly_active)
        if monthly_active:
            days = max(s.days_left, 0)
            self.bar.setValue(int(min(days, 30) / 30 * 1000))
            self.bar_text.setText(f"{days} of 30 days left" if days <= 30 else
                                  f"{days} days left, including an early renewal")
        if monthly_active:
            note = ("Renew any time: each renewal adds 30 days on top of the days you have left. Renewing today "
                    f"makes it valid until {monthly_expiry(s.expires, today):%d %b %Y}.")
        elif s.kind == "active":
            note = "Paid once, never expires. Works offline on this computer."
        elif s.kind == "expired":
            note = "Renew to keep exporting. A renewal gives you 30 days from today."
        elif s.kind == "moved":
            note = "This license now works on your other computer. Buy a license for this one, or move it back."
        elif s.kind == "revoked":
            note = "Contact us if you think this is a mistake."
        else:
            note = "Free exports are counted per computer. Buy a license to keep exporting; it works offline."
        self.note.setText(note)
        return s


def show_move_help(parent, manager: LicenseManager) -> None:
    """How to move this computer's license to a new computer."""
    box = QMessageBox(parent)
    box.setWindowTitle("Move to Another Computer")
    box.setText("Move your license to a new computer")
    box.setInformativeText(
        "1. Install CrispClip on the new computer.\n"
        "2. There, open Settings > License > Enter Key, and paste this computer's license key "
        "(it's also in your purchase email).\n"
        "3. CrispClip sends a move request. We check it and email a key for the new computer.\n\n"
        "Your plan and end date stay the same. This computer stops using the license the next time it's online.")
    copy = box.addButton("Copy License Key", QMessageBox.ActionRole) if manager.key_text() else None
    box.addButton(QMessageBox.Close)
    box.exec()
    if copy is not None and box.clickedButton() is copy:
        QGuiApplication.clipboard().setText(manager.key_text() or "")


class _Bridge(QObject):
    submitted = Signal(str)
    submitFailed = Signal(str)
    moveSent = Signal(str)
    moveFailed = Signal(str)
    checked = Signal(dict)
    checkFailed = Signal(str)


def field(placeholder: str) -> QLineEdit:
    edit = QLineEdit()
    edit.setObjectName("Path")
    edit.setPlaceholderText(placeholder)
    edit.setAccessibleName(placeholder)
    return edit


class LicenseDialog(QDialog):
    activated = Signal(object)

    def __init__(self, manager: LicenseManager, parent=None, start: str | None = None):
        super().__init__(parent)
        self.m = manager
        self.cfg = config.load()
        self.plan = self.cfg.get("default_plan", "monthly")
        self.currency = local_currency()
        self.rates = pricing.load_rates(refresh=False)
        self.bridge = _Bridge()
        self.bridge.submitted.connect(self._on_submitted)
        self.bridge.submitFailed.connect(self._on_submit_failed)
        self.bridge.checked.connect(self._on_checked)
        self.bridge.checkFailed.connect(lambda msg: self.sent_status.setText(msg))
        self.bridge.moveSent.connect(self._on_move_sent)
        self.bridge.moveFailed.connect(self._on_move_failed)
        self.move_license = None
        self.move_key = ""
        self.setWindowTitle("CrispClip License")
        self.setMinimumWidth(560)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 18)
        self.stack = FadeStack()
        root.addWidget(self.stack)
        self.pages = {name: build() for name, build in (
            ("plans", self._plans_page), ("pay", self._pay_page), ("details", self._details_page),
            ("sent", self._sent_page), ("activate", self._activate_page), ("active", self._active_page),
            ("move", self._move_page))}
        for page in self.pages.values():
            self.stack.addWidget(page)
        status = self.m.status()
        has_key = status.kind in ("active", "expired", "moved", "revoked", "clock")
        if start is None:
            start = "sent" if self.m.pending_order() else ("active" if has_key else "plans")
        if start == "sent" and self.m.pending_order():
            self._show_pending(self.m.pending_order())
        if status.kind == "expired":
            self.plan = "monthly"
        if start in ("renew", "upgrade"):
            self.plan, start = ("monthly" if start == "renew" else "lifetime"), "plans"
        self._select(self.plan)
        self._prepare(start)
        self.stack.setCurrentWidget(self.pages[start])

    # ----- helpers -----
    def _prepare(self, name: str):
        if name == "active":
            self._fill_active()
        elif name == "plans":
            self.trial_label.setText(self._trial_line())
            self.plans_back.setVisible(self.m.status().kind in ("active", "expired", "moved", "revoked"))

    def _go(self, name: str):
        self._prepare(name)
        self.stack.fade_to(self.pages[name])

    def renew(self):
        self._select("monthly")
        self._go("plans")

    def upgrade(self):
        self._select("lifetime")
        self._go("plans")

    @staticmethod
    def _page(title: str, subtitle: str = "") -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(label(title, "PageTitle"))
        if subtitle:
            lay.addWidget(label(subtitle, "Muted", wrap=True))
        lay.addSpacing(4)
        return page, lay

    @staticmethod
    def _buttons(*items) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        for item in items:
            if item is None:
                row.addStretch(1)
            else:
                row.addWidget(item)
        return row

    def _price(self, plan: str | None = None) -> int:
        return config.plan_price(plan or self.plan)

    def _trial_line(self) -> str:
        s = self.m.status()
        if s.kind == "active" and s.plan == "monthly":
            renewed = monthly_expiry(s.expires, date.today())
            return (f"Your monthly license has {s.days_text} (until {s.expires:%d %b %Y}). Renewing adds 30 days: "
                    f"valid until {renewed:%d %b %Y}. Or switch to Lifetime and never renew.")
        if s.kind == "active":
            return "You have a Lifetime license on this computer."
        if s.kind == "moved":
            return "This computer's license was moved to another computer. Buy a license to export here."
        if s.kind == "trial":
            return f"You have {s.trial_left} of 3 free exports left. Buy a license to keep exporting."
        if s.kind == "expired":
            return f"Your monthly license ended on {s.expires:%d %b %Y}. Renew to keep exporting."
        if s.kind == "revoked":
            return "This computer's license was cancelled. Contact us if that's a mistake."
        return "You've used your 3 free exports. Buy a license to keep exporting."

    # ----- plans -----
    def _plans_page(self) -> QWidget:
        page, lay = self._page("Get CrispClip", self._trial_line())
        self.trial_label = lay.itemAt(1).widget()
        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards = {}
        for col, key in enumerate(("monthly", "lifetime")):
            plan = config.plans()[key]
            price = config.format_pkr(plan["price"])
            per = "per month" if key == "monthly" else "one time"
            blurb = ("Renew every 30 days. Works offline." if key == "monthly"
                     else "Pay once. Never expires. Works offline.")
            card = PlanCard(key, plan["name"], price, per, pricing.estimate(plan["price"], self.currency, self.rates),
                            blurb)
            card.clicked.connect(self._select)
            grid.addWidget(card, 0, col)
            self.cards[key] = card
        lay.addLayout(grid)
        lay.addWidget(label("Each license works on one computer. Prices are in Pakistani rupees.", "Faint"))
        lay.addStretch(1)
        self.plans_back = Button("Back", "ghost")
        self.plans_back.clicked.connect(lambda: self._go("active"))
        have = Button("I Have a Key", "ghost")
        have.clicked.connect(lambda: self._go("activate"))
        cont = Button("Continue", "primary")
        cont.clicked.connect(lambda: (self._fill_pay(), self._go("pay")))
        cont.setDefault(True)
        lay.addLayout(self._buttons(self.plans_back, have, None, cont))
        return page

    def _select(self, key: str):
        self.plan = key
        for k, card in self.cards.items():
            card.set_selected(k == key)

    # ----- pay -----
    def _pay_page(self) -> QWidget:
        page = QWidget()
        self.pay_layout = QVBoxLayout(page)
        self.pay_layout.setContentsMargins(0, 0, 0, 0)
        self.pay_layout.setSpacing(10)
        return page

    def _fill_pay(self):
        lay = self.pay_layout
        while lay.count():
            item = lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                while item.layout().count():
                    w = item.layout().takeAt(0).widget()
                    if w:
                        w.hide()
                        w.deleteLater()
        pay = self.cfg["payment"]
        amount = self._price()
        lay.addWidget(label(f"Pay {config.format_pkr(amount)}", "PageTitle"))
        lay.addWidget(label("Send the exact amount by bank transfer, NayaPay, Raast or any banking app.", "Muted", wrap=True))
        lay.addSpacing(4)
        box = QFrame()
        box.setObjectName("Panel")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(14, 10, 14, 10)
        bl.setSpacing(2)
        bl.addWidget(CopyRow("Bank", pay["bank"], copy=False))
        bl.addWidget(separator())
        bl.addWidget(CopyRow("Account title", pay["account_title"]))
        bl.addWidget(separator())
        iban_ok = config.is_set(pay.get("iban"))
        bl.addWidget(CopyRow("IBAN", pay["iban"] if iban_ok else "Not set up yet", copy=iban_ok, mono=True))
        bl.addWidget(separator())
        bl.addWidget(CopyRow("Amount", config.format_pkr(amount), copy_value=str(amount)))
        lay.addWidget(box)
        est = pricing.estimate(amount, self.currency, self.rates)
        if est:
            lay.addWidget(label(f"Paying from abroad? Send {config.format_pkr(amount)} in PKR; your bank converts it "
                                f"({est}).", "Faint", wrap=True))
        if not iban_ok:
            warn = label("Payment details aren't set up in this copy of CrispClip yet.", wrap=True)
            warn.setStyleSheet(f"color: {theme.LEVEL_COLORS['warning']};")
            lay.addWidget(warn)
        lay.addStretch(1)
        back = Button("Back", "ghost")
        back.clicked.connect(lambda: self._go("plans"))
        paid = Button("I've Paid", "primary")
        paid.clicked.connect(lambda: self._go("details"))
        lay.addLayout(self._buttons(back, None, paid))

    # ----- details -----
    def _details_page(self) -> QWidget:
        page, lay = self._page("Send your order",
                               "We'll check the payment and email your key. It works only on this computer.")
        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        self.name = field("Your name")
        self.email = field("Email (we send the key here)")
        self.phone = field("WhatsApp number (optional)")
        self.txn = field("Transaction ID or reference")
        rows = [("Name", self.name), ("Email", self.email), ("WhatsApp", self.phone), ("Payment ref.", self.txn)]
        for r, (k, w) in enumerate(rows):
            form.addWidget(label(k, "Key"), r, 0)
            form.addWidget(w, r, 1)
        shot_row = QHBoxLayout()
        self.shot_label = label("No screenshot chosen (optional)", "Faint")
        self.shot_path = None
        choose = Button("Choose…", "secondary")
        choose.clicked.connect(self._choose_shot)
        shot_row.addWidget(self.shot_label, 1)
        shot_row.addWidget(choose)
        form.addWidget(label("Screenshot", "Key"), 4, 0)
        form.addLayout(shot_row, 4, 1)
        lay.addLayout(form)
        lay.addWidget(separator())
        lay.addWidget(CopyRow("Machine ID", self.m.machine_id, mono=True))
        lay.addWidget(label("Your Machine ID is sent with the order, so the key works on this computer.", "Faint", wrap=True))
        self.details_error = label("", wrap=True)
        self.details_error.setStyleSheet(f"color: {theme.LEVEL_COLORS['problem']};")
        lay.addWidget(self.details_error)
        lay.addStretch(1)
        back = Button("Back", "ghost")
        back.clicked.connect(lambda: self._go("pay"))
        email = Button("Email Instead", "secondary")
        email.clicked.connect(self._email_order)
        self.submit_btn = Button("Submit Order", "primary")
        self.submit_btn.clicked.connect(self._submit)
        if not config.is_set(self.cfg.get("orders_url")):
            self.submit_btn.setVisible(False)
            email.variant = "primary"
        if not config.is_set(self.cfg.get("support_email")):
            email.setVisible(False)
        lay.addLayout(self._buttons(back, None, email, self.submit_btn))
        return page

    def _choose_shot(self):
        path, _ = QFileDialog.getOpenFileName(self, "Payment Screenshot", os.path.expanduser("~"),
                                              "Images (*.png *.jpg *.jpeg *.webp *.heic);;All files (*)")
        if not path:
            return
        if os.path.getsize(path) > MAX_SCREENSHOT_MB * 1024 * 1024:
            self.details_error.setText("That image is larger than 5 MB. Choose a smaller one.")
            return
        self.shot_path = path
        self.shot_label.setText(os.path.basename(path))

    def _validate(self) -> str | None:
        if len(self.name.text().strip()) < 2:
            return "Enter your name."
        e = self.email.text().strip()
        if "@" not in e or "." not in e.split("@")[-1]:
            return "Enter a valid email address. Your key is sent there."
        if len(self.txn.text().strip()) < 3 and not self.shot_path:
            return "Add the payment reference or a screenshot, so we can find your payment."
        return None

    def _order_text(self) -> str:
        expiry = self.m.current_expiry()
        lines = [f"Plan: {config.plans()[self.plan]['name']} ({config.format_pkr(self._price())})",
                 f"Machine ID: {self.m.machine_id}",
                 f"Name: {self.name.text().strip()}",
                 f"Email: {self.email.text().strip()}",
                 f"WhatsApp: {self.phone.text().strip()}",
                 f"Payment reference: {self.txn.text().strip()}"]
        if expiry:
            lines.append(f"Current license ends: {expiry.isoformat()}")
        return "\n".join(lines)

    def _email_order(self):
        problem = self._validate()
        if problem:
            self.details_error.setText(problem)
            return
        subject = f"CrispClip {config.plans()[self.plan]['name']} license order"
        body = self._order_text() + "\n\n(Please attach your payment screenshot.)"
        url = (f"mailto:{self.cfg['support_email']}?subject={urllib.parse.quote(subject)}"
               f"&body={urllib.parse.quote(body)}")
        QDesktopServices.openUrl(QUrl(url))
        self._show_pending({"order_id": "by email", "plan": self.plan, "via": "email"})
        self._go("sent")

    def _submit(self):
        problem = self._validate()
        if problem:
            self.details_error.setText(problem)
            return
        self.details_error.setText("")
        self.submit_btn.setEnabled(False)
        self.submit_btn.setText("Sending…")
        expiry = self.m.current_expiry()
        args = dict(name=self.name.text(), email=self.email.text(), phone=self.phone.text(), plan=self.plan,
                    amount_pkr=self._price(), machine_id=self.m.machine_id, transaction_id=self.txn.text(),
                    current_expiry=expiry.isoformat() if expiry else None, screenshot_path=self.shot_path)
        url = self.cfg["orders_url"]

        def work():
            try:
                self.bridge.submitted.emit(orders.submit(url, **args))
            except Exception as exc:  # noqa: BLE001 - shown to the user
                self.bridge.submitFailed.emit(str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _on_submit_failed(self, message: str):
        self.submit_btn.setEnabled(True)
        self.submit_btn.setText("Submit Order")
        self.details_error.setText(message)

    def _on_submitted(self, order_id: str):
        order = {"order_id": order_id, "plan": self.plan, "via": "sheet"}
        self.m.set_pending_order(order)
        self._show_pending(order)
        self._go("sent")

    # ----- sent -----
    def _sent_page(self) -> QWidget:
        page, lay = self._page("Order received")
        self.sent_title = lay.itemAt(0).widget()
        self.sent_text = label("", "Muted", wrap=True)
        lay.addWidget(self.sent_text)
        self.sent_status = label("", wrap=True)
        self.sent_status.setStyleSheet(f"color: {theme.LEVEL_COLORS['info']};")
        lay.addWidget(self.sent_status)
        lay.addStretch(1)
        have = Button("Enter Key", "ghost")
        have.clicked.connect(lambda: self._go("activate"))
        self.check_btn = Button("Check Now", "secondary")
        self.check_btn.clicked.connect(self.check_now)
        done = Button("Done", "primary")
        done.clicked.connect(self.accept)
        lay.addLayout(self._buttons(have, None, self.check_btn, done))
        return page

    def _show_pending(self, order: dict):
        via_email = order.get("via") == "email"
        self.check_btn.setVisible(not via_email)
        self.sent_title.setText("Move request sent" if order.get("move") else "Order received")
        if via_email:
            self.sent_text.setText("Your email app opened with the order details. Attach your payment screenshot "
                                   "and send it. When the key arrives, click Enter Key and paste it.")
        elif order.get("move"):
            self.sent_text.setText(f"Move request {order['order_id']}. We'll check it and email a key for this "
                                   "computer, usually within a few hours. CrispClip also checks each time it opens "
                                   "and activates the key automatically.")
        else:
            self.sent_text.setText(f"Order {order['order_id']}. We'll check your payment and email your key, "
                                   "usually within a few hours. CrispClip also checks for your key each time it "
                                   "opens and activates it automatically.")

    def check_now(self):
        order = self.m.pending_order()
        if not order or order.get("via") == "email":
            return
        self.sent_status.setText("Checking…")
        url = self.cfg["orders_url"]

        def work():
            try:
                self.bridge.checked.emit(orders.status(url, order["order_id"], self.m.machine_id))
            except Exception as exc:  # noqa: BLE001
                self.bridge.checkFailed.emit(str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _on_checked(self, result: dict):
        if result["status"] == "sent" and result["key"]:
            try:
                status = self.m.activate(result["key"])
            except LicenseError as exc:
                self.sent_status.setText(str(exc))
                return
            self.activated.emit(status)
            self._go("active")
        elif result["status"] == "rejected":
            self.m.set_pending_order(None)
            self.sent_status.setText("This order couldn't be confirmed" + (f": {result['note']}" if result["note"] else ".")
                                     + " Contact us if you've paid.")
        else:
            self.sent_status.setText("Not ready yet. We'll email your key as soon as the payment is confirmed.")

    # ----- activate -----
    def _activate_page(self) -> QWidget:
        page, lay = self._page("Enter your license key", "Paste the key from your email. No internet needed.")
        self.key_edit = QPlainTextEdit()
        self.key_edit.setPlaceholderText("CRISP-…")
        self.key_edit.setAccessibleName("License key")
        f = QFont("Menlo")
        f.setStyleHint(QFont.Monospace)
        f.setPixelSize(12)
        self.key_edit.setFont(f)
        self.key_edit.setFixedHeight(96)
        self.key_edit.setStyleSheet(f"QPlainTextEdit {{ background: {theme.FIELD}; border: 1px solid {theme.BORDER_2};"
                                    " border-radius: 6px; padding: 6px; }")
        lay.addWidget(self.key_edit)
        lay.addWidget(CopyRow("Machine ID", self.m.machine_id, mono=True))
        lay.addWidget(label("Moving from another computer? Paste that computer's key: CrispClip offers to move the "
                            "license here.", "Faint", wrap=True))
        self.key_error = label("", wrap=True)
        self.key_error.setStyleSheet(f"color: {theme.LEVEL_COLORS['problem']};")
        lay.addWidget(self.key_error)
        lay.addStretch(1)
        back = Button("Back", "ghost")
        back.clicked.connect(lambda: self._go("plans"))
        go = Button("Activate", "primary")
        go.clicked.connect(self._activate)
        lay.addLayout(self._buttons(back, None, go))
        return page

    def _activate(self):
        try:
            status = self.m.activate(self.key_edit.toPlainText())
        except MoveNeeded as exc:
            if exc.license.is_expired(date.today()):
                self.key_error.setText(f"This monthly license ended on {exc.license.expires:%d %b %Y}, so it can't "
                                       "be moved. Buy or renew a license instead.")
                return
            self.key_error.setText("")
            self.move_license, self.move_key = exc.license, exc.key_text
            self._fill_move()
            self._go("move")
            return
        except LicenseError as exc:
            self.key_error.setText(str(exc))
            return
        self.key_error.setText("")
        self.activated.emit(status)
        self._go("active")

    # ----- active -----
    def _active_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.details = LicenseDetails(self.m)
        lay.addWidget(self.details)
        lay.addStretch(1)
        enter = Button("Enter Key", "ghost")
        enter.clicked.connect(lambda: self._go("activate"))
        self.move_btn = Button("Move to Another Computer…", "ghost")
        self.move_btn.clicked.connect(lambda: show_move_help(self, self.m))
        self.upgrade_btn = Button("Upgrade to Lifetime", "secondary")
        self.upgrade_btn.clicked.connect(self.upgrade)
        self.renew_btn = Button("Renew", "secondary")
        self.renew_btn.clicked.connect(self.renew)
        self.buy_btn = Button("Buy License", "primary")
        self.buy_btn.clicked.connect(lambda: self._go("plans"))
        self.close_btn = Button("Close", "primary")
        self.close_btn.clicked.connect(self.accept)
        lay.addLayout(self._buttons(enter, self.move_btn, None, self.upgrade_btn, self.renew_btn, self.buy_btn,
                                    self.close_btn))
        return page

    def _fill_active(self):
        s: Status = self.details.refresh()
        monthly = s.plan == "monthly" and s.kind in ("active", "expired")
        self.renew_btn.setVisible(monthly)
        self.renew_btn.variant = "primary" if s.kind == "expired" else "secondary"
        self.upgrade_btn.setVisible(monthly)
        self.move_btn.setVisible(s.kind == "active")
        self.buy_btn.setVisible(s.kind in ("moved", "revoked"))
        self.close_btn.setVisible(s.kind not in ("moved", "revoked", "expired"))

    # ----- move a license here -----
    def _move_page(self) -> QWidget:
        page, lay = self._page("Move your license to this computer")
        self.move_text = label("", "Muted", wrap=True)
        lay.addWidget(self.move_text)
        self.move_rows = QVBoxLayout()
        lay.addLayout(self.move_rows)
        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        self.move_name = field("Your name")
        self.move_email = field("The email you used to buy")
        for r, (k, w) in enumerate([("Name", self.move_name), ("Email", self.move_email)]):
            form.addWidget(label(k, "Key"), r, 0)
            form.addWidget(w, r, 1)
        lay.addLayout(form)
        lay.addWidget(CopyRow("New Machine ID", self.m.machine_id, mono=True))
        self.move_error = label("", wrap=True)
        self.move_error.setStyleSheet(f"color: {theme.LEVEL_COLORS['problem']};")
        lay.addWidget(self.move_error)
        lay.addStretch(1)
        back = Button("Back", "ghost")
        back.clicked.connect(lambda: self._go("activate"))
        self.move_send = Button("Send Move Request", "primary")
        self.move_send.clicked.connect(self._send_move)
        lay.addLayout(self._buttons(back, None, self.move_send))
        return page

    def _fill_move(self):
        lic = self.move_license
        while self.move_rows.count():
            w = self.move_rows.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        plan = "Lifetime" if lic.plan == "lifetime" else "Monthly"
        self.move_text.setText(f"This {plan} license belongs to another computer. We'll check it and email a key "
                               "for this computer. Your plan and end date stay the same, and the other computer "
                               "stops using it the next time it's online.")
        masked = Status("active", plan=lic.plan, key_id=lic.key_id).masked_key_id
        for k, v in (("Plan", plan), ("Valid until", "Never expires" if not lic.expires else f"{lic.expires:%d %b %Y}"),
                     ("Key ID", masked)):
            self.move_rows.addWidget(CopyRow(k, v, copy=False, mono=k == "Key ID"))

    def _send_move(self):
        name, email = self.move_name.text().strip(), self.move_email.text().strip()
        if len(name) < 2:
            self.move_error.setText("Enter your name.")
            return
        if "@" not in email or "." not in email.split("@")[-1]:
            self.move_error.setText("Enter the email you used to buy. Your new key is sent there.")
            return
        if not config.is_set(self.cfg.get("orders_url")):
            self.move_error.setText(f"Email {self.cfg.get('support_email', 'us')} with your key and new Machine ID.")
            return
        self.move_error.setText("")
        self.move_send.setEnabled(False)
        self.move_send.setText("Sending…")
        lic, url = self.move_license, self.cfg["orders_url"]
        args = dict(name=name, email=email, old_key=self.move_key, old_key_id=lic.key_id, plan=lic.plan,
                    expires=lic.expires.isoformat() if lic.expires else None, machine_id=self.m.machine_id)

        def work():
            try:
                self.bridge.moveSent.emit(orders.transfer(url, **args))
            except Exception as exc:  # noqa: BLE001 - shown to the user
                self.bridge.moveFailed.emit(str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _on_move_failed(self, message: str):
        self.move_send.setEnabled(True)
        self.move_send.setText("Send Move Request")
        self.move_error.setText(message)

    def _on_move_sent(self, order_id: str):
        order = {"order_id": order_id, "plan": self.move_license.plan, "via": "sheet", "move": True}
        self.m.set_pending_order(order)
        self._show_pending(order)
        self._go("sent")
