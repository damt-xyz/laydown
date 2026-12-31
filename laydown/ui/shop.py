"""
Buying Laydown, and the free version's daily limit.

Three editions, decided when the app is built (``edition``):

* **free**, the default: what is on GitHub. Nothing to buy, no limit.
* **store**: the Microsoft Store. The app has a price and a trial without an end. The trial
  is the free version, buying the app is the lifetime purchase, and a subscription lifts the
  limit too. Whoever has bought Laydown before therefore has everything already.
* **pretend**: a make-believe shop for trying all of it out, from ``LAYDOWN_SHOP=pretend``.

Someone who has paid must never be held up: nothing is refused until the shop has clearly
said "not paid". The note of today's files is a plain file. It is no lock; the free edition
is one download away.
"""

import datetime
import hashlib
import json
import logging
import os
from enum import Enum
from typing import Callable, List, NamedTuple, Optional, Sequence

from PyQt6 import sip
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from laydown.ui.settings import data_dir

_LOG = logging.getLogger(__name__)

#: How many different jobs a day can be made into a PDF without paying.
FREE_PER_DAY = 3


def edition() -> str:
    """'free', 'store' or 'pretend'. The build script leaves a note beside the program."""
    note = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "edition.txt")
    try:
        with open(note, encoding="ascii") as handle:
            if handle.read().strip() == "store":
                return "store"
    except (OSError, UnicodeDecodeError):
        pass
    return "pretend" if os.environ.get("LAYDOWN_SHOP") == "pretend" else "free"


class Offer(NamedTuple):
    """A way to lift the limit, with the price as the shop writes it in the user's country."""
    id: str
    monthly: bool
    price: str


class Purchase(Enum):
    DONE = "done"
    CANCELLED = "cancelled"
    FAILED = "failed"


class Shop(QObject):
    """What every shop can do. Answers come through callbacks, on the window's thread."""

    changed = pyqtSignal()        # something was bought or ran out while the app is open

    def ask_paid(self, answer: Callable[[Optional[bool]], None]) -> None:
        """Has the user paid? None when the shop cannot tell."""
        raise NotImplementedError

    def ask_offers(self, answer: Callable[[List[Offer]], None]) -> None:
        raise NotImplementedError

    def buy(self, offer: Offer, answer: Callable[[Purchase], None]) -> None:
        raise NotImplementedError

    def close(self) -> None:
        """The window is going away."""


class PretendShop(Shop):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.paid = False

    def ask_paid(self, answer) -> None:
        QTimer.singleShot(0, lambda: answer(self.paid))

    def ask_offers(self, answer) -> None:
        QTimer.singleShot(300, lambda: answer(
            [Offer("once", False, "$29.99"), Offer("month", True, "$3.99")]))

    def buy(self, offer, answer) -> None:
        def done():
            self.paid = True
            answer(Purchase.DONE)
        QTimer.singleShot(300, done)


class MicrosoftStore(Shop):
    """
    Windows answers from its own records, also without a connection; only prices and
    purchases need the internet. Every call is asynchronous: Windows calls back on a thread
    of its own, and ``_arrived`` brings the answer over to the window's.
    """

    _arrived = pyqtSignal(object, object)

    def __init__(self, window_id: int, parent=None):
        super().__init__(parent)
        from winrt.runtime.interop import initialize_with_window
        from winrt.windows.services.store import StoreContext

        self._arrived.connect(lambda act, value: act(value))
        self._store = StoreContext.get_default()
        # The Store's own windows need to know which one they belong to.
        initialize_with_window(self._store, window_id)
        self._token = self._store.add_offline_licenses_changed(lambda *_: self.changed.emit())

    def close(self) -> None:
        try:
            self._store.remove_offline_licenses_changed(self._token)
        except Exception:
            pass
        self._store = None

    def _when_done(self, start: Callable, act: Callable) -> None:
        """Run *start* and give its result to *act*, or None if it fails in any way."""
        def finished(operation, _status) -> None:
            try:
                value = operation.get_results()
            except Exception as exc:
                _LOG.warning("The Store did not answer: %s", exc)
                value = None
            try:
                self._arrived.emit(act, value)
            except RuntimeError:
                pass                             # the window is gone; nobody is waiting

        try:
            start().completed = finished
        except Exception as exc:
            _LOG.warning("The Store could not be asked: %s", exc)
            self._arrived.emit(act, None)

    def ask_paid(self, answer) -> None:
        self._when_done(lambda: self._store.get_app_license_async(),
                        lambda found: answer(paid(found)))

    def ask_offers(self, answer) -> None:
        def with_app(result) -> None:
            app = getattr(result, "product", None)
            offers = [Offer(app.store_id, False, app.price.formatted_price)] if app else []

            def with_more(more) -> None:
                for entry in (getattr(more, "products", None) or {}).values():
                    if any(sku.is_subscription for sku in entry.skus):
                        offers.append(Offer(entry.store_id, True, entry.price.formatted_price))
                answer(offers)

            # Subscriptions are durable add-ons, too.
            self._when_done(
                lambda: self._store.get_associated_store_products_async(["Durable"]), with_more)

        self._when_done(lambda: self._store.get_store_product_for_current_app_async(), with_app)

    def buy(self, offer, answer) -> None:
        def result(bought) -> None:
            name = getattr(getattr(bought, "status", None), "name", "")
            answer({"SUCCEEDED": Purchase.DONE, "ALREADY_PURCHASED": Purchase.DONE,
                    "NOT_PURCHASED": Purchase.CANCELLED}.get(name, Purchase.FAILED))
        self._when_done(lambda: self._store.request_purchase_async(offer.id), result)


def paid(found) -> Optional[bool]:
    """What a Store licence says. None: no licence, or one that says nothing."""
    if found is None:
        return None
    # Valid subscriptions only: the Store takes the others off this list.
    if any(entry.is_active for entry in (found.add_on_licenses or {}).values()):
        return True
    if found.is_trial:
        return False
    # Neither bought nor a trial: not started from the Store.
    return True if found.is_active else None


def open_shop(window_id: int, parent=None) -> Optional[Shop]:
    kind = edition()
    if kind == "pretend":
        return PretendShop(parent)
    if kind == "store":
        try:
            return MicrosoftStore(window_id, parent)
        except Exception as exc:     # no shop means no limit, never no app
            _LOG.error("The Microsoft Store is not available: %s", exc)
    return None


def job_name(paths: Sequence[str]) -> str:
    """
    What makes two jobs the same: their files. Corrected, saved again and imposed again is
    still one job. Hashed, because nobody's file names belong into a note like this.
    """
    joined = "\n".join(os.path.normcase(os.path.abspath(p)) for p in paths)
    return hashlib.sha256(joined.encode("utf-8", "surrogatepass")).hexdigest()[:16]


class DailyLimit(QObject):
    """Three different jobs a day, each as often as you like."""

    changed = pyqtSignal()

    def __init__(self, shop: Shop, path: str = "", today: Callable = datetime.date.today,
                 parent=None):
        super().__init__(parent)
        self.shop = shop
        self._path = path or os.path.join(data_dir(), "today.json")
        self._today = today
        self._bought = False
        self.applies = False                     # the shop has said: not paid
        self._day, self._jobs = self._read()
        shop.changed.connect(self.ask)
        self.ask()

    def ask(self) -> None:
        self.shop.ask_paid(self._on_paid)

    def _on_paid(self, paid_: Optional[bool]) -> None:
        if sip.isdeleted(self):
            return                               # the window was closed before the shop answered
        self.applies = paid_ is False and not self._bought
        self.changed.emit()

    def lift(self) -> None:
        """Paid while the app is open: that counts, even if the shop's books take a moment."""
        self._bought = True
        self.applies = False
        self.changed.emit()

    def _of_today(self) -> List[str]:
        day = self._today().isoformat()
        if self._day != day:
            self._day, self._jobs = day, []
        return self._jobs

    @property
    def left(self) -> int:
        return max(0, FREE_PER_DAY - len(self._of_today()))

    def allows(self, job: str) -> bool:
        return not self.applies or self.left > 0 or job in self._of_today()

    def count(self, job: str) -> None:
        if not self.applies or job in self._of_today():
            return
        self._jobs.append(job)
        try:
            with open(self._path, "w", encoding="utf-8") as handle:
                json.dump({"day": self._day, "jobs": self._jobs}, handle)
        except OSError:
            pass                                 # then it is remembered until the app closes
        self.changed.emit()

    def _read(self):
        try:
            with open(self._path, encoding="utf-8") as handle:
                note = json.load(handle)
            return str(note["day"]), [str(job) for job in note["jobs"]]
        except (OSError, ValueError, KeyError, TypeError):
            return "", []                        # a damaged note is an empty one
