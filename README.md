# Voice Poster

A Telegram bot that turns a voice message into a printable A4 poster. It never stores the voice.

![Example poster, light](docs/poster_light.png)

<details>
<summary>Dark version</summary>

![Example poster, dark](docs/poster_dark.png)

</details>

The examples are made from a computer generated voice, not from a real person.

## What it does

1. The user sends a voice message of 10 to 20 seconds and agrees that it is processed.
2. The bot removes background noise and pauses, and measures the voice.
3. The user picks light or dark, a name and a small line of text.
4. The bot sends the poster as a vector PDF (A4 landscape, ready to print) and as a PNG.

The poster shows:

- **The flower:** all tones in the voice. Each ray is one tone, low at the top, high at the bottom. A longer ray is a stronger tone.
- **The rings:** how the pitch moves while talking.
- **All tones:** the same spectrum in a row, with the same colors.
- **Pitch and sound color:** the middle pitch, the usual range, and if the voice is warm, balanced or bright.

A short guide on the poster explains every part. Names in Persian and Arabic letters work too.

## Install

You need Python 3.11 or newer.

```
git clone https://github.com/salemsajjad/voice-poster.git
cd voice-poster
python -m venv .venv
```

Switch the environment on with `.venv\Scripts\activate` (Windows) or `source .venv/bin/activate` (Linux, macOS). Then:

```
pip install -r requirements.txt
```

The package `imageio-ffmpeg` brings its own ffmpeg. If ffmpeg is already installed on your system, that one is used.

## Try it without Telegram

```
python tools/make_test_voices.py
python try_local.py
```

The posters are in `output/`. To use your own recording, change `INPUT_AUDIO` at the top of `try_local.py`.

Run the tests with `python -m pytest`.

## Run the bot

1. Open @BotFather in Telegram, send `/newbot` and copy the token.
2. Copy `config_private.example.py` to `config_private.py` and put your token and your numeric Telegram id in it.
   Git ignores this file. **Never put the token in a file that you upload.**
3. Look at `config.py`. All other settings are there, with a short explanation.
4. Start the bot:

```
python bot.py
```

The bot asks Telegram for new messages by itself (long polling). You do not need a domain, a web server or an open port.

### Payments

The poster is free by default. With `TAKE_PAYMENTS = True` users pay with Telegram Stars (`POSTER_PRICE_STARS`) and see a small
preview first. If a delivery fails, the Stars are sent back automatically. The admin can use `/refund USER_ID CHARGE_ID`.

This part has automatic tests, but it was not tested with real Stars yet. Pay once yourself and refund it before you go live.

## Privacy

What you do not have cannot be stolen.

| Question | Answer |
|---|---|
| Where is the voice? | In memory, normally for a few seconds. Then it is dropped. |
| Is it ever on the disk? | Not for Telegram voice messages. Some mp4 and m4a files need a temporary file. It is deleted right after reading, and on Linux it is in RAM (`/dev/shm`). |
| Can the owner listen to it? | Not with this code. There is no file, no log and no command for it. |
| What is kept? | Averaged numbers such as pitch and spectrum, in memory, up to 24 hours. They are far too few to rebuild speech. |
| What is in the database? | Coded user ids, dates of use and consent. If users pay: their Telegram id and the payment code, because refunds need them. |
| What can users do? | `/privacy`, `/mydata` and `/deletemydata` |

**The biggest risk is a stolen token or server.** Someone who controls a running bot can change the code and record new voices. Keep the
token secret, protect the server, and use `/revoke` in @BotFather at once if the token leaks.

Do not add code that logs messages or saves audio "for debugging".

## Before you offer it to the public

You are responsible for your own copy of the bot. In the EU, a voice is personal data. Fill in `OWNER_NAME`, `OWNER_ADDRESS`,
`CONTACT_EMAIL` and `SERVER_LOCATION`, read the texts in `texts.py`, and check the rules of your country, above all if you take money.
The texts are a good start, but they are not legal advice.

## Files

| File | Job |
|---|---|
| `config.py` | all settings |
| `bot.py` | the Telegram bot |
| `texts.py` | all words the bot says |
| `audio_io.py` | reads audio in memory, removes pauses |
| `denoise.py` | removes steady background noise |
| `analysis.py` | measures the voice |
| `poster.py` | draws the poster |
| `storage.py` | the SQLite database |
| `sessions.py` | results and orders in memory |
| `try_local.py` | makes posters without Telegram |

## Limits

- It is a picture of sound, for fun. It is not a medical or scientific test.
- The noise filter removes steady noise like a fan or hiss. It cannot remove music or other people.
- The numbers change a little with the microphone and with the way you talk.

## License

The code has the [MIT License](LICENSE). The fonts Lora and Inter have the SIL Open Font License, see `fonts/`.
