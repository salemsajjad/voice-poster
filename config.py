"""All settings of the bot live here. Edit this file, then run: python bot.py"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"

# ---------------------------------------------------------------- Telegram
BOT_NAME = "Voice Poster"                # shown in the welcome text and at the bottom of the poster
BOT_TOKEN = "PASTE_YOUR_TOKEN_HERE"      # from @BotFather. Treat it like a password.
ADMIN_IDS = []                           # your numeric Telegram id, for example [123456789]

# ---------------------------------------------------------------- Who runs this bot
# Some countries, for example Germany, ask for a legal notice (Impressum). Shown by /impressum and /privacy.
OWNER_NAME = ""                          # full legal name
OWNER_ADDRESS = ""                       # postal address
CONTACT_EMAIL = ""                       # a public contact address
SERVER_LOCATION = ""                     # country where your server runs, shown in /privacy

# ---------------------------------------------------------------- Prices (Telegram Stars)
TAKE_PAYMENTS = False                    # False: the poster is free. True: users pay with Telegram Stars
POSTER_PRICE_STARS = 150

# ---------------------------------------------------------------- Audio limits
MAX_FILE_MB = 20                         # the Telegram bot API cannot download more
MIN_VOICE_SECONDS = 3.0                  # seconds of real speech needed
MAX_VOICE_SECONDS = 60.0                 # longer audio is cut
SAMPLE_RATE = 16000
NOISY_DB = 12.0                          # below this voice to noise ratio the user gets a hint
FFMPEG_PATH = ""                         # empty: look in PATH, then use imageio-ffmpeg

# ---------------------------------------------------------------- Privacy
CONSENT_VERSION = 1                      # raise it when the privacy text changes
DELETE_VOICE_MESSAGES = True             # delete the voice message from the chat after use
KEEP_RESULTS_HOURS = 24                  # results (never audio) stay in RAM this long
FORGET_INACTIVE_DAYS = 365               # delete user rows after this many quiet days

# ---------------------------------------------------------------- Server load
MAX_PARALLEL_JOBS = 2
MAX_UPLOADS_PER_HOUR = 10                # per user

# ---------------------------------------------------------------- Poster
SEND_POSTER_PREVIEW = True               # a small marked picture before the user pays
PREVIEW_DPI = 70
POSTER_PNG_DPI = 200
POSTER_QR_URL = ""                       # empty: link to your bot
MAX_NAME_CHARS = 28
MAX_SUBTITLE_CHARS = 60

# ---------------------------------------------------------------- Files
SQLITE_PATH = DATA_DIR / "bot.db"
SECRET_KEY_PATH = DATA_DIR / "secret.key"
LOG_PATH = DATA_DIR / "bot.log"

# Optional: put BOT_TOKEN and other private values in config_private.py.
# That file is in .gitignore, so the token can never land on GitHub by accident.
try:
    from config_private import *  # noqa: F401,F403
except ImportError:
    pass
