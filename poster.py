"""The voice poster: A4 landscape, vector PDF, light and dark themes.

Left: the voice flower. Each ray is one frequency of the average spectrum, its length is
the strength. It is mirrored left and right, low tones at the top, high tones at the bottom.
Right: name, spectrum, pitch and sound color. Only things that belong to the voice, not to one recording. One color means one frequency everywhere.
Bottom: a short guide that explains every part.
"""
from __future__ import annotations

import logging
import textwrap
import threading
import unicodedata
from functools import lru_cache
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import numpy as np
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ft2font import FT2Font
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

import config
from analysis import VoiceProfile

A4_LANDSCAPE = (297 / 25.4, 210 / 25.4)
FONT_DIR = Path(__file__).resolve().parent / "fonts"
for _f in sorted(FONT_DIR.glob("*.ttf")):
    font_manager.fontManager.addfont(str(_f))
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
SERIF, SANS, WORLD = "Lora", "Inter", "DejaVu Sans"
matplotlib.rcParams.update({"pdf.fonttype": 42, "text.parse_math": False, "font.family": [SANS, WORLD]})

THEMES = {
    "light": dict(bg="#fffaf3", ink="#1d1b2e", soft="#6a6680", line="#e9dfd2", card="#ffffff", halo=0.08, glow="#ff9f5a",
                  ramp=["#e8185f", "#ff5a36", "#ff9f0a", "#1fb574", "#0aa5c9", "#3f6bf5", "#8b3ff0"]),
    "dark": dict(bg="#0c0a1d", ink="#f7f3ff", soft="#a9a3c7", line="#2a2648", card="#151230", halo=0.20, glow="#5b45d6",
                 ramp=["#ff3d7f", "#ff6f4d", "#ffc02e", "#36e39a", "#25cdf5", "#6f8dff", "#b76dff"]),
}
# Matplotlib shares font caches between figures, so draw one poster at a time.
_DRAW = threading.Lock()


@lru_cache(maxsize=1)
def _glyphs() -> set:
    have = set()
    for family in (SERIF, WORLD):
        have |= set(FT2Font(font_manager.findfont(family)).get_charmap())
    return have


def clean_text(text: str, limit: int) -> str:
    """One line, no control characters, no characters the fonts cannot draw (like emoji)."""
    text = unicodedata.normalize("NFC", " ".join(str(text).split()))
    ok = _glyphs()
    joiners = {0x200C}                                 # used inside Persian words
    text = "".join(c for c in text if (ord(c) in ok or ord(c) in joiners)
                   and (unicodedata.category(c)[0] != "C" or ord(c) in joiners)
                   and not 0xFE00 <= ord(c) <= 0xFE0F)
    return " ".join(text.split())[:limit].strip()


def _is_rtl(text: str) -> bool:
    return any(unicodedata.bidirectional(c) in ("R", "AL") for c in text)


def _prepare(text: str, family: str) -> tuple:
    """Return (text to draw, font list). Persian and Arabic use one font that can join letters."""
    if not _is_rtl(text):
        return text, [family, WORLD]
    if tuple(int(v) for v in matplotlib.__version__.split(".")[:2]) < (3, 11):
        import arabic_reshaper
        from bidi.algorithm import get_display
        text = get_display(arabic_reshaper.reshape(text))
    return text, [WORLD]


class _Page:
    """Small helper: one axes over the whole page, all units are millimeters."""

    def __init__(self, theme: dict):
        self.t = theme
        self.fig = Figure(figsize=A4_LANDSCAPE, facecolor=theme["bg"])
        self.canvas = FigureCanvasAgg(self.fig)
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set(xlim=(0, 297), ylim=(0, 210))
        self.ax.axis("off")

    def text(self, x, y, s, size, color=None, family=SANS, max_mm=None, **kw):
        if _is_rtl(s):
            kw["style"] = "normal"                     # the italic font has no Persian letters
        s, fonts = _prepare(s, family)
        item = self.ax.text(x, y, s, fontsize=size, color=color or self.t["ink"], family=fonts, **kw)
        if max_mm:
            width = item.get_window_extent(self.canvas.get_renderer()).width / self.fig.dpi * 25.4
            if width > max_mm:
                item.set_fontsize(size * max_mm / width)
        return item


def _flower(page: _Page, a: VoiceProfile, cmap, cx=84.0, cy=119.0):
    ax, t = page.ax, page.t
    n = len(a.freqs)
    s = a.spectrum
    side = np.pi * (np.arange(n) + 0.5) / n                    # 0 at the top, pi at the bottom
    angle = np.concatenate([np.pi / 2 - side, np.pi / 2 + side[::-1]])
    power = np.concatenate([s, s[::-1]])
    color = np.concatenate([np.linspace(0, 1, n), np.linspace(1, 0, n)])
    r0, reach = 25.0, 45.0
    ux, uy = np.cos(angle), np.sin(angle)

    for k in range(26):                                         # soft light behind the flower
        ax.add_patch(Circle((cx, cy), 75 - 2 * k, color=t["glow"], alpha=t["halo"] / 10, lw=0))

    # Petals: the same spectrum, smaller and smaller, filled with clear color.
    nxt = np.roll(np.arange(2 * n), -1)
    for scale, alpha in ((1.0, 0.16), (0.74, 0.18), (0.50, 0.22), (0.28, 0.30)):
        r = r0 + reach * scale * power ** 1.35
        quads = np.stack([
            np.stack([cx + r0 * ux, cy + r0 * uy], 1),
            np.stack([cx + r * ux, cy + r * uy], 1),
            np.stack([cx + r[nxt] * ux[nxt], cy + r[nxt] * uy[nxt]], 1),
            np.stack([cx + r0 * ux[nxt], cy + r0 * uy[nxt]], 1)], 1)
        ax.add_collection(PolyCollection(quads, facecolors=cmap(color), alpha=alpha, lw=0))

    r = r0 + reach * power ** 1.35
    pick = np.arange(0, 2 * n, 2)
    rays = np.stack([np.stack([cx + r0 * ux, cy + r0 * uy], 1), np.stack([cx + r * ux, cy + r * uy], 1)], 1)
    ax.add_collection(LineCollection(rays[pick], colors=cmap(color[pick]), lw=0.75, capstyle="round"))
    tip = r[pick] + 1.8
    ax.scatter(cx + tip * ux[pick], cy + tip * uy[pick], s=0.8 + 5 * power[pick] ** 2, color=cmap(color[pick]), lw=0)

    # The heart of the flower: the pitch from start to end (and back), as rings in the color of this pitch.
    turn = np.linspace(0, 2 * np.pi, 361)
    wave = np.interp(turn, np.linspace(0, 2 * np.pi, len(a.pitch_curve) * 2),
                     np.concatenate([a.pitch_curve, a.pitch_curve[::-1]]))
    wave = wave / max(6.0, np.abs(wave).max())
    own = cmap(float(np.interp(a.pitch, a.freqs, np.linspace(0, 1, n))))
    for k in range(9):
        rr = 5.0 + 2.0 * k + wave * (0.5 + 0.22 * k)
        ax.plot(cx + rr * np.cos(turn), cy + rr * np.sin(turn), color=own, lw=0.8, alpha=0.95 - 0.06 * k)
    ax.add_patch(Circle((cx, cy), 2.0, color=own, lw=0))

    # Name the three strongest frequencies, on the right side.
    used = []
    for f in a.peaks[:3]:
        i = int(np.argmin(np.abs(a.freqs - f)))
        rr = r0 + reach * s[i] ** 1.35 + 5
        x, y = cx + rr * np.cos(angle[i]), cy + rr * np.sin(angle[i])
        if all(abs(y - v) > 5 for v in used):
            used.append(y)
            page.text(x, y, f"{f:.0f} Hz", 7, t["soft"], va="center", ha="left", weight="medium")


def _heading(page, x, y, label):
    page.text(x, y, label, 7.2, page.t["soft"], weight="semibold")


def _spectrum_strip(page, a, cmap, x, y, w, h):
    ax, t = page.ax, page.t
    _heading(page, x, y + h + 3.5, "ALL TONES IN THE VOICE  (spectrum)")
    px = x + w * np.linspace(0, 1, len(a.freqs))
    py = y + h * a.spectrum
    quads = [[(px[i], y), (px[i], py[i]), (px[i + 1], py[i + 1]), (px[i + 1], y)] for i in range(len(px) - 1)]
    ax.add_collection(PolyCollection(quads, facecolors=cmap(np.linspace(0, 1, len(quads))),
                                     edgecolors=cmap(np.linspace(0, 1, len(quads))), lw=0.25))
    ax.plot([x, x + w], [y, y], color=t["soft"], lw=0.6)
    lo, hi = np.log(a.freqs[0]), np.log(a.freqs[-1])
    for f, label in ((100, "100 Hz"), (300, "300"), (1000, "1 kHz"), (3000, "3 kHz"), (6000, "6 kHz")):
        page.text(x + w * (np.log(f) - lo) / (hi - lo), y - 3.6, label, 6.2, t["soft"], ha="center")


WARM_BELOW, BRIGHT_ABOVE = 850, 1350            # Hz, a rule of thumb for speech


def sound_color(centroid: float) -> tuple:
    """A word for the balance point of the sound."""
    if centroid < WARM_BELOW:
        return "Warm", "deep tones are strong"
    if centroid < BRIGHT_ABOVE:
        return "Balanced", "between warm and bright"
    return "Bright", "high tones are strong"


GUIDE = [
    ("THE FLOWER", "All tones in the voice. Each ray is one tone: low at the top, high at the bottom. "
                   "A longer ray is a stronger tone. Left and right are the same."),
    ("THE RINGS", "How the pitch moves while talking. Calm rings: an even voice. Wavy rings: a lively voice."),
    ("ALL TONES", "The same tones and colors in a row, red is low and purple is high. A voice is more than its pitch: "
                  "higher tones ring along and make it special."),
    ("SOUND COLOR", "Warm: the deep tones are strong. Bright: the high tones are strong."),
    ("HZ", "Vibrations per second. A deep voice has a low number, a high voice has a high number."),
]


def _guide(page, y, left, right, date_text):
    t = page.t
    page.ax.plot([14, 283], [y, y], color=t["line"], lw=0.8)
    page.text(14, y - 6.2, "HOW TO READ THIS POSTER", 7.2, weight="semibold")
    made = f"Made with {config.BOT_NAME}" + (f", {clean_text(date_text, 40)}" if date_text else "")
    page.text(right, y - 6.2, made, 6.6, t["soft"], ha="right")
    widths = [56, 43, 60, 38, 42]                      # millimeters, longer texts get more room
    scale = (right - left) / sum(widths)
    x = left
    for (head, body), w in zip(GUIDE, widths):
        w *= scale
        page.text(x, y - 12.4, head, 6.2, t["soft"], weight="semibold")
        lines = textwrap.wrap(body, int((w - 4) / 1.16))
        page.text(x, y - 14.4, "\n".join(lines), 6.4, va="top", linespacing=1.4)
        x += w


def _stats(page, a, x, y, w, h):
    t = page.t
    gap = 4.0
    cw, ch = (w - gap) / 2, (h - gap) / 2

    def box(bx, by, bw, label, value, note):
        page.ax.add_patch(FancyBboxPatch((bx, by), bw, ch, boxstyle="round,pad=0,rounding_size=2.2",
                                         fc=t["card"], ec=t["line"], lw=0.8))
        page.text(bx + 4, by + ch - 4.6, label, 6.4, t["soft"], weight="semibold")
        page.text(bx + 4, by + ch - 11.0, value, 13.5, family=SERIF, weight="bold", max_mm=cw - 8)
        page.text(bx + 4, by + 2.3, note, 6.2, t["soft"])

    top = y + ch + gap
    box(x, top, cw, "PITCH", f"{a.pitch:.0f} Hz", "vocal cord vibrations per second")
    box(x + cw + gap, top, cw, "PITCH WHILE TALKING", f"{a.pitch_low:.0f} to {a.pitch_high:.0f} Hz",
        "mostly between these two")
    box(x, y, w, "SOUND COLOR", *sound_color(a.centroid))

    # A small scale from warm to bright, with a dot for this voice.
    left, right, sy = x + cw + gap + 4, x + w - 5, y + ch / 2 + 1.2
    page.ax.plot([left, right], [sy, sy], color=t["soft"], lw=1.2, alpha=0.6, solid_capstyle="round")
    lo, hi = np.log(WARM_BELOW ** 2 / BRIGHT_ABOVE), np.log(BRIGHT_ABOVE ** 2 / WARM_BELOW)   # three equal parts
    place = float(np.clip((np.log(max(a.centroid, 1)) - lo) / (hi - lo), 0.02, 0.98))
    for k in (1, 2):
        page.ax.plot([left + (right - left) * k / 3] * 2, [sy - 1, sy + 1], color=t["soft"], lw=0.8)
    page.ax.add_patch(Circle((left + (right - left) * place, sy), 1.9, color=t["ink"], lw=0, zorder=5))
    for k, word in enumerate(("warm", "balanced", "bright")):
        page.text(left + (right - left) * (k + 0.5) / 3, sy - 5.2, word, 6.2, t["soft"], ha="center")


def _qr(page, url, x, y, size):
    import qrcode
    code = qrcode.QRCode(border=0, error_correction=qrcode.constants.ERROR_CORRECT_M)
    code.add_data(url)
    code.make(fit=True)
    m = np.array(code.get_matrix())
    cell = size / len(m)
    # Always dark on white, so every phone can scan it on both themes.
    page.ax.add_patch(Rectangle((x - 1.6, y - 1.6), size + 3.2, size + 3.2, fc="#ffffff", ec="none"))
    rows, cols = np.nonzero(m)
    top = y + size - rows * cell
    left = x + cols * cell
    e = cell * 1.02
    quads = np.stack([np.stack([left, top], 1), np.stack([left + e, top], 1),
                      np.stack([left + e, top - e], 1), np.stack([left, top - e], 1)], 1)
    page.ax.add_collection(PolyCollection(quads, facecolors="#14122a", lw=0))


def render_poster(a: VoiceProfile, name: str, subtitle: str = "", theme: str = "light", out_pdf=None, out_png=None,
                  png_dpi: int = 200, watermark: bool = False, date_text: str = "", qr_url: str = ""):
    """Draw the poster. out_pdf and out_png can be a path or an open binary buffer."""
    t = THEMES[theme]
    cmap = LinearSegmentedColormap.from_list("voice", t["ramp"])
    name = clean_text(name, 40) or "My voice"
    subtitle = clean_text(subtitle, 80)
    with _DRAW:
        page = _Page(t)
        _flower(page, a, cmap)
        x, w = 178.0, 105.0
        page.text(x, 193, "VOICE PORTRAIT", 7.6, t["soft"], weight="semibold")
        page.text(x, 178, name, 34, family=SERIF, weight="bold", max_mm=w)
        if subtitle:
            page.text(x, 169, subtitle, 12.5, t["soft"], family=SERIF, style="italic", max_mm=w)
        _spectrum_strip(page, a, cmap, x, 101, w, 46)
        _stats(page, a, x, 49, w, 39)
        _guide(page, 42, 14, 258 if qr_url else 283, date_text)
        if qr_url:
            _qr(page, qr_url, 283 - 15, 16.5, 15)
            page.text(283, 11, "Scan to make yours", 6, t["soft"], ha="right")
        if watermark:
            for k in range(3):
                page.ax.text(55 + 94 * k, 118, "PREVIEW", fontsize=50, rotation=35, ha="center", va="center",
                             color=t["ink"], alpha=0.17, family=SANS, weight="semibold", zorder=50)
        meta = {"Title": "Voice poster", "Creator": config.BOT_NAME}      # no user data in the file info
        if out_pdf is not None:
            page.fig.savefig(out_pdf, format="pdf", facecolor=t["bg"], metadata=meta)
        if out_png is not None:
            page.fig.savefig(out_png, format="png", dpi=png_dpi, facecolor=t["bg"], metadata={"Software": config.BOT_NAME})
