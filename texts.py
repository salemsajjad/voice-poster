"""All words the bot says, and small pure functions that format them."""
from __future__ import annotations

from datetime import datetime, timezone

import config

COMMANDS = [
    ("start", "How it works"),
    ("privacy", "What happens with your voice"), ("mydata", "What the bot knows about you"),
    ("deletemydata", "Delete my data"), ("terms", "Terms"),
    ("paysupport", "Help with a payment"),
    ("impressum", "Who runs this bot"),
]


def start() -> str:
    return (
        f"👋 <b>Welcome to {esc(config.BOT_NAME)}!</b>\n\n"
        "Send me a <b>voice message of 10 to 20 seconds</b>. Just talk normally.\n\n"
        "🖼 I turn your voice into a <b>printable A4 poster</b>, with your name on it.\n\n"
        "🔒 I never store your voice. It is used in memory for a few seconds and then it is gone. More: /privacy"
    )


CONSENT = (
    "🔒 <b>One quick question first</b>\n\n"
    "To make your result I must process your voice. Your voice is personal data, so I need your OK.\n\n"
    "• Your recording is processed in memory and <b>never stored</b>\n"
    f"• I keep only average numbers (like pitch) for up to {config.KEEP_RESULTS_HOURS} hours\n"
    "• Your voice is never sold, shared, copied or used to train AI\n"
    "• You can delete your data at any time with /deletemydata\n\n"
    "By tapping the button you confirm: <b>this is my own voice, I am 16 or older, and I agree "
    "that it is processed for my result.</b> Details: /privacy and /terms"
)
WORKING = "🎧 Listening to your voice ..."
EXPIRED = "This result has expired. Please send your voice again."
BUSY = "I am still working on your last request. One moment please."
TOO_MANY = "That is a lot of recordings. Please try again in an hour."
BAD_FILE = "Please send a voice message, or an audio or video file."
OOPS = "Sorry, something went wrong on my side. Please try again."
ASK_THEME = "🖼 <b>Voice poster</b>\nWhich style do you like?"
ASK_NAME = "What name should be on the poster? Type it, or tap the button."
ASK_SUBTITLE = ("Do you want a small line under the name? For example: <i>Recorded in Berlin, 2026</i>. "
                "Type it, or skip.")
EMPTY_NAME = "I cannot print these characters. Please type the name with letters."
MAKING_POSTER = "🖌 Drawing your poster ..."
REFUNDED = "I could not make your order, so I sent your Stars back. Sorry! Please try again."
REFUND_LATER = "I could not make your order. Your Stars will be sent back soon. If not, use /paysupport."
PREVIEW = "👀 A small preview. The real poster is sharp and has no mark on it."
PAYSUPPORT = (
    "💬 <b>Payment support</b>\n\n"
    "If an order fails, your Stars come back by themselves. If something else is wrong, "
    "write your problem in <b>one message</b> now and I will pass it to the owner, "
    "together with your Telegram id and your last payments. "
    "Telegram support cannot help with purchases in this bot."
)
PAYSUPPORT_SENT = "Thank you. Your message was sent to the owner. You will get an answer soon."
DELETE_ASK = (
    "🗑 This deletes your results and your consent.\n\n"
    "What stays: payment records, if you paid for something (the law asks for them).\n\nDelete now?"
)
DELETED = "✅ Done. Your data is deleted. You can also delete this chat in Telegram."


def mb(n: int) -> str:
    return f"This file is too big. The limit is {n} MB."


def esc(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def ready_text(p, noisy: bool = False) -> str:
    hint = ("\n\n🔉 Your recording has a lot of background noise. I removed what I could, "
            "but a quiet room gives a better result." if noisy else "")
    return (f"✅ Got it! {p.seconds:.0f} seconds of speech, average pitch {p.pitch:.0f} Hz.\n"
            f"Your recording is already gone from my memory.{hint}\n\nShall I make your poster?")


def owner_text() -> str:
    parts = [config.OWNER_NAME, config.OWNER_ADDRESS, config.CONTACT_EMAIL]
    return "\n".join(esc(p) for p in parts if p) or "The owner has not filled this in yet."


def impressum() -> str:
    return f"<b>Impressum (legal notice)</b>\n\n{owner_text()}"


def privacy() -> str:
    server = f"My server is in {esc(config.SERVER_LOCATION)}." if config.SERVER_LOCATION else ""
    chat = "I also delete your voice message from this chat after use. " if config.DELETE_VOICE_MESSAGES else ""
    return (
        "🔒 <b>Privacy</b>\n\n"
        "<b>Your voice</b>\n"
        "It is loaded into memory, measured, and dropped, normally within seconds. It is not stored, not sold, "
        "not shared and not used to train AI. Some video files need a temporary file, it is deleted right "
        f"after reading. {chat}\n\n"
        "<b>Is my poster safe to share?</b>\n"
        "Your poster shows average values of your voice. It contains no recording, and your words cannot be played "
        "back from it. It does show your general type of voice, for example deep or high, and the name you typed. "
        "You can use a nickname.\n\n"
        f"<b>For up to {config.KEEP_RESULTS_HOURS} hours (memory only)</b>\n"
        "Average numbers like pitch and spectrum, and the poster text you typed. "
        "Speech cannot be rebuilt from these numbers.\n\n"
        "<b>Saved</b>\n"
        "• A coded user id, the date of your first and last use, and your consent with its date\n"
        "• If you pay: your Telegram id, the product, the Stars and the payment code (for refunds and tax law)\n\n"
        "<b>Never seen by me</b>\n"
        "Your phone number and your IP address. Telegram does not give them to bots.\n\n"
        "<b>Good to know</b>\n"
        "Telegram carries all messages and has its own privacy policy. Bot chats are not end-to-end encrypted. "
        f"{server}\n\n"
        "<b>Legal basis (GDPR)</b>\n"
        "Your consent for the voice, the contract for paid orders, and the law for payment records. "
        f"Inactive users are deleted after {config.FORGET_INACTIVE_DAYS} days.\n\n"
        "<b>Your rights</b>\n"
        "See your data: /mydata. Delete it and take back your consent: /deletemydata. "
        "You can also ask for a correction or a copy, and you can complain to a data protection authority.\n\n"
        f"<b>Responsible</b>\n{owner_text()}"
    )


def terms() -> str:
    return (
        "📄 <b>Terms</b>\n\n"
        "1. This bot is for <b>entertainment only</b>. It does not identify people and must not be used for that.\n"
        "2. Send <b>only your own voice</b>. Do not send recordings of other people.\n"
        "3. The bot does not clone voices and does not make speech.\n"
        "4. A poster is a picture of sound. It is not a medical or scientific test.\n"
        "5. Prices are in Telegram Stars and are shown before you pay. Files are made right after payment. "
        "By paying you ask for delivery at once and you agree that your right of withdrawal ends when the "
        "file is delivered.\n"
        "6. If delivery fails you get your Stars back. Help: /paysupport\n"
        "7. Your files are yours. You can print and share them."
    )


def my_data(user: dict, payments: list, has_session: bool) -> str:
    def day(ts):
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d") if ts else "not given"

    lines = [
        "📋 <b>What I have about you</b>", "",
        f"• Coded id: <code>{user['user_key']}</code>",
        f"• First use: {day(user['created_at'])}",
        f"• Consent: {day(user['consent_at'])}",
        f"• Results in memory: {'yes' if has_session else 'no'}",
        "• Voice recordings: none, they are never stored",
    ]
    lines += [f"• Payment: {p['product']}, {p['stars']} Stars, {p['status']}, {day(p['created_at'])}"
              for p in payments]
    return "\n".join(lines)
