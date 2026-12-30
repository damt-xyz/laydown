"""The window that offers Laydown Unlimited: what is free, what is not, and two prices."""

from typing import List, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
)

from laydown.i18n import tr, trn
from laydown.ui import theme as t
from laydown.ui.components import fit_height
from laydown.ui.icons import lucide
from laydown.ui.shop import FREE_PER_DAY, DailyLimit, Offer, Purchase


class OfferCard(QFrame):
    """One way to pay. The whole card is the button."""

    chosen = pyqtSignal(object)

    def __init__(self, offer: Offer, parent=None):
        super().__init__(parent)
        self.offer = offer
        self.setObjectName("offer")
        colour = t.BORDER if offer.monthly else t.ACCENT
        self.setStyleSheet(
            f"#offer {{ background: {t.RAISED}; border: 1px solid {colour};"
            f" border-radius: {t.RADIUS_LG}px; }}")
        column = QVBoxLayout(self)
        column.setContentsMargins(t.SPACE_5, t.SPACE_5, t.SPACE_5, t.SPACE_5)
        column.setSpacing(0)
        name = QLabel(tr("Monthly") if offer.monthly else tr("Lifetime"))
        name.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_SM}px;")
        column.addWidget(name)
        price = QLabel(tr("{price} a month", price=offer.price) if offer.monthly else offer.price)
        price.setWordWrap(True)
        price.setStyleSheet("font-size: 20px; font-weight: 600;")
        column.addWidget(price)
        column.addSpacing(t.SPACE_3)
        text = QLabel(
            tr("Renews every month until you cancel it in your Microsoft account.")
            if offer.monthly else tr("Pay once. No subscription."))
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeading)
        text.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_XS}px;")
        column.addWidget(text, 1)
        column.addSpacing(t.SPACE_4)
        self.button = QPushButton(tr("Subscribe") if offer.monthly else tr("Buy"))
        self.button.setProperty("accent", not offer.monthly)
        self.button.setFixedHeight(34)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(lambda: self.chosen.emit(self.offer))
        column.addWidget(self.button)


class UnlimitedDialog(QDialog):
    """Accepted once it is paid for."""

    def __init__(self, limit: DailyLimit, parent=None, used_up: bool = False):
        super().__init__(parent)
        self._limit = limit
        self.cards: List[OfferCard] = []
        self.setWindowTitle(tr("Laydown Unlimited"))
        self.setFixedWidth(520)
        column = QVBoxLayout(self)
        column.setContentsMargins(t.SPACE_6, t.SPACE_6, t.SPACE_6, t.SPACE_6)
        column.setSpacing(0)

        title = QLabel(tr("Today's free PDFs are used up") if used_up else tr("Laydown Unlimited"))
        title.setWordWrap(True)
        title.setStyleSheet("font-size: 20px; font-weight: 600;")
        column.addWidget(title)
        column.addSpacing(t.SPACE_2)
        free = trn("You can make {n} PDF a day for free, with every feature.",
                   "You can make {n} PDFs a day for free, with every feature.", FREE_PER_DAY)
        text = QLabel(" ".join((
            free, tr("Making the same file again does not count."),
            tr("Tomorrow you can go on for free.") if used_up else "",
            tr("Laydown Unlimited has no daily limit."))).replace("  ", " "))
        text.setWordWrap(True)
        text.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_SM}px;")
        column.addWidget(text)
        column.addSpacing(t.SPACE_6)

        self._offers = QHBoxLayout()
        self._offers.setSpacing(t.SPACE_4)
        column.addLayout(self._offers)
        self._note = QLabel(tr("Asking the Microsoft Store for the prices…"))
        self._note.setWordWrap(True)
        self._note.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_SM}px;")
        column.addWidget(self._note)
        column.addSpacing(t.SPACE_6)

        row = QHBoxLayout()
        row.setSpacing(t.SPACE_3)
        self.again = QPushButton(tr("I have already paid"))
        self.again.setToolTip(tr("Asks the Microsoft Store again. Use the Microsoft account you "
                                 "bought Laydown with."))
        self.again.clicked.connect(self._check_again)
        row.addWidget(self.again)
        row.addStretch(1)
        later = QPushButton(tr("Not now"))
        later.clicked.connect(self.reject)
        row.addWidget(later)
        for button in (self.again, later):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(32)
        column.addLayout(row)

        self._checking = False
        limit.changed.connect(self._on_limit)
        limit.shop.ask_offers(self._on_offers)

    def _say(self, text: str, problem: bool = False) -> None:
        self._note.setText(text)
        self._note.setStyleSheet(
            f"color: {t.DESTRUCTIVE if problem else t.FG_MUTED}; font-size: {t.TEXT_SM}px;"
            + (f" padding-top: {t.SPACE_4}px;" if self.cards else ""))
        self._note.setVisible(bool(text))
        fit_height(self)

    def _on_offers(self, offers: List[Offer]) -> None:
        for offer in sorted(offers, key=lambda o: o.monthly):
            card = OfferCard(offer)
            card.chosen.connect(self._buy)
            self.cards.append(card)
            self._offers.addWidget(card, 1)
            card.show()                     # or it does not count when the height is worked out
        self._say("" if offers else tr(
            "The Microsoft Store cannot be reached. Check your internet connection and open "
            "this window again."), problem=not offers)

    def _buy(self, offer: Offer) -> None:
        self._enable(False)
        self._say("")
        self._limit.shop.buy(offer, self._on_bought)

    def _enable(self, on: bool) -> None:
        for card in self.cards:
            card.button.setEnabled(on)
        self.again.setEnabled(on)

    def _on_bought(self, result: Purchase) -> None:
        self._enable(True)
        if result is Purchase.DONE:
            self._limit.lift()
            self.accept()
        elif result is Purchase.FAILED:
            self._say(tr("That did not work, and nothing was charged. Try again later."), True)

    def _check_again(self) -> None:
        self._checking = True
        self._enable(False)
        self._limit.ask()

    def _on_limit(self) -> None:
        if not self._checking:
            return
        self._checking = False
        self._enable(True)
        if self._limit.applies:
            self._say(tr("The Microsoft Store has no purchase for this account."), True)
        else:
            self.accept()


class LimitLine(QFrame):
    """Under the button that counts: how many are left today, and the way to more."""

    wanted = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, t.SPACE_3, 0, 0)
        row.setSpacing(t.SPACE_3)
        self._text = QLabel()
        self._text.setWordWrap(True)
        self._text.setStyleSheet(f"color: {t.FG_MUTED}; font-size: {t.TEXT_XS}px;")
        row.addWidget(self._text, 1)
        self.button = QPushButton(tr("Unlimited"))
        self.button.setIcon(lucide("infinity", 14, t.ACCENT))
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setStyleSheet(
            f"QPushButton {{ background: transparent; border: 1px solid transparent; padding: 1px"
            f" 6px; min-height: 18px; color: {t.FG}; font-size: {t.TEXT_XS}px; }}"
            f"QPushButton:hover {{ background: {t.HOVER_WASH}; }}"
            f"QPushButton[keyboardFocus=\"true\"] {{ border-color: {t.ACCENT}; }}")
        self.button.clicked.connect(self.wanted)
        row.addWidget(self.button)
        self.hide()

    def show_limit(self, limit: Optional[DailyLimit]) -> None:
        self.setVisible(limit is not None and limit.applies)
        if limit is not None:
            self._text.setText(trn("{n} free PDF left today", "{n} free PDFs left today",
                                   limit.left))
