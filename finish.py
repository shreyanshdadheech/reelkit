#!/usr/bin/env python3
"""
finish.py  -  make a reel ready to upload. Run this LAST, on every video.

    python3 finish.py myreel.mov

It does the three things that went wrong on the 8 Dec reel, automatically:
  1. brings the volume to -14 LUFS, which is what Instagram plays at
     (that reel was at -22, so it sounded far away next to everyone else)
  2. puts it at 1080x1920 H.264, so a 400 MB 4K master becomes a normal upload
  3. writes clean AAC audio and moves the index to the front so it starts fast

Writes  myreel_FINAL.mp4  next to the original. Your original is never touched.
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (banner, die, ffmpeg_ok, ok, probe, run, say, step, warn)

TARGET_I = -14.0
TARGET_TP = -1.5
TARGET_LRA = 11.0


def measure_loudness(path):
    """Pass one of two: find out how loud it actually is."""
    step("measuring the loudness")
    out, _ = run(["ffmpeg", "-nostats", "-i", path,
                  "-af", f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}"
                         ":print_format=json",
                  "-f", "null", "-"])
    blocks = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", out, re.S)
    if not blocks:
        warn("Could not measure the loudness. Falling back to a single pass.")
        return None
    try:
        return json.loads(blocks[-1])
    except json.JSONDecodeError:
        return None


def current_lufs(path):
    out, _ = run(["ffmpeg", "-nostats", "-i", path,
                  "-af", "ebur128=framelog=quiet", "-f", "null", "-"])
    m = re.search(r"I:\s*(-?[\d.]+)\s*LUFS", out)
    return float(m.group(1)) if m else None


def build_video_filter(info, target_w, target_h, mode):
    w, h = info["width"], info["height"]
    if w == target_w and h == target_h:
        return None
    src_ar = w / h
    dst_ar = target_w / target_h
    if abs(src_ar - dst_ar) < 0.01:
        return f"scale={target_w}:{target_h}:flags=lanczos"
    if mode == "pad":
        return (f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease"
                f":flags=lanczos,"
                f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2:color=black")
    return (f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase"
            f":flags=lanczos,crop={target_w}:{target_h}")


def main():
    ap = argparse.ArgumentParser(description="Get a reel ready to upload.")
    ap.add_argument("video")
    ap.add_argument("--lufs", type=float, default=TARGET_I,
                    help="loudness target. -14 is what Instagram uses.")
    ap.add_argument("--size", default="1080x1920",
                    help="1080x1920 for reels. Use 'keep' to leave it alone.")
    ap.add_argument("--fit", choices=["crop", "pad"], default="crop",
                    help="crop fills the frame, pad adds black bars")
    ap.add_argument("--crf", type=int, default=16,
                    help="16 is excellent for upload. Lower is bigger.")
    ap.add_argument("--no-audio-fix", action="store_true")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    ffmpeg_ok()
    if not os.path.isfile(a.video):
        die(f"No such file:\n  {a.video}")

    info = probe(a.video)
    banner(f"Finishing: {os.path.basename(a.video)}")
    say(f"  in : {info['width']}x{info['height']}  {info['duration']:.1f}s  "
        f"{info['size_mb']:.0f} MB")

    before = current_lufs(a.video) if info["acodec"] else None
    if before is not None:
        gap = a.lufs - before
        say(f"  loudness now: {before:.1f} LUFS "
            f"({'needs ' + format(gap, '+.1f') + ' LU' if abs(gap) > 0.7 else 'already fine'})")

    if a.size.lower() == "keep":
        vf = None
        tw, th = info["width"], info["height"]
    else:
        try:
            tw, th = (int(x) for x in a.size.lower().split("x"))
        except ValueError:
            die("--size must look like 1080x1920, or be the word 'keep'")
        vf = build_video_filter(info, tw, th, a.fit)

    af = None
    if info["acodec"] and not a.no_audio_fix:
        m = measure_loudness(a.video)
        base = f"loudnorm=I={a.lufs}:TP={TARGET_TP}:LRA={TARGET_LRA}"
        if m:
            af = (f"{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}"
                  f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
                  f":offset={m.get('target_offset', 0)}:linear=true:print_format=summary")
        else:
            af = base
    elif not info["acodec"]:
        warn("This video has no audio track.")

    out_path = a.out or (os.path.splitext(os.path.abspath(a.video))[0] + "_FINAL.mp4")

    cmd = ["ffmpeg", "-v", "error", "-stats", "-y", "-i", os.path.abspath(a.video)]
    if vf:
        cmd += ["-vf", vf]
    if af:
        cmd += ["-af", af]
    cmd += ["-c:v", "libx264", "-crf", str(a.crf), "-preset", "slow",
            "-profile:v", "high", "-level", "4.2", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", "-r", "30"]
    cmd += (["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
            if info["acodec"] else ["-an"])
    cmd += [out_path]

    step("re-rendering")
    out, rc = run(cmd)
    if rc != 0 or not os.path.exists(out_path):
        die("Render failed:\n  " + out[-800:])

    new = probe(out_path)
    after = current_lufs(out_path) if new["acodec"] else None
    ok(f"out: {new['width']}x{new['height']}  {new['duration']:.1f}s  "
       f"{new['size_mb']:.0f} MB")
    if after is not None:
        good = abs(after - a.lufs) <= 1.2
        (ok if good else warn)(f"loudness now {after:.1f} LUFS "
                               f"(target {a.lufs})")
    say(f"\n  Ready to upload:  {out_path}")
    say(f"  Now check it:     python3 check.py \"{out_path}\"\n")


if __name__ == "__main__":
    main()
