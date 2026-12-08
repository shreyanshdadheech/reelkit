"""
Score how good an image LOOKS, with no AI and no internet.

We download a lot of candidates and most of them are rubbish: tiny, blurry,
grey scans, screenshots of text. This measures each one so the good ones float
to the top and you never have to open twenty files to find the one usable image.

What it measures:
    sharpness    edge energy. Blurry scans and upscaled thumbnails score low.
    detail size  how many real pixels there are.
    contrast     flat grey scans score low.
    colour       dull images score low.
    clean edges  how plain the border of the picture is. Product renders and
                 cut out objects sit on a plain background and score high here,
                 which is exactly the "fancy render" look you want.
    shape        very wide or very thin images are painful in a vertical reel.
"""

import os

try:
    import numpy as np
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = 200_000_000
except ImportError:
    np = None
    Image = None


def _norm(x, lo, hi):
    if hi <= lo:
        return 0.0
    return max(0.0, min(1.0, (x - lo) / (hi - lo)))


def score_image(path, prefer_render=False):
    """
    Returns a dict with 'score' from 0 to 100 and the parts that made it,
    or None if the file cannot be read as an image.
    """
    if Image is None or np is None:
        return None
    try:
        im = Image.open(path)
        im.load()
        w, h = im.size
        im = im.convert("RGB")
    except Exception:
        return None
    if w < 50 or h < 50:
        return None

    side = 320
    ratio = h / w
    small = im.resize((side, max(8, int(side * ratio))), Image.BILINEAR)
    arr = np.asarray(small, dtype=np.float32)
    g = np.asarray(small.convert("L"), dtype=np.float32)

    # sharpness, a laplacian done by hand so we need no scipy
    if g.shape[0] > 4 and g.shape[1] > 4:
        lap = (g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
               - 4.0 * g[1:-1, 1:-1])
        sharp_raw = float(lap.var())
    else:
        sharp_raw = 0.0

    contrast_raw = float(g.std())

    rg = arr[:, :, 0] - arr[:, :, 1]
    yb = 0.5 * (arr[:, :, 0] + arr[:, :, 1]) - arr[:, :, 2]
    colour_raw = float(np.sqrt(rg.std() ** 2 + yb.std() ** 2)
                       + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2))

    border = np.concatenate([g[0, :], g[-1, :], g[:, 0], g[:, -1]])
    clean_raw = float(border.std())

    pixels = w * h

    sharp = _norm(sharp_raw, 40, 900)
    detail = _norm(pixels, 700 * 700, 2600 * 2600)
    contrast = _norm(contrast_raw, 18, 75)
    colour = _norm(colour_raw, 8, 60)
    clean = 1.0 - _norm(clean_raw, 6, 60)

    ar = w / h
    shape = 1.0 if 0.5 <= ar <= 2.0 else (0.55 if 0.33 <= ar <= 3.0 else 0.2)

    if prefer_render:
        wts = {"sharp": .26, "detail": .20, "contrast": .12,
               "colour": .08, "clean": .34}
    else:
        wts = {"sharp": .32, "detail": .26, "contrast": .16,
               "colour": .12, "clean": .14}

    base = (sharp * wts["sharp"] + detail * wts["detail"]
            + contrast * wts["contrast"] + colour * wts["colour"]
            + clean * wts["clean"])
    score = round(100.0 * base * shape, 1)

    return {
        "score": score, "w": w, "h": h,
        "sharp": round(sharp * 100), "detail": round(detail * 100),
        "contrast": round(contrast * 100), "colour": round(colour * 100),
        "clean": round(clean * 100),
        "mb": round(os.path.getsize(path) / 1048576, 2),
        "render_look": clean > 0.6 and sharp > 0.3,
    }


def rank(paths, prefer_render=False):
    """Score a list of files. Returns [(path, info)] best first, bad ones dropped."""
    out = []
    for p in paths:
        info = score_image(p, prefer_render)
        if info:
            out.append((p, info))
    out.sort(key=lambda x: -x[1]["score"])
    return out


if __name__ == "__main__":
    import sys
    files = sys.argv[1:]
    if not files:
        print("usage: python3 _quality.py image1.jpg image2.jpg ...")
        raise SystemExit(0)
    for p, i in rank(files):
        tag = " RENDER-LOOK" if i["render_look"] else ""
        print(f"{i['score']:>6}  {i['w']}x{i['h']:<6} sharp {i['sharp']:>3} "
              f"detail {i['detail']:>3} clean {i['clean']:>3}{tag}  "
              f"{os.path.basename(p)}")
