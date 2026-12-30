"""
The free version's daily limit. The first rule: nobody who has paid is ever held up.
"""

import datetime
from types import SimpleNamespace

import pytest

from laydown.ui import shop as shop_module
from laydown.ui.shop import (
    FREE_PER_DAY, DailyLimit, Offer, PretendShop, Purchase, Shop, edition, job_name, open_shop,
    paid,
)
from laydown.ui.unlimited import UnlimitedDialog

from tests.helpers import make_source_pdf


class Answers(Shop):
    """A shop that says what it is told to, at once."""

    def __init__(self, says):
        super().__init__()
        self.says, self.offers, self.result = says, [], Purchase.DONE

    def ask_paid(self, answer):
        answer(self.says)

    def ask_offers(self, answer):
        answer(self.offers)

    def buy(self, offer, answer):
        answer(self.result)


@pytest.fixture
def limit(qapp_, tmp_path):
    def make(says=False, day=datetime.date(2027, 1, 4)):
        made = DailyLimit(Answers(says), str(tmp_path / "today.json"), lambda: made.day)
        made.day = day
        return made
    return make


class TestLimit:
    def test_three_a_day_and_the_fourth_is_refused(self, limit):
        it = limit()
        for i in range(FREE_PER_DAY):
            assert it.allows(f"job {i}")
            it.count(f"job {i}")
        assert it.left == 0 and not it.allows("another")

    def test_an_answer_after_the_window_was_closed_is_dropped(self, qapp_, tmp_path):
        from PyQt6 import sip
        it = DailyLimit(Answers(False), str(tmp_path / "today.json"))
        late = it._on_paid
        sip.delete(it)
        late(False)

    def test_the_same_job_again_is_free(self, limit):
        it = limit()
        for _ in range(10):
            it.count("menu")
        assert it.left == FREE_PER_DAY - 1
        it.count("card")
        it.count("book")
        assert it.allows("menu") and not it.allows("poster")

    def test_tomorrow_starts_again(self, limit):
        it = limit()
        for i in range(FREE_PER_DAY):
            it.count(str(i))
        it.day += datetime.timedelta(days=1)
        assert it.left == FREE_PER_DAY and it.allows("another")

    def test_it_is_remembered_when_the_app_is_closed(self, limit):
        limit().count("menu")
        assert limit().left == FREE_PER_DAY - 1

    def test_a_damaged_note_does_no_harm(self, limit, tmp_path):
        (tmp_path / "today.json").write_text("{ not json", encoding="utf-8")
        assert limit().left == FREE_PER_DAY

    @pytest.mark.parametrize("says", [True, None])
    def test_paid_or_unknown_is_never_limited(self, limit, says):
        it = limit(says)
        for i in range(20):
            it.count(str(i))
            assert it.allows(f"more {i}")
        assert not it.applies

    def test_buying_counts_at_once(self, limit):
        it = limit()
        it.lift()
        it.ask()                       # the shop's books are still behind
        assert not it.applies


class TestStoreLicence:
    @staticmethod
    def licence(active=True, trial=False, add_ons=()):
        return SimpleNamespace(is_active=active, is_trial=trial, add_on_licenses={
            str(i): SimpleNamespace(is_active=on) for i, on in enumerate(add_ons)})

    def test_what_the_store_says(self):
        assert paid(self.licence()) is True, "bought, whenever and at whatever price"
        assert paid(self.licence(trial=True)) is False
        assert paid(self.licence(trial=True, add_ons=[True])) is True, "a running subscription"
        assert paid(self.licence(trial=True, add_ons=[False])) is False
        assert paid(self.licence(active=False)) is None
        assert paid(None) is None


class TestEditions:
    def test_only_a_store_build_sells(self, qapp_, monkeypatch):
        monkeypatch.delenv("LAYDOWN_SHOP", raising=False)
        assert edition() == "free" and open_shop(0) is None

    def test_no_store_is_no_limit(self, qapp_, monkeypatch):
        monkeypatch.setattr(shop_module, "edition", lambda: "store")
        monkeypatch.setattr(shop_module, "MicrosoftStore",
                            lambda *_: (_ for _ in ()).throw(OSError("no Store here")))
        assert open_shop(0) is None

    def test_the_note_holds_no_file_names(self):
        assert "secret" not in job_name(["C:/x/secret.pdf"])
        assert job_name(["a.pdf"]) != job_name(["a.pdf", "b.pdf"])


class TestDialog:
    def test_two_prices_as_the_shop_writes_them(self, limit):
        it = limit()
        it.shop.offers = [Offer("m", True, "99,00 Kč"), Offer("a", False, "749,00 Kč")]
        dialog = UnlimitedDialog(it)
        assert [card.offer.monthly for card in dialog.cards] == [False, True]
        dialog.cards[0].button.click()
        assert dialog.result() == UnlimitedDialog.DialogCode.Accepted and not it.applies

    def test_a_failed_purchase_says_so_and_changes_nothing(self, limit):
        it = limit()
        it.shop.offers, it.shop.result = [Offer("a", False, "$1")], Purchase.FAILED
        dialog = UnlimitedDialog(it)
        dialog.cards[0].button.click()
        assert it.applies and "nothing was charged" in dialog._note.text()

    def test_without_a_connection_it_says_what_to_do(self, limit):
        dialog = UnlimitedDialog(limit())
        assert not dialog.cards and "internet" in dialog._note.text()


class TestInTheWindow:
    @pytest.fixture
    def shop_window(self, qapp_, monkeypatch, tmp_path):
        from PyQt6 import sip
        from laydown.ui import main_window
        from laydown.ui.settings import data_dir
        import os
        note = os.path.join(data_dir(), "today.json")
        if os.path.exists(note):
            os.remove(note)
        monkeypatch.setattr(main_window, "open_shop", lambda *_: PretendShop())
        win = main_window.MainWindow()
        win.show()
        yield win
        win.close()
        sip.delete(win)

    def test_the_line_counts_what_was_made(self, shop_window, wait_for, tmp_path):
        win = shop_window
        wait_for(lambda: win._limit.applies, "the shop")
        assert win._limit_line.isVisible()
        win.load_pdf(make_source_pdf(str(tmp_path / "menu.pdf"), n_pages=2))
        wait_for(lambda: win._plan is not None, "the file")
        for name in ("one.pdf", "two.pdf"):
            win.export_to(str(tmp_path / name))
            wait_for(lambda: not win._canvas.client.is_exporting, "the export")
        assert win._limit.left == FREE_PER_DAY - 1

    def test_the_sample_is_always_free(self, shop_window, wait_for, tmp_path):
        win = shop_window
        wait_for(lambda: win._limit.applies, "the shop")
        win.open_sample()
        wait_for(lambda: win._plan is not None, "the sample")
        win.export_to(str(tmp_path / "out.pdf"))
        wait_for(lambda: not win._canvas.client.is_exporting, "the export")
        assert win._limit.left == FREE_PER_DAY

    def test_the_fourth_offers_a_way_on(self, shop_window, wait_for, tmp_path, monkeypatch):
        win = shop_window
        wait_for(lambda: win._limit.applies, "the shop")
        for i in range(FREE_PER_DAY):
            win._limit.count(str(i))
        win.load_pdf(make_source_pdf(str(tmp_path / "menu.pdf"), n_pages=2))
        wait_for(lambda: win._plan is not None, "the file")
        asked = []
        monkeypatch.setattr(win, "_offer_unlimited", lambda used_up=False: asked.append(used_up))
        win._on_export()
        assert asked == [True] and not win._canvas.client.is_exporting
