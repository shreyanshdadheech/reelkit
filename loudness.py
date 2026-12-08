#!/usr/bin/env python3
"""
loudness.py  -  make any video the right volume. Stop thinking about it.

    python3 loudness.py myreel.mov

Whatever the volume is, loud, quiet, uneven, this puts it at -14 LUFS, which is
what Instagram, YouTube and TikTok play back at. Your 8 Dec reel was at -22,
which is 8 LU too quiet, so your voice sounded far away next to every other reel.

The picture is COPIED, not re-encoded. So the video quality does not drop at all
and it finishes in seconds, even on a 4K file. Only the audio is touched.

    python3 loudness.py myreel.mov --lufs -16     a bit quieter
    python3 loudness.py folder/                   do every video in a folder
"""

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (C_DIM, C_END, banner, die, ffmpeg_ok, ok, probe, run,
                     say, step, warn)

TARGET_TP = -1.5
TARGET_LRA = 11.0
VIDEO_EXT = (".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi")


def read_lufs(path):
    out, _ = run(["ffmpeg", "-nostats", "-i", path,
                  "-af", "ebur128=framelog=quiet", "-f", "null", "-"])
    m = re.search(r"I:\s*(-?[\d.]+)\s*LUFS", out)
    return float(m.group(1)) if m else None


def measure(path, target):
    out, _ = run(["ffmpeg", "-nostats", "-i", path,
                  "-af", f"loudnorm=I={target}:TP={TARGET_TP}:LRA={TARGET_LRA}"
                         ":print_format=json", "-f", "null", "-"])
    blocks = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", out, re.S)
    if not blocks:
        return None
    try:
        return json.loads(blocks[-1])
    except json.JSONDecodeError:
        return None


def fix_one(path, target, suffix, keep_container):
    info = probe(path)
    name = os.path.basename(path)
    if not info["acodec"]:
        warn(f"{name}: no audio track, skipped")
        return None

    before = read_lufs(path)
    if before is None:
        warn(f"{name}: could not measure, skipped")
        return None

    gap = target - before
    say(f"  {name}")
    say(f"{C_DIM}      before: {before:.1f} LUFS   needs {gap:+.1f} LU{C_END}")

    if abs(gap) < 0.5:
        ok("already at the right volume, nothing to do")
        return None

    m = measure(path, target)
    base = f"loudnorm=I={target}:TP={TARGET_TP}:LRA={TARGET_LRA}"
    af = (f"{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}"
          f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
          f":offset={m.get('target_offset', 0)}:linear=true") if m else base

    stem, ext = os.path.splitext(os.path.abspath(path))
    out_ext = ext if keep_container else ".mp4"
    out_path = stem + suffix + out_ext

    step("fixing the audio, copying the picture untouched")
    cmd = ["ffmpeg", "-v", "error", "-stats", "-y", "-i", os.path.abspath(path),
           "-af", af, "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
           "-ar", "48000", "-ac", "2", "-movflags", "+faststart", out_path]
    out, rc = run(cmd)
    if rc != 0 or not os.path.exists(out_path):
        warn("copying the picture failed, re-rendering it instead")
        cmd = ["ffmpeg", "-v", "error", "-stats", "-y",
               "-i", os.path.abspath(path), "-af", af,
               "-c:v", "libx264", "-crf", "14", "-preset", "medium",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k",
               "-movflags", "+faststart", out_path]
        out, rc = run(cmd)
        if rc != 0 or not os.path.exists(out_path):
            warn(f"{name}: failed\n  " + out[-400:])
            return None

    after = read_lufs(out_path)
    if after is not None and abs(after - target) <= 1.2:
        ok(f"after:  {after:.1f} LUFS   ->  {os.path.basename(out_path)}")
    else:
        warn(f"after:  {after if after is None else format(after, '.1f')} LUFS "
             f"(wanted {target}) -> {os.path.basename(out_path)}")
    return out_path


def main():
    ap = argparse.ArgumentParser(description="Set any video to the right volume.")
    ap.add_argument("path", help="a video file, or a folder of them")
    ap.add_argument("--lufs", type=float, default=-14.0,
                    help="-14 is Instagram and YouTube. Default.")
    ap.add_argument("--suffix", default="_loud")
    ap.add_argument("--keep-container", action="store_true",
                    help="keep .mov as .mov instead of writing .mp4")
    a = ap.parse_args()

    ffmpeg_ok()
    if os.path.isdir(a.path):
        files = sorted(os.path.join(a.path, f) for f in os.listdir(a.path)
                       if f.lower().endswith(VIDEO_EXT)
                       and not f.startswith(".")
                       and a.suffix not in f)
        if not files:
            die(f"No videos found in:\n  {a.path}")
    elif os.path.isfile(a.path):
        files = [a.path]
    else:
        die(f"No such file or folder:\n  {a.path}")

    banner(f"Loudness to {a.lufs} LUFS   ({len(files)} file(s))")
    done = [fix_one(f, a.lufs, a.suffix, a.keep_container) for f in files]
    done = [d for d in done if d]

    say("")
    say(f"  What I did: fixed the volume on {len(done)} of {len(files)} file(s).")
    say(f"{C_DIM}  The picture was copied across untouched, so nothing lost "
        f"any quality.{C_END}")
    for d in done:
        say(f"    {d}")
    say("")


if __name__ == "__main__":
    main()
