#!/usr/bin/env python3
"""
caption.py  -  put captions on a video, locally, free, no AI subscription, no internet.

    python3 caption.py myreel.mov
    python3 caption.py myreel.mov --device cuda      (on the Windows RTX machine)
    python3 caption.py myreel.mov --roman            (Hinglish in English letters)
    python3 caption.py myreel.mov --no-burn          (only make the .srt, do not re-render)

Always writes  myreel.srt  and  myreel.ass  next to the video (zero quality loss,
drag either one into Resolve or CapCut).
By default it also burns them in as  myreel_captioned.mp4  at CRF 13, keeping the
original resolution, so 4K stays 4K.
"""

import argparse
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (banner, die, ffmpeg_major, ffmpeg_ok, has_devanagari, ok,
                     pick_device, pick_font, probe, run, say, step, warn)
from _translit import to_roman
from _render_text import find_font, render_card
from _styles import get_style, list_styles

# friendly name -> (faster-whisper name, mlx repo)
MODELS = {
    "tiny":     ("tiny",     "mlx-community/whisper-tiny-mlx"),
    "base":     ("base",     "mlx-community/whisper-base-mlx"),
    "small":    ("small",    "mlx-community/whisper-small-mlx"),
    "medium":   ("medium",   "mlx-community/whisper-medium-mlx"),
    "large":    ("large-v3", "mlx-community/whisper-large-v3-mlx"),
    "large-v3": ("large-v3", "mlx-community/whisper-large-v3-mlx"),
    "turbo":    ("large-v3", "mlx-community/whisper-large-v3-turbo"),
}


# ------------------------------------------------------------------ audio

def extract_audio(video, wav):
    step("pulling the audio out")
    out, rc = run(["ffmpeg", "-v", "error", "-y", "-i", video,
                   "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav])
    if rc != 0 or not os.path.exists(wav) or os.path.getsize(wav) < 1000:
        die("Could not get audio out of that file. Does it have sound?\n  " + out[-400:])


# ------------------------------------------------------------------ whisper

def transcribe(wav, engine, device, compute, model_key, language, task="transcribe",
               verbose=False):
    fw_name, mlx_repo = MODELS.get(model_key, MODELS["medium"])
    words = []

    if engine == "mlx":
        step(f"transcribing with MLX ({mlx_repo.split('/')[-1]}) on the Apple GPU")
        try:
            import mlx_whisper
        except ImportError:
            die("mlx-whisper is not installed.\n  Fix it with:  pip install mlx-whisper")
        try:
            res = mlx_whisper.transcribe(wav, path_or_hf_repo=mlx_repo,
                                         word_timestamps=True, task=task,
                                         language=language, verbose=verbose)
        except Exception as e:
            die(f"MLX transcription failed: {e}\n  Try again with:  --device cpu")
        for seg in res.get("segments", []):
            for w in seg.get("words", []) or []:
                t = (w.get("word") or "").strip()
                if t:
                    words.append({"w": t, "a": float(w["start"]), "b": float(w["end"])})
        detected = res.get("language", language or "?")

    else:
        step(f"transcribing with faster-whisper ({fw_name}) on {device}")
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            die("faster-whisper is not installed.\n"
                "  Fix it with:  pip install faster-whisper")
        try:
            wm = WhisperModel(fw_name, device=device, compute_type=compute)
        except Exception as e:
            warn(f"Could not start on {device} ({e}). Falling back to CPU.")
            from faster_whisper import WhisperModel as WM2
            wm = WM2(fw_name, device="cpu", compute_type="int8")
        segs, info = wm.transcribe(wav, word_timestamps=True, language=language,
                                   task=task, vad_filter=True,
                                   vad_parameters={"min_silence_duration_ms": 400})
        for seg in segs:
            for w in (seg.words or []):
                t = (w.word or "").strip()
                if t:
                    words.append({"w": t, "a": float(w.start), "b": float(w.end)})
        detected = getattr(info, "language", language or "?")

    if not words:
        die("Whisper heard no speech in that file.")
    return words, detected


# ------------------------------------------------------------------ chunking

def chunk(words, max_words=3, max_dur=1.2, max_gap=0.45):
    """Group words into short caption cards, the way reels do it."""
    out, cur = [], []
    enders = ".?!,।"
    for w in words:
        if cur:
            gap = w["a"] - cur[-1]["b"]
            dur = w["b"] - cur[0]["a"]
            prev_ends = cur[-1]["w"][-1:] in enders
            if len(cur) >= max_words or dur >= max_dur or gap > max_gap or prev_ends:
                out.append(cur)
                cur = []
        cur.append(w)
    if cur:
        out.append(cur)

    cards = []
    for g in out:
        text = " ".join(x["w"] for x in g).strip()
        text = re.sub(r"\s+([,.?!।])", r"\1", text)
        if text:
            cards.append({"a": g[0]["a"], "b": max(g[-1]["b"], g[0]["a"] + 0.25),
                          "t": text})
    # never let two cards overlap
    for i in range(len(cards) - 1):
        if cards[i]["b"] > cards[i + 1]["a"]:
            cards[i]["b"] = max(cards[i]["a"] + 0.2, cards[i + 1]["a"] - 0.01)
    return cards


# ------------------------------------------------------------------ writers

def srt_time(t):
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s % 1) * 1000)):03d}"


def ass_time(t):
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):d}:{int(m):02d}:{s:05.2f}"


def write_srt(cards, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, c in enumerate(cards, 1):
            f.write(f"{i}\n{srt_time(c['a'])} --> {srt_time(c['b'])}\n{c['t']}\n\n")


def ass_escape(text):
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")") \
               .replace("\n", " ").strip()


def write_ass(cards, path, width, height, font, pos=0.30, size_div=22):
    fontsize = max(18, height // size_div)
    outline = max(2, height // 360)
    shadow = 0
    margin_v = int(height * pos)
    margin_h = int(width * 0.08)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Reel,{font},{fontsize},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,{outline},{shadow},2,{margin_h},{margin_h},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(header)
        for c in cards:
            f.write(f"Dialogue: 0,{ass_time(c['a'])},{ass_time(c['b'])},Reel,,0,0,0,,"
                    f"{ass_escape(c['t'])}\n")


# ------------------------------------------------------------------ burn

def burn(video, cards, out_path, width, height, font_path, font_index,
         fontsize, pos=0.30, crf=13, style=None):
    """
    Burn the captions in, keeping the original resolution.

    We draw every card ourselves with Pillow and composite it with ffmpeg's
    'overlay'. We deliberately do NOT use the 'ass' or 'drawtext' filters,
    because plenty of ffmpeg builds ship without libass and libfreetype and
    then the render just dies. 'overlay' exists in every build.
    """
    if not cards:
        die("No captions to burn.")

    tmpdir = tempfile.mkdtemp(prefix="reelkit_burn_")
    try:
        max_w = int(width * 0.86)
        inputs, chain, last = [], [], "[0:v]"
        made = 0

        for c in cards:
            if c["b"] <= c["a"]:
                continue
            img = render_card(c["t"], font_path, font_index, fontsize, max_w,
                              style)
            if img is None or img.width < 2:
                continue
            png = os.path.join(tmpdir, f"c{made:04d}.png")
            img.save(png)
            x = max(0, (width - img.width) // 2)
            y = max(0, int(height * (1.0 - pos) - img.height / 2))
            y = min(y, height - img.height)
            tag = f"[v{made}]"
            chain.append(f"{last}[{made + 1}:v]overlay=x={x}:y={y}"
                         f":eof_action=repeat"
                         f":enable='between(t,{c['a']:.3f},{c['b']:.3f})'{tag}")
            last = tag
            inputs += ["-i", png]
            made += 1

        if made == 0:
            die("Could not draw any caption cards. Is a usable font installed?")

        graph = ";".join(chain)
        # Inline is understood by every ffmpeg version. The file based options
        # keep getting renamed and removed between releases, so only reach for
        # one when the graph is genuinely too long for a command line.
        if len(graph) < 24000:
            filter_args = ["-filter_complex", graph]
        else:
            script = os.path.join(tmpdir, "filters.txt")
            with open(script, "w", encoding="utf-8") as f:
                f.write(graph)
            filter_args = (["-/filter_complex", script] if ffmpeg_major() >= 7
                           else ["-filter_complex_script", script])

        cmd = (["ffmpeg", "-v", "error", "-stats", "-y", "-i",
                os.path.abspath(video)] + inputs + filter_args +
               ["-map", last, "-map", "0:a?",
                "-c:v", "libx264", "-crf", str(crf), "-preset", "medium",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                "-c:a", "aac", "-b:a", "256k",
                os.path.abspath(out_path)])

        step(f"burning {made} caption cards in (this is the slow part)")
        out, rc = run(cmd)
        if rc != 0 or not os.path.exists(out_path):
            die("Burning failed:\n  " + out[-800:])
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)




# Instagram draws its own stuff over the bottom and the top of a reel. Text below
# about 0.23 gets covered by the caption and the buttons; above about 0.86 it hits
# the profile row. Measured on 1080x1920 in studio/refs_layout/FORMAT-SPEC.md.
SAFE_LOW, SAFE_HIGH = 0.23, 0.86
NAMED_POS = {
    "bottom": 0.24,   # as low as is safe, just above the Instagram caption
    "low": 0.30,      # the usual place for reel captions
    "middle": 0.45,   # mid frame, good when the bottom half has graphics in it
    "high": 0.62,     # above a tier list or a chart in the lower half
    "top": 0.78,      # right up near his head
}


def parse_pos(value, fallback):
    """--pos accepts a word (low, middle, high) or a number like 0.42."""
    if value is None:
        return fallback
    v = str(value).strip().lower()
    if v in NAMED_POS:
        return NAMED_POS[v]
    try:
        num = float(v)
    except ValueError:
        die(f"--pos '{value}' makes no sense.\n"
            f"  Use a word: {', '.join(NAMED_POS)}\n"
            f"  Or a number between {SAFE_LOW} and {SAFE_HIGH}, like 0.42")
    if num > 1:
        num = num / 100.0
    if num < SAFE_LOW:
        warn(f"--pos {num:.2f} is very low. Instagram's own caption and buttons "
             f"will sit on top of your words. {SAFE_LOW} is the lowest safe spot.")
    elif num > SAFE_HIGH:
        warn(f"--pos {num:.2f} is very high. It will clash with the profile row "
             f"at the top. {SAFE_HIGH} is the highest safe spot.")
    return max(0.02, min(0.97, num))


# ------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser(description="Captions for a reel, done locally.")
    ap.add_argument("video", nargs="?")
    ap.add_argument("--device", default="auto", choices=["auto", "cuda", "mlx", "cpu"],
                    help="auto picks the best one. Use cuda on the RTX machine.")
    ap.add_argument("--model", default="auto",
                    help="tiny base small medium large turbo. Default picks for you.")
    ap.add_argument("--lang", default=None,
                    help="hi, en, etc. Leave empty to auto detect.")
    ap.add_argument("--roman", action="store_true",
                    help="Hinglish written in English letters (main hoon, not मैं हूँ).")
    ap.add_argument("--english", action="store_true",
                    help="translate the speech into English captions.")
    ap.add_argument("--no-burn", action="store_true", help="only write .srt and .ass")
    ap.add_argument("--crf", type=int, default=13, help="13 is near lossless")
    ap.add_argument("--style", default="3",
                    help="1 varun, 2 sajal, 3 bold, 4 always. See --list-styles")
    ap.add_argument("--list-styles", action="store_true")
    ap.add_argument("--pos", default=None,
                    help="where the caption sits. A word: bottom, low, middle, "
                         "high, top. Or a number: 0.30 means 30 percent up from "
                         "the bottom. Leave it out to use the style's height.")
    ap.add_argument("--font", default=None, help="path to a .ttf or .otf file")
    ap.add_argument("--size", type=int, default=0,
                    help="caption height in pixels. 0 means work it out from the video.")
    ap.add_argument("--words", type=int, default=0,
                    help="words per caption card. 0 means use the style's own.")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    if a.list_styles:
        say("\nCaption styles:\n" + list_styles() + "\n")
        return

    ffmpeg_ok()
    if not a.video:
        die("Give me a video file. Example:  python3 caption.py myreel.mov")
    if not os.path.isfile(a.video):
        die(f"No such file:\n  {a.video}")
    try:
        style = get_style(a.style)
    except KeyError:
        die(f"No style called '{a.style}'.\n\n" + list_styles())
    pos = parse_pos(a.pos, style["pos"])
    words_per_card = a.words if a.words > 0 else style["words"]

    info = probe(a.video)
    if not info["acodec"]:
        die("That video has no audio track, so there is nothing to caption.")

    engine, device, compute, label = pick_device(a.device)

    model_key = a.model
    if model_key == "auto":
        model_key = "turbo" if engine == "mlx" else (
            "large-v3" if device == "cuda" else "medium")
    if model_key not in MODELS:
        die(f"Unknown model '{model_key}'. Pick one of: {', '.join(MODELS)}")

    if a.english and a.roman:
        die("Pick one: --english or --roman, not both.")
    language = a.lang
    task = "translate" if a.english else "transcribe"

    banner(f"Captioning: {os.path.basename(a.video)}")
    say(f"  {info['width']}x{info['height']}  {info['duration']:.1f}s  "
        f"{info['fps']:.0f}fps")
    say(f"  Running on: {label}   model: {model_key}")

    tmpdir = tempfile.mkdtemp(prefix="reelkit_aud_")
    wav = os.path.join(tmpdir, "audio.wav")
    try:
        extract_audio(a.video, wav)
        words, detected = transcribe(wav, engine, device, compute, model_key,
                                     language, task=task)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    cards = chunk(words, max_words=max(1, words_per_card))
    if a.roman:
        step("rewriting Devanagari into Roman Hinglish")
        for c in cards:
            c["t"] = to_roman(c["t"])
    ok(f"heard {len(words)} words, made {len(cards)} caption cards "
       f"(language: {detected})")

    stem = os.path.splitext(os.path.abspath(a.video))[0]
    srt_path, ass_path = stem + ".srt", stem + ".ass"
    all_text = " ".join(c["t"] for c in cards)
    font = pick_font(all_text, a.font)
    if has_devanagari(all_text):
        step(f"Devanagari detected, using the font: {font}")

    write_srt(cards, srt_path)
    write_ass(cards, ass_path, info["width"], info["height"], font,
              pos=pos, size_div=style["size_div"])
    ok(f"wrote {os.path.basename(srt_path)}  and  {os.path.basename(ass_path)}")

    if a.no_burn:
        say("\n  Done. Drag the .srt or .ass into your editor. "
            "Nothing was re-encoded.\n")
        return

    font_path, font_index = find_font(all_text, a.font, style)
    if font_path is None:
        warn("No font file found. Captions will look plain.")
    fontsize = a.size if a.size > 0 else max(18, info["height"] // style["size_div"])

    out_path = a.out or (stem + "_captioned.mp4")
    burn(a.video, cards, out_path, info["width"], info["height"],
         font_path, font_index, fontsize, pos=pos, crf=a.crf, style=style)
    new = probe(out_path)
    ok(f"wrote {os.path.basename(out_path)}  "
       f"({new['width']}x{new['height']}, {new['size_mb']:.0f} MB)")
    say(f"\n  Done.  {out_path}\n")


if __name__ == "__main__":
    main()
