"""The voice poster Telegram bot. Fill in config.py, then run: python bot.py"""
from __future__ import annotations

import asyncio
import io
import logging
import sys
import time
from datetime import date
from logging.handlers import RotatingFileHandler
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (BotCommand, BufferedInputFile, CallbackQuery, ErrorEvent, InlineKeyboardButton,
                           InlineKeyboardMarkup, InputMediaDocument, LabeledPrice, Message, PreCheckoutQuery)
from aiogram.utils.chat_action import ChatActionSender

import config
import texts
from analysis import VoiceProfile, analyze
from audio_io import AudioError, decode_bytes, find_voice
from poster import clean_text, render_poster
from sessions import Order, Session, Sessions, make_payload
from storage import Storage

log = logging.getLogger("voiceposter")

PRICES = {"poster": lambda: config.POSTER_PRICE_STARS}
LABELS = {"poster": ("Voice poster", "A printable A4 poster of your voice: PDF and PNG, without the preview mark.")}
PAY_NOTE = " Delivered at once, so the right of withdrawal ends with delivery. See /terms."
MEDIA_TYPES = ("audio/", "video/")


class PosterForm(StatesGroup):
    name = State()
    subtitle = State()


class SupportForm(StatesGroup):
    message = State()


# ==================================================================== work without Telegram
def process_voice(data: bytes) -> tuple:
    """Bytes in, numbers out. The audio exists only inside this function."""
    voice = find_voice(decode_bytes(data))
    return analyze(voice.clean), voice.noisy


def make_poster(p: VoiceProfile, options: dict, preview: bool, qr_url: str) -> tuple:
    """Return (pdf bytes or None, png bytes)."""
    pdf, png = None if preview else io.BytesIO(), io.BytesIO()
    render_poster(p, options["name"], options["subtitle"], options["theme"], pdf, png,
                  config.PREVIEW_DPI if preview else config.POSTER_PNG_DPI, preview,
                  date.today().strftime("%d.%m.%Y"), qr_url)
    return (pdf.getvalue() if pdf else None), png.getvalue()


def media_of(m: Message):
    """Return the audio or video inside a message, or None."""
    found = m.voice or m.audio or m.video_note or m.video
    if found:
        return found
    d = m.document
    return d if d and (d.mime_type or "").startswith(MEDIA_TYPES) else None


def keyboard(*rows) -> InlineKeyboardMarkup:
    """Each row is a list of (text, callback data)."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t, callback_data=c) for t, c in row] for row in rows])


def menu(s: Session) -> InlineKeyboardMarkup:
    price = f"{config.POSTER_PRICE_STARS} Stars" if config.TAKE_PAYMENTS else "free"
    return keyboard([(f"🖼 Voice poster ({price})", f"poster:{s.sid}")])


# ==================================================================== the app
class App:
    def __init__(self, bot: Bot, storage: Storage):
        self.bot, self.storage = bot, storage
        self.sessions = Sessions()
        self.jobs = asyncio.Semaphore(config.MAX_PARALLEL_JOBS)
        self.busy: set = set()
        self.waiting: dict = {}           # user_id: a voice message that waits for consent
        self.link = config.POSTER_QR_URL

    async def heavy(self, uid: int, action: str, fn, *args):
        """Run slow work in a thread and show a status like "sending photo" in the chat."""
        async with ChatActionSender(bot=self.bot, chat_id=uid, action=action), self.jobs:
            return await asyncio.to_thread(fn, *args)

    async def say(self, uid: int, text: str, kb=None):
        return await self.bot.send_message(uid, text, reply_markup=kb)

    @staticmethod
    async def quiet(call) -> None:
        """Wait for a Telegram call that is nice to have, and ignore an error."""
        try:
            await call
        except TelegramAPIError:
            pass

    async def tell_admins(self, text: str) -> bool:
        sent = False
        for admin in config.ADMIN_IDS:
            try:
                await self.say(admin, text)
                sent = True
            except TelegramAPIError:
                log.warning("Could not write to an admin. Did the admin press /start?")
        return sent

    # ------------------------------------------------------------ upload
    async def handle_upload(self, m: Message, media) -> None:
        uid = m.chat.id
        if (media.file_size or 0) > config.MAX_FILE_MB * 1024 * 1024:
            await self.say(uid, texts.mb(config.MAX_FILE_MB))
            return
        if uid in self.busy:
            await self.say(uid, texts.BUSY)
            return
        if not self.sessions.allow_upload(uid):
            await self.say(uid, texts.TOO_MANY)
            return
        self.busy.add(uid)
        note = None
        try:
            note = await self.say(uid, texts.WORKING)
            buf = io.BytesIO()
            await self.bot.download(media, destination=buf)
            profile, noisy = await self.heavy(uid, "typing", process_voice, buf.getvalue())
            buf.close()
            if not self.storage.has_consent(uid):      # taken back while we were working
                return
            s = self.sessions.add(uid, profile)
            await self.say(uid, texts.ready_text(profile, noisy), menu(s))
        except AudioError as e:
            await self.say(uid, f"🙉 {texts.esc(e)}")
        finally:
            self.busy.discard(uid)
            if config.DELETE_VOICE_MESSAGES:
                await self.quiet(m.delete())
            if note:
                await self.quiet(note.delete())

    # ------------------------------------------------------------ paying and delivery
    async def send_invoice(self, order: Order) -> None:
        title, about = LABELS[order.product]
        await self.bot.send_invoice(
            order.user_id, title=title, description=about + PAY_NOTE, currency="XTR", provider_token="",
            payload=make_payload(order.product, order.user_id, order.oid),
            prices=[LabeledPrice(label=title, amount=PRICES[order.product]())])

    async def deliver(self, o: Order) -> None:
        uid = o.user_id
        pdf, png = await self.heavy(uid, "upload_document", make_poster, o.session.profile, o.options, False, self.link)
        await self.bot.send_media_group(uid, [
            InputMediaDocument(media=BufferedInputFile(pdf, "Voice_Poster.pdf")),
            InputMediaDocument(media=BufferedInputFile(png, "Voice_Poster.png"),
                               caption="🖼 Your poster is ready! Print the PDF on A4, landscape.")])

    async def refund(self, user_id: int, charge_id: str) -> bool:
        try:
            await self.bot.refund_star_payment(user_id, charge_id)
        except TelegramAPIError as e:
            if "ALREADY_REFUNDED" not in str(e).upper():
                log.error("Refund failed for %s: %s", charge_id, e)
                return False
        self.storage.mark_refunded(charge_id)
        return True

    async def handle_payment(self, uid: int, payload: str, charge_id: str, stars: int) -> None:
        if not self.storage.record_payment(charge_id, uid, payload.split(":")[0], stars, payload):
            return                                       # the same update came twice
        order, _ = self.sessions.check_order(payload, uid)
        try:
            if order is None:
                raise LookupError("the order is gone")
            order.paid = True
            await self.deliver(order)
            self.storage.mark_delivered(charge_id)
        except Exception as e:
            log.error("Delivery failed for %s", charge_id, exc_info=e)
            if order:
                order.paid = False
            done = await self.refund(uid, charge_id)
            await self.quiet(self.say(uid, texts.REFUNDED if done else texts.REFUND_LATER))
            if not done:
                await self.tell_admins(f"Refund needed: <code>/refund {uid} {texts.esc(charge_id)}</code>")

    async def refund_undelivered(self, min_age: int) -> None:
        """Orders that were paid but never delivered, for example after a crash."""
        for p in self.storage.undelivered():
            if time.time() - p["created_at"] >= min_age and await self.refund(p["user_id"], p["charge_id"]):
                log.info("Refunded an undelivered order: %s", p["charge_id"])
                await self.quiet(self.say(p["user_id"], texts.REFUNDED))

    async def housekeeping(self) -> None:
        while True:
            await asyncio.sleep(3600)
            try:
                self.sessions.cleanup()
                now = time.time()
                self.waiting = {k: m for k, m in self.waiting.items() if now - m.date.timestamp() < 3600}
                self.storage.forget_inactive(config.FORGET_INACTIVE_DAYS)
                await self.refund_undelivered(min_age=1800)
            except Exception:
                log.exception("Housekeeping failed")


# ==================================================================== handlers
def build_router(app: App) -> Router:
    r = Router()
    r.message.filter(F.chat.type == "private")
    store, sessions = app.storage, app.sessions

    async def session_of(q: CallbackQuery) -> Session | None:
        """Find the results that belong to a button. Old buttons get a friendly message."""
        s = sessions.get(q.from_user.id, q.data.split(":")[-1])
        if s:
            await q.answer()
        else:
            await q.answer(texts.EXPIRED, show_alert=True)
        return s

    # ------------------------------------------------------------ payments
    @r.pre_checkout_query()
    async def pre_checkout(q: PreCheckoutQuery):
        order, reason = sessions.check_order(q.invoice_payload, q.from_user.id)
        if order and order.paid:
            reason = "This order is already paid."
        elif order and (q.currency != "XTR" or q.total_amount != PRICES[order.product]()):
            reason = "The price has changed. Please start again."
        await q.answer(ok=not reason, error_message=reason or None)

    @r.message(F.successful_payment)
    async def paid(m: Message):
        sp = m.successful_payment
        await app.handle_payment(m.chat.id, sp.invoice_payload, sp.telegram_payment_charge_id, sp.total_amount)

    # ------------------------------------------------------------ simple commands
    @r.message(CommandStart())
    @r.message(Command("help"))
    async def start(m: Message, state: FSMContext):
        await state.clear()
        await m.answer(texts.start())

    @r.message(Command("privacy"))
    async def privacy(m: Message):
        await m.answer(texts.privacy())

    @r.message(Command("terms"))
    async def terms(m: Message):
        await m.answer(texts.terms())

    @r.message(Command("impressum"))
    async def impressum(m: Message):
        await m.answer(texts.impressum())

    @r.message(Command("mydata"))
    async def mydata(m: Message):
        uid = m.chat.id
        await m.answer(texts.my_data(store.get_or_create_user(uid), store.payments_of(uid, 20), bool(sessions.get(uid))))

    @r.message(Command("deletemydata"))
    async def delete_ask(m: Message):
        await m.answer(texts.DELETE_ASK,
                       reply_markup=keyboard([("🗑 Yes, delete", "erase:yes"), ("Cancel", "erase:no")]))

    @r.callback_query(F.data.startswith("erase:"))
    async def delete_do(q: CallbackQuery, state: FSMContext):
        await q.answer()
        if q.data == "erase:yes":
            uid = q.from_user.id
            store.delete_user_data(uid)
            sessions.forget(uid)
            app.waiting.pop(uid, None)
            await state.clear()
            await app.say(uid, texts.DELETED)
        await app.quiet(q.message.delete())

    # ------------------------------------------------------------ support and refunds
    async def support_send(m: Message, state: FSMContext, text: str):
        await state.clear()
        uid = m.chat.id
        rows = "\n".join(f"{p['product']}, {p['stars']} Stars, {p['status']}\n"
                         f"<code>/refund {uid} {texts.esc(p['charge_id'])}</code>"
                         for p in store.payments_of(uid)) or "no payments"
        sent = await app.tell_admins(f"💬 Payment support from <a href=\"tg://user?id={uid}\">user {uid}</a>\n\n"
                                     f"{texts.esc(text[:2000])}\n\n{rows}")
        await m.answer(texts.PAYSUPPORT_SENT if sent else f"Please write to the owner:\n{texts.owner_text()}")

    @r.message(Command("paysupport"))
    async def paysupport(m: Message, command: CommandObject, state: FSMContext):
        if command.args:
            await support_send(m, state, command.args)
        else:
            await state.set_state(SupportForm.message)
            await m.answer(texts.PAYSUPPORT)

    @r.message(Command("refund"))
    async def refund(m: Message, command: CommandObject):
        if m.from_user.id not in config.ADMIN_IDS:
            return
        parts = (command.args or "").split()
        if len(parts) != 2 or not parts[0].isdigit():
            await m.answer("Use: /refund USER_ID CHARGE_ID")
            return
        done = await app.refund(int(parts[0]), parts[1])
        await m.answer("✅ Refunded." if done else "❌ Telegram did not accept this refund. See the log.")
        if done:
            await app.quiet(app.say(int(parts[0]), "Your Stars were sent back to you."))

    # ------------------------------------------------------------ voice in
    @r.callback_query(F.data == "consent")
    async def consent(q: CallbackQuery):
        uid = q.from_user.id
        store.give_consent(uid)
        await q.answer("Thank you!")
        await app.quiet(q.message.edit_reply_markup(reply_markup=None))
        m = app.waiting.pop(uid, None)
        if m:
            await app.handle_upload(m, media_of(m))
        else:
            await app.say(uid, "Now send me a voice message of 10 to 20 seconds.")

    @r.message(F.func(lambda m: media_of(m) is not None))
    async def upload(m: Message, state: FSMContext):
        await state.clear()
        uid = m.chat.id
        store.get_or_create_user(uid)
        if store.has_consent(uid):
            await app.handle_upload(m, media_of(m))
        else:
            app.waiting[uid] = m                         # nothing is downloaded before the consent
            await m.answer(texts.CONSENT, reply_markup=keyboard([("✅ It is my voice, I agree", "consent")]))

    # ------------------------------------------------------------ poster
    @r.callback_query(F.data.startswith("poster:"))
    async def poster(q: CallbackQuery):
        s = await session_of(q)
        if s:
            await app.say(q.from_user.id, texts.ASK_THEME, keyboard(
                          [("☀️ Light", f"theme:light:{s.sid}"), ("🌙 Dark", f"theme:dark:{s.sid}")]))

    @r.callback_query(F.data.startswith("theme:"))
    async def theme(q: CallbackQuery, state: FSMContext):
        s = await session_of(q)
        if s:
            await state.set_state(PosterForm.name)
            await state.set_data({"sid": s.sid, "theme": "dark" if ":dark:" in q.data else "light"})
            await app.say(q.from_user.id, texts.ASK_NAME, keyboard([("Use my Telegram name", f"myname:{s.sid}")]))

    async def got_name(uid: int, state: FSMContext, raw: str):
        name = clean_text(raw, config.MAX_NAME_CHARS)
        if not name:
            await app.say(uid, texts.EMPTY_NAME)
            return
        data = await state.update_data(name=name)
        await state.set_state(PosterForm.subtitle)
        await app.say(uid, texts.ASK_SUBTITLE, keyboard([("Skip", f"nosub:{data['sid']}")]))

    async def got_subtitle(uid: int, state: FSMContext, raw: str):
        data = await state.get_data()
        await state.clear()
        s = sessions.get(uid, data.get("sid", ""))
        if not s or "name" not in data:
            await app.say(uid, texts.EXPIRED)
            return
        options = {"name": data["name"], "theme": data["theme"],
                   "subtitle": clean_text(raw, config.MAX_SUBTITLE_CHARS)}
        if not config.TAKE_PAYMENTS:
            note = await app.say(uid, texts.MAKING_POSTER)
            await app.deliver(sessions.new_order(s, "poster", **options))
            await app.quiet(note.delete())
            return
        if config.SEND_POSTER_PREVIEW:
            note = await app.say(uid, texts.MAKING_POSTER)
            _, png = await app.heavy(uid, "upload_photo", make_poster, s.profile, options, True, app.link)
            await app.quiet(note.delete())
            await app.bot.send_photo(uid, BufferedInputFile(png, "preview.png"), caption=texts.PREVIEW)
        await app.send_invoice(sessions.new_order(s, "poster", **options))

    @r.callback_query(F.data.startswith("myname:"), StateFilter(PosterForm.name))
    async def name_button(q: CallbackQuery, state: FSMContext):
        if await session_of(q):
            await got_name(q.from_user.id, state, q.from_user.first_name)

    @r.callback_query(F.data.startswith("nosub:"), StateFilter(PosterForm.subtitle))
    async def subtitle_skip(q: CallbackQuery, state: FSMContext):
        if await session_of(q):
            await got_subtitle(q.from_user.id, state, "")

    typed = F.text & ~F.text.startswith("/")

    @r.message(StateFilter(PosterForm.name), typed)
    async def name_text(m: Message, state: FSMContext):
        await got_name(m.chat.id, state, m.text)

    @r.message(StateFilter(PosterForm.subtitle), typed)
    async def subtitle_text(m: Message, state: FSMContext):
        await got_subtitle(m.chat.id, state, m.text)

    @r.message(StateFilter(SupportForm.message), typed)
    async def support_text(m: Message, state: FSMContext):
        await support_send(m, state, m.text)

    # ------------------------------------------------------------ everything else
    @r.message()
    async def other(m: Message):
        await m.answer(texts.BAD_FILE if m.document or m.photo
                       else "Send me a voice message of 10 to 20 seconds. Help: /start")

    @r.callback_query()
    async def old_button(q: CallbackQuery):
        await q.answer(texts.EXPIRED, show_alert=True)

    @r.errors()
    async def on_error(event: ErrorEvent):
        # Log the problem only, never the message or the user.
        log.error("A handler failed", exc_info=event.exception)
        source = event.update.message or event.update.callback_query
        if source and source.from_user:
            await app.quiet(app.say(source.from_user.id, texts.OOPS))
        return True

    return r


# ==================================================================== start
def setup_logging() -> None:
    Path(config.LOG_PATH).parent.mkdir(parents=True, exist_ok=True)
    # Other libraries may only report problems: the font library, for example, logs the letters of a poster.
    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(),
                  RotatingFileHandler(config.LOG_PATH, maxBytes=2_000_000, backupCount=2, encoding="utf-8")])
    for wanted in ("voiceposter", "aiogram.dispatcher"):
        logging.getLogger(wanted).setLevel(logging.INFO)
    logging.getLogger("fontTools").setLevel(logging.ERROR)


async def main() -> None:
    setup_logging()
    if ":" not in config.BOT_TOKEN:
        sys.exit("Please put your bot token from @BotFather into config.py (BOT_TOKEN).")
    if config.TAKE_PAYMENTS and not (config.OWNER_NAME and config.OWNER_ADDRESS and config.CONTACT_EMAIL):
        log.warning("OWNER_NAME, OWNER_ADDRESS and CONTACT_EMAIL: fill them in before you take real payments.")
    if not config.ADMIN_IDS:
        log.warning("ADMIN_IDS is empty. Nobody can use /refund or get support messages.")
    storage = Storage()
    defaults = DefaultBotProperties(parse_mode="HTML", link_preview_is_disabled=True)
    async with Bot(config.BOT_TOKEN, default=defaults) as bot:
        app = App(bot, storage)
        me = await bot.get_me()
        app.link = app.link or f"https://t.me/{me.username}"
        await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in texts.COMMANDS])
        await app.refund_undelivered(min_age=0)
        dp = Dispatcher()
        dp.include_router(build_router(app))
        cleaner = asyncio.create_task(app.housekeeping())
        log.info("Bot @%s is running", me.username)
        try:
            await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
        finally:
            cleaner.cancel()
            storage.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
