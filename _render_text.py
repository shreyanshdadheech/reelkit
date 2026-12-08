"""
Draw caption cards as transparent PNGs with Pillow.

We do NOT use ffmpeg's subtitle filters. Many ffmpeg builds (including the one on
this Mac) ship without libass, so 'ass' and 'drawtext' simply do not exist and the
render dies. Drawing the text ourselves always works, on Mac and on Windows, and
gives us full control of the look.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import IS_MAC, IS_WIN, has_devanagari, warn

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None

# (path, index inside a .ttc collection)
MAC_LATIN = [
    ("/System/Library/Fonts/Supplemental/Arial Black.ttf", 0),
    ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 0),
    ("/System/Library/Fonts/Supplemental/Arial.ttf", 0),
    ("/System/Library/Fonts/Helvetica.ttc", 1),
]
MAC_DEVA = [
    ("/System/Library/Fonts/Kohinoor.ttc", 2),
    ("/System/Library/Fonts/Kohinoor.ttc", 0),
    ("/System/Library/Fonts/Supplemental/DevanagariSangamMN.ttc", 1),
    ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", 0),
]
WIN_LATIN = [
    (r"C:\Windows\Fonts\ariblk.ttf", 0),
    (r"C:\Windows\Fonts\seguibl.ttf", 0),
    (r"C:\Windows\Fonts\arialbd.ttf", 0),
    (r"C:\Windows\Fonts\segoeuib.ttf", 0),
]
WIN_DEVA = [
    (r"C:\Windows\Fonts\NirmalaB.ttf", 0),
    (r"C:\Windows\Fonts\Nirmala.ttf", 0),
    (r"C:\Windows\Fonts\mangalb.ttf", 0),
    (r"C:\Windows\Fonts\mangal.ttf", 0),
]
NIX_LATIN = [
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 0),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", 0),
]
NIX_DEVA = [
    ("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf", 0),
    ("/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf", 0),
]


KIT_FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")


def find_font(text, override=None, style=None):
    """
    Return (path, ttc_index) for a font that can draw this text.

    Devanagari always wins: our bundled fonts (Anton, Poppins, Inter) have no
    Devanagari glyphs, so Hindi text falls back to the system font or you get
    empty boxes on screen.
    """
    if override:
        if os.path.isfile(override):
            return override, 0
        warn(f"Font file not found, ignoring --font: {override}")

    deva = has_devanagari(text)

    if style and not deva:
        want = os.path.join(KIT_FONTS, style.get("font", ""))
        if os.path.isfile(want):
            return want, 0

    if IS_MAC:
        cands = (MAC_DEVA + MAC_LATIN) if deva else (MAC_LATIN + MAC_DEVA)
    elif IS_WIN:
        cands = (WIN_DEVA + WIN_LATIN) if deva else (WIN_LATIN + WIN_DEVA)
    else:
        cands = (NIX_DEVA + NIX_LATIN) if deva else (NIX_LATIN + NIX_DEVA)

    for path, idx in cands:
        if os.path.isfile(path):
            return path, idx
    return None, 0


def load_font(path, index, size):
    if path is None:
        return ImageFont.load_default()
    try:
        return ImageFont.truetype(path, size, index=index)
    except Exception:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            return ImageFont.load_default()


def _wrap(text, font, max_w, draw):
    """Break into as few lines as possible without going past max_w."""
    words = text.split()
    if not words:
        return [text]
    lines, cur = [], words[0]
    for w in words[1:]:
        trial = cur + " " + w
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def render_card(text, font_path, font_index, fontsize, max_width, style):
    """
    Draw one caption as a tight RGBA image, in the given style.
    Returns a PIL Image, or None if Pillow is missing or the text is empty.
    """
    if Image is None:
        return None
    text = (text or "").strip()
    if not text:
        return None
    if style.get("upper"):
        text = text.upper()

    stroke_div = style.get("stroke_div") or 0
    stroke_w = max(1, int(fontsize / stroke_div)) if stroke_div else 0
    pad = max(6, int(fontsize / (style.get("pad_div") or 3.0)))
    use_box = bool(style.get("box"))
    box_fill = style.get("box_fill") or (0, 0, 0, 200)
    fill = style.get("fill", (255, 255, 255, 255))
    stroke_fill = style.get("stroke_fill", (0, 0, 0, 255))

    font = load_font(font_path, font_index, fontsize)
    scratch = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    inner = max(80, max_width - 2 * (pad + stroke_w))
    lines = _wrap(text, font, inner, scratch)

    line_h = int(fontsize * 1.24)
    widths = [scratch.textlength(ln, font=font) for ln in lines]
    text_w = int(max(widths)) if widths else 1
    text_h = line_h * len(lines)

    W = text_w + 2 * (pad + stroke_w)
    H = text_h + 2 * (pad + stroke_w)
    img = Image.new("RGBA", (max(W, 1), max(H, 1)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    if use_box:
        r = max(4, int(fontsize / (style.get("radius_div") or 4.0)))
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=r, fill=tuple(box_fill))

    y = pad + stroke_w
    for ln in lines:
        x = (W - int(scratch.textlength(ln, font=font))) // 2
        d.text((x, y), ln, font=font, fill=tuple(fill),
               stroke_width=stroke_w, stroke_fill=tuple(stroke_fill))
        y += line_h

    return img.crop(img.getbbox() or (0, 0, W, H))


if __name__ == "__main__":
    # Draw every style onto one sheet so you can see them side by side.
    from _styles import STYLES
    H = 1920
    demo = "main seedha F tier mein"
    hindi = "मैं सीधा F tier में डालता हूँ"
    tiles = []
    for key, st in STYLES.items():
        size = max(18, H // st["size_div"])
        fp, fi = find_font(demo, style=st)
        tiles.append((f"{key} {st['name']}", render_card(demo, fp, fi, size, 900, st)))
    fp, fi = find_font(hindi)
    tiles.append(("hindi", render_card(hindi, fp, fi, H // 24, 900, STYLES["4"])))

    pad, y = 30, 30
    W = max(t[1].width for t in tiles if t[1]) + 2 * pad
    HH = sum(t[1].height + 48 for t in tiles if t[1]) + pad
    sheet = Image.new("RGB", (W, HH), (28, 28, 34))
    d = ImageDraw.Draw(sheet)
    small = load_font(None, 0, 16)
    for label, im in tiles:
        if not im:
            continue
        d.text((pad, y), label, font=small, fill=(150, 150, 160))
        sheet.paste(im, (pad, y + 18), im)
        y += im.height + 48
    sheet.save("/tmp/caption_styles.png")
    print("wrote /tmp/caption_styles.png")
