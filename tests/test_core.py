"""Audio, analysis and poster."""
import io
import os
import tempfile
import wave

import numpy as np
import pytest
from PIL import Image
from pypdf import PdfReader

import audio_io
from analysis import analyze
from audio_io import AudioError, decode, decode_bytes, find_voice
from poster import clean_text, render_poster

FORMATS = {
    "voice.ogg": ["-c:a", "libopus", "-b:a", "32k"],
    "voice.mp3": ["-c:a", "libmp3lame"],
    "voice.m4a": ["-c:a", "aac"],
    "voice.webm": ["-c:a", "libopus"],
    "voice.flac": [],
}


@pytest.fixture(scope="module")
def files(voices, ffmpeg, tmp_path_factory):
    out, src = tmp_path_factory.mktemp("formats"), voices / "user_like_alice.wav"
    made = {"voice.wav": src}
    for name, args in FORMATS.items():
        ffmpeg("-i", src, *args, out / name)
        made[name] = out / name
    ffmpeg("-f", "lavfi", "-i", "color=c=blue:s=240x240:r=15", "-i", src, "-shortest", "-c:a", "aac", out / "note.mp4")
    made["note.mp4"] = out / "note.mp4"
    return made


@pytest.mark.parametrize("name", ["voice.wav", *FORMATS, "note.mp4"])
def test_decode_formats_from_memory_and_disk(files, name):
    before = {f for f in os.listdir(tempfile.gettempdir()) if f.startswith("vt_")}
    y = decode_bytes(files[name].read_bytes())
    after = {f for f in os.listdir(tempfile.gettempdir()) if f.startswith("vt_")}
    assert after <= before                                       # no temp file is left behind
    assert y.dtype == np.float32 and abs(len(y) / 16000 - 12) < 0.3
    assert abs(len(decode(files[name])) - len(y)) < 1600
    assert find_voice(y).clean.size > 8 * 16000


@pytest.mark.parametrize("name", ["voice.ogg", "voice.wav", "voice.mp3"])
def test_common_formats_never_touch_the_disk(files, name, monkeypatch):
    monkeypatch.setattr(audio_io.tempfile, "mkstemp", lambda *a, **k: pytest.fail("wrote a temp file"))
    decode_bytes(files[name].read_bytes())


def _wav(y):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.asarray(y) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


@pytest.mark.parametrize("data", [b"", b"this is not audio" * 100, _wav(np.zeros(16000 * 5)),
                                  b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n"])
def test_bad_files_raise_audio_error(data):
    with pytest.raises(AudioError):
        find_voice(decode_bytes(data))


def test_short_voice_raises_audio_error(alice_voice):
    with pytest.raises(AudioError, match="10 to 20 seconds"):
        find_voice(decode_bytes(_wav(alice_voice[:16000 * 2])))


@pytest.mark.parametrize("kind", ["white", "hum"])
def test_noise_is_removed(voices, alice, kind):
    """Strong steady noise must not change the numbers on the poster much."""
    y = decode(voices / "user_like_alice.wav")
    t, rng = np.arange(len(y)) / 16000, np.random.default_rng(0)
    noise = rng.standard_normal(len(y)) if kind == "white" else np.sin(2 * np.pi * 100 * t) + np.sin(2 * np.pi * 300 * t)
    noise *= np.sqrt(np.mean(y ** 2) / np.mean(noise ** 2) / 10 ** 0.8)                  # 8 dB below the voice
    mixed = (y + noise).astype(np.float32)
    clean, raw = analyze(find_voice(mixed).clean), analyze(mixed)

    def error(p):
        return np.abs(p.spectrum - alice.spectrum).mean()
    assert error(clean) < 0.6 * error(raw)
    assert abs(clean.pitch - alice.pitch) < 4


def test_clean_recording_is_not_called_noisy(voices):
    assert not find_voice(decode(voices / "user_like_alice.wav")).noisy


def test_analysis(alice, dan):
    assert 195 < alice.pitch < 215 and 85 < dan.pitch < 98
    assert alice.pitch_low < alice.pitch < alice.pitch_high
    for p in (alice, dan):
        assert 0 <= p.spectrum.min() and p.spectrum.max() == pytest.approx(1)
        gaps = np.diff(np.sort(np.log10(p.peaks)))
        assert len(p.peaks) >= 3 and gaps.min() >= 0.169


def test_profile_is_far_too_small_to_hold_speech(alice):
    size = sum(v.size for v in vars(alice).values() if isinstance(v, np.ndarray))
    assert size < 1500                                            # 12 s of audio has 192,000 values


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("name", ["Alice", "سارا رضایی", "A very long name that needs a small font", "$x^2$ 🎤 <b>"])
def test_poster(alice, theme, name):
    pdf, png = io.BytesIO(), io.BytesIO()
    render_poster(alice, name, "صدای من", theme, pdf, png, 60, theme == "dark", "12.12.2026",
                  "https://t.me/example")
    page = PdfReader(pdf).pages[0].mediabox
    assert (round(float(page.width)), round(float(page.height))) == (842, 595)      # A4 landscape
    w, h = Image.open(png).size
    assert abs(w / h - 297 / 210) < 0.01


def test_clean_text():
    assert clean_text("  Anna\n\tB 🎤‮ ", 28) == "Anna B"
    assert clean_text("🎤🎤", 28) == ""
    assert clean_text("می‌خواهم", 28) == "می‌خواهم"
    assert len(clean_text("x" * 99, 28)) == 28
