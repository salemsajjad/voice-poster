"""Make posters without Telegram. Edit the block below, then run: python try_local.py"""
from pathlib import Path

import config
from analysis import analyze
from audio_io import AudioError, decode, find_voice
from poster import render_poster

# ---------------------------------------------------------------- settings
INPUT_AUDIO = "test_data/user_like_alice.wav"      # any audio or video file
NAME = "Alice"
SUBTITLE = "Recorded on a sunny Sunday"
THEMES = ["light", "dark"]
OUT_DIR = Path("output")


def main():
    OUT_DIR.mkdir(exist_ok=True)
    try:
        voice = find_voice(decode(INPUT_AUDIO))
        p = analyze(voice.clean)
    except AudioError as e:
        print(e)
        return
    print(f"{p.seconds:.1f} s of speech, pitch {p.pitch:.0f} Hz, from {p.pitch_low:.0f} to {p.pitch_high:.0f} Hz")
    print(f"Voice to noise ratio: {voice.snr:.0f} dB" + (" (noisy)" if voice.noisy else ""))
    for theme in THEMES:
        pdf = OUT_DIR / f"Voice_Poster_{theme}.pdf"
        render_poster(p, NAME, SUBTITLE, theme, pdf, pdf.with_suffix(".png"), config.POSTER_PNG_DPI,
                      qr_url=config.POSTER_QR_URL)
        print("Saved", pdf)


if __name__ == "__main__":
    main()
