"""Whole conversations through the real dispatcher. Only the Telegram server is replaced."""
import asyncio
import itertools
from datetime import datetime, timezone
from pathlib import Path

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import GetFile
from aiogram.types import Chat, File, Message, Update

import bot as botmod
import config

ADMIN = 999
CODE = Path(__file__).resolve().parent.parent


class FakeTelegram(BaseSession):
    """Answers like Telegram and remembers every call."""

    def __init__(self, voice: bytes):
        super().__init__()
        self.calls, self.voice, self.fail, self.ids = [], voice, set(), itertools.count(1000)

    async def make_request(self, bot, method, timeout=None):
        name = type(method).__name__
        self.calls.append(method)
        if name in self.fail:
            raise TelegramBadRequest(method=method, message="test failure")
        if isinstance(method, GetFile):
            return File(file_id="f", file_unique_id="u", file_path="voice/file.oga")
        if name == "SendMediaGroup":
            return []
        if name.startswith(("Send", "EditMessage")):
            chat = getattr(method, "chat_id", 1) or 1
            return Message(message_id=next(self.ids), date=datetime.now(timezone.utc), chat=Chat(id=chat, type="private")).as_(bot)
        return True

    async def stream_content(self, url, headers=None, timeout=30, chunk_size=65536, raise_for_status=True):
        yield self.voice

    async def close(self):
        pass


class Phone:
    """A user with a phone: sends messages and taps buttons."""

    def __init__(self, store, voice):
        self.net = FakeTelegram(voice)
        self.bot = Bot("1:TEST", session=self.net, default=DefaultBotProperties(parse_mode="HTML"))
        self.app = botmod.App(self.bot, store)
        self.dp = Dispatcher()
        self.dp.include_router(botmod.build_router(self.app))
        self.n = itertools.count(1)

    async def feed(self, **event):
        start = len(self.net.calls)
        await self.dp.feed_update(self.bot, Update.model_validate({"update_id": next(self.n), **event}))
        return self.net.calls[start:]

    @staticmethod
    def person(uid):
        return {"id": uid, "is_bot": False, "first_name": "Anna 🎤"}

    async def send(self, uid=1, chat_type="private", **content):
        return await self.feed(message={"message_id": next(self.n), "date": int(datetime.now().timestamp()),
                                        "chat": {"id": uid, "type": chat_type}, "from": self.person(uid), **content})

    async def voice(self, uid=1, size=5000):
        return await self.send(uid, voice={"file_id": "f", "file_unique_id": "u", "duration": 12, "file_size": size})

    async def tap(self, data, uid=1):
        return await self.feed(callback_query={
            "id": "q", "from": self.person(uid), "chat_instance": "x", "data": data,
            "message": {"message_id": 5, "date": 1, "chat": {"id": uid, "type": "private"}, "text": "x"}})

    async def checkout(self, inv, uid=1, amount=None):
        calls = await self.feed(pre_checkout_query={
            "id": "p", "from": self.person(uid), "currency": "XTR", "invoice_payload": inv.payload,
            "total_amount": amount or inv.prices[0].amount})
        return calls[-1]

    async def pay(self, inv, charge="ch1", uid=1):
        return await self.send(uid, successful_payment={
            "currency": "XTR", "total_amount": inv.prices[0].amount, "invoice_payload": inv.payload,
            "telegram_payment_charge_id": charge, "provider_payment_charge_id": ""})

    async def ready(self, uid=1):
        """Consent and upload. Return the session id."""
        await self.tap("consent", uid)
        await self.voice(uid)
        return self.app.sessions.get(uid).sid

    async def order(self, uid=1):
        """Go through all poster questions. Return the calls after the last one."""
        sid = await self.ready(uid)
        await self.tap(f"theme:light:{sid}", uid)
        await self.tap(f"myname:{sid}", uid)
        return await self.tap(f"nosub:{sid}", uid)


def names(calls):
    return [type(c).__name__ for c in calls if type(c).__name__ != "SendChatAction"]


def said(calls):
    return " | ".join(str(getattr(c, "text", None) or getattr(c, "caption", None) or "") for c in calls)


def await_text(calls):
    return [c for c in calls if type(c).__name__ == "SendMessage"]


def invoice(calls):
    return next(c for c in calls if type(c).__name__ == "SendInvoice")


def buttons(calls):
    return {b.callback_data.split(":")[0]: b for c in calls if getattr(c, "reply_markup", None)
            for row in c.reply_markup.inline_keyboard for b in row}


@pytest.fixture
def phone(store, voices, ffmpeg, tmp_path, monkeypatch):
    for k, v in dict(TAKE_PAYMENTS=True, ADMIN_IDS=[ADMIN], POSTER_PNG_DPI=50, PREVIEW_DPI=40, SEND_POSTER_PREVIEW=True,
                     DELETE_VOICE_MESSAGES=True, MAX_UPLOADS_PER_HOUR=10).items():
        monkeypatch.setattr(config, k, v)
    ogg = tmp_path / "v.ogg"
    ffmpeg("-i", voices / "user_like_alice.wav", "-c:a", "libopus", ogg)
    return Phone(store, ogg.read_bytes())


def run(coro):
    return asyncio.run(coro)


def test_consent_comes_before_any_download(phone):
    async def go():
        calls = await phone.voice()
        assert names(calls) == ["SendMessage"] and "my own voice" in said(calls)
        calls = await phone.tap("consent")                # the waiting voice message is used now
        assert "GetFile" in names(calls) and "DeleteMessage" in names(calls)
        assert set(buttons(calls)) == {"poster"} and "150 Stars" in buttons(calls)["poster"].text
    run(go())


def test_checkout_is_refused_for_wrong_people_and_prices(phone):
    async def go():
        inv = invoice(await phone.order())
        assert not (await phone.checkout(inv, uid=2)).ok
        assert not (await phone.checkout(inv, amount=1)).ok
        phone.app.sessions.forget(1)
        answer = await phone.checkout(inv)
        assert not answer.ok and "not charged" in answer.error_message
    run(go())


def test_poster_flow(phone):
    async def go():
        sid = await phone.ready()
        assert "theme" in buttons(await phone.tap(f"poster:{sid}"))
        await phone.tap(f"theme:dark:{sid}")
        assert "cannot print" in said(await phone.send(text="🎤"))
        assert "nosub" in buttons(await phone.send(text="سارا"))
        calls = await phone.tap(f"nosub:{sid}")
        assert "SendPhoto" in names(calls)                                # the free preview
        inv = invoice(calls)
        assert inv.currency == "XTR" and inv.provider_token == "" and inv.prices[0].amount == config.POSTER_PRICE_STARS
        assert len(inv.description) <= 255 and len(inv.payload) <= 128
        assert (await phone.checkout(inv)).ok
        group = next(c for c in await phone.pay(inv) if type(c).__name__ == "SendMediaGroup")
        assert [m.media.filename for m in group.media] == ["Voice_Poster.pdf", "Voice_Poster.png"]
        assert group.media[0].media.data.startswith(b"%PDF")
        assert phone.app.storage.payment("ch1")["status"] == "delivered"
        assert not await phone.pay(inv)                                   # the same update twice does nothing
        assert not (await phone.checkout(inv)).ok                         # an invoice can be paid once
    run(go())


def test_poster_with_telegram_name_and_subtitle(phone):
    async def go():
        sid = await phone.ready()
        await phone.tap(f"theme:light:{sid}")
        await phone.tap(f"myname:{sid}")
        inv = invoice(await phone.send(text="My voice"))
        order, _ = phone.app.sessions.check_order(inv.payload, 1)
        assert order.options == {"name": "Anna", "theme": "light", "subtitle": "My voice"}
    run(go())


def test_poster_is_free_when_payments_are_off(phone, monkeypatch):
    monkeypatch.setattr(config, "TAKE_PAYMENTS", False)

    async def go():
        calls = await phone.order()
        assert "SendMediaGroup" in names(calls) and "SendInvoice" not in names(calls)
        assert "free" in buttons(await phone.voice())["poster"].text
    run(go())


def test_failed_delivery_is_refunded(phone):
    async def go():
        inv = invoice(await phone.order())
        phone.net.fail = {"SendMediaGroup"}
        calls = await phone.pay(inv)
        assert "RefundStarPayment" in names(calls) and "sent your Stars back" in said(calls)
        assert phone.app.storage.payment("ch1")["status"] == "refunded"
    run(go())


def test_payment_after_a_restart_is_refunded(phone):
    async def go():
        inv = invoice(await phone.order())
        phone.app.sessions.forget(1)
        assert "RefundStarPayment" in names(await phone.pay(inv))
        # A crash in the middle of a delivery leaves a "paid" row. The next start gives the Stars back.
        phone.app.storage.record_payment("crash", 1, "poster", 150, "poster:1:x")
        await phone.app.refund_undelivered(min_age=1800)
        assert phone.app.storage.payment("crash")["status"] == "paid"
        await phone.app.refund_undelivered(min_age=0)
        assert phone.app.storage.payment("crash")["status"] == "refunded"
    run(go())


def test_failed_refund_goes_to_the_admin(phone):
    async def go():
        inv = invoice(await phone.order())
        phone.net.fail = {"SendMediaGroup", "RefundStarPayment"}
        calls = await phone.pay(inv)
        assert any(getattr(c, "chat_id", 0) == ADMIN and "/refund 1 ch1" in c.text for c in calls if hasattr(c, "text"))
        assert phone.app.storage.payment("ch1")["status"] == "paid"       # housekeeping tries again later
    run(go())


def test_refund_is_for_admins_only(phone):
    async def go():
        phone.app.storage.record_payment("c9", 1, "poster", 150, "p")
        assert not await phone.send(1, text="/refund 1 c9")
        assert "RefundStarPayment" in names(await phone.send(ADMIN, text="/refund 1 c9"))
        assert "Use:" in said(await phone.send(ADMIN, text="/refund"))
    run(go())


def test_paysupport(phone):
    async def go():
        await phone.send(text="/paysupport")
        calls = await phone.send(text="My poster <is> missing")
        assert any(c.chat_id == ADMIN and "&lt;is&gt;" in c.text for c in calls)
        assert any(c.chat_id == ADMIN for c in await phone.send(text="/paysupport help me"))
    run(go())


def test_delete_my_data(phone):
    async def go():
        sid = await phone.ready()
        await phone.tap("erase:no")
        assert phone.app.sessions.get(1)
        await phone.tap("erase:yes")
        assert not phone.app.sessions.get(1) and not phone.app.storage.has_consent(1)
        assert "expired" in (await phone.tap(f"poster:{sid}"))[0].text
        assert "my own voice" in said(await phone.voice())                # asks for consent again
    run(go())


def test_bad_uploads(phone):
    async def go():
        await phone.tap("consent")
        assert "too big" in said(await phone.voice(size=30 * 1024 * 1024))
        phone.net.voice = b"not audio" * 50
        calls = await phone.voice()
        assert "could not read" in said(calls) and not phone.app.busy
        assert "voice message" in said(await phone.send(document={"file_id": "f", "file_unique_id": "u", "mime_type": "text/plain"}))
        assert not await phone.send(chat_type="group", text="hello")      # silent in groups
    run(go())


def test_all_commands_answer(phone):
    async def go():
        for c in ("start", "help", "privacy", "terms", "impressum", "mydata", "deletemydata"):
            calls = await phone.send(text=f"/{c}")
            assert names(calls) == ["SendMessage"], c
    run(go())


def test_no_voice_data_is_kept_anywhere(phone, tmp_path):
    """The promise of the bot: after the work there is no audio on disk and none in the app."""
    async def go():
        await phone.pay(invoice(await phone.order()))
        kept = [f for f in tmp_path.rglob("*") if f.is_file() and f.name != "v.ogg"]
        assert {f.name.split("-")[0] for f in kept} <= {"t.db", "secret.key"}
        s = phone.app.sessions.get(1)
        assert phone.net.voice not in [v for v in vars(s).values() if isinstance(v, bytes)]
        assert set(vars(s)) == {"sid", "user_id", "profile", "created"}
    run(go())


def test_names_never_reach_the_log(alice, tmp_path, monkeypatch):
    import logging
    monkeypatch.setattr(config, "LOG_PATH", tmp_path / "bot.log")
    root, old = logging.getLogger(), logging.getLogger().handlers[:]
    root.handlers.clear()
    try:
        botmod.setup_logging()
        botmod.make_poster(alice, {"name": "Quixz", "subtitle": "", "theme": "light"}, False, "")
        botmod.log.info("a normal line")
        logged = (tmp_path / "bot.log").read_text(encoding="utf-8")
    finally:
        for h in root.handlers:
            h.close()
        root.handlers[:] = old
    assert "a normal line" in logged and len(logged.splitlines()) == 1


def test_no_em_dashes_in_the_project():
    bad = [f.name for f in CODE.rglob("*") if f.suffix in (".py", ".md", ".txt") and ".venv" not in f.parts
           and chr(0x2014) in f.read_text(encoding="utf-8", errors="ignore")]
    assert not bad
