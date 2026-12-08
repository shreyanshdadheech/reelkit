#!/usr/bin/env python3
"""
check.py  -  judge a reel BEFORE you post it. No AI, no tokens, no internet.

    python3 check.py myreel_FINAL.mp4

It measures the things that actually killed the 8 Dec tier ranking reel:
  1. loudness          (it was 8 LU too quiet)
  2. a dead opening    (nothing moved for the first 10.7 seconds)
  3. long still patches in the middle
  4. duration and export settings

Then it lays out the opening and the ending as two picture strips, because
"is my payoff actually visible" is the one thing only your own eyes can judge.
That is exactly what went wrong: the S tier was never shown.
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (C_BAD, C_DIM, C_END, C_OK, C_WARN, banner, die, ffmpeg_ok,
                     ok, probe, run, say)

DUR_MIN, DUR_MAX = 50.0, 62.0
LUFS_MIN, LUFS_MAX = -15.5, -12.5
FIRST_CHANGE_MAX = 3.0
GAP_MAX = 5.0
SIZE_WARN_MB = 200
SCENE_THRESHOLD = 0.10

PASS, CHECK, FAIL = "pass", "look", "FAIL"


def loudness(path):
    out, _ = run(["ffmpeg", "-nostats", "-i", path,
                  "-af", "ebur128=framelog=quiet", "-f", "null", "-"])
    i = re.search(r"I:\s*(-?[\d.]+)\s*LUFS", out)
    lra = re.search(r"LRA:\s*(-?[\d.]+)\s*LU", out)
    return (float(i.group(1)) if i else None,
            float(lra.group(1)) if lra else None)


def changes(path):
    out, _ = run(["ffmpeg", "-nostats", "-v", "info", "-i", path, "-an",
                  "-vf", f"select='gt(scene,{SCENE_THRESHOLD})',showinfo",
                  "-f", "null", "-"])
    return sorted({round(float(t), 2) for t in re.findall(r"pts_time:([\d.]+)", out)})


def silences(path):
    out, _ = run(["ffmpeg", "-nostats", "-v", "info", "-i", path, "-vn",
                  "-af", "silencedetect=n=-32dB:d=0.35", "-f", "null", "-"])
    d = [float(x) for x in re.findall(r"silence_duration:\s*([\d.]+)", out)]
    return (max(d) if d else 0.0), len(d)


def strips(path, duration, outdir):
    os.makedirs(outdir, exist_ok=True)
    made = []
    jobs = [("OPENING_first_3s.png", "0", "3", "fps=2,scale=270:480,tile=6x1"),
            ("ENDING_last_6s.png", f"{max(0.0, duration - 6.0):.2f}", "6",
             "fps=1,scale=270:480,tile=6x1")]
    for name, ss, t, vf in jobs:
        p = os.path.join(outdir, name)
        _, rc = run(["ffmpeg", "-v", "error", "-y", "-ss", ss, "-t", t,
                     "-i", path, "-vf", vf, "-frames:v", "1", p])
        if rc == 0 and os.path.exists(p):
            made.append(p)
    return made


def row(label, value, verdict, note=""):
    colour = {PASS: C_OK, CHECK: C_WARN, FAIL: C_BAD}[verdict]
    print(f"  {colour}[{verdict:^4}]{C_END}  {label:<24} {value:<16} {C_DIM}{note}{C_END}")


def main():
    ap = argparse.ArgumentParser(description="Check a reel before posting.")
    ap.add_argument("video")
    ap.add_argument("--long", action="store_true",
                    help="skip the 50 to 62 second rule (for long form)")
    a = ap.parse_args()

    ffmpeg_ok()
    if not os.path.isfile(a.video):
        die(f"No such file:\n  {a.video}")

    info = probe(a.video)
    banner(f"Checking: {os.path.basename(a.video)}")
    say(f"{C_DIM}  measuring, about 30 seconds for a 1 minute reel{C_END}\n")

    lufs, lra = loudness(a.video) if info["acodec"] else (None, None)
    cuts = changes(a.video)
    sil_max, sil_n = silences(a.video) if info["acodec"] else (0.0, 0)
    dur = info["duration"]

    fails = looks = 0

    v = PASS if (a.long or DUR_MIN <= dur <= DUR_MAX) else CHECK
    row("Duration", f"{dur:.1f} s", v,
        "" if v == PASS else f"reels do best at {DUR_MIN:.0f} to {DUR_MAX:.0f} s")
    looks += v == CHECK

    res = f"{info['width']}x{info['height']}"
    v = PASS if res == "1080x1920" else CHECK
    row("Resolution", res, v, "" if v == PASS else "run finish.py to fix")
    looks += v == CHECK

    v = PASS if info["size_mb"] < SIZE_WARN_MB else CHECK
    row("File size", f"{info['size_mb']:.0f} MB", v,
        "" if v == PASS else "run finish.py to fix")
    looks += v == CHECK

    if lufs is None:
        row("Loudness", "no audio", FAIL, "this reel is silent")
        fails += 1
    elif LUFS_MIN <= lufs <= LUFS_MAX:
        row("Loudness", f"{lufs:.1f} LUFS", PASS)
    else:
        off = -14.0 - lufs
        row("Loudness", f"{lufs:.1f} LUFS", FAIL,
            f"{abs(off):.1f} LU too {'quiet' if off > 0 else 'loud'}, "
            f"run finish.py")
        fails += 1

    if not cuts:
        row("First change", "never", FAIL, "the frame never changes at all")
        fails += 1
    else:
        first = cuts[0]
        v = PASS if first <= FIRST_CHANGE_MAX else FAIL
        row("First change", f"{first:.1f} s", v,
            "" if v == PASS else f"nothing moves for {first:.1f} s, they leave")
        fails += v == FAIL

        marks = [0.0] + cuts + [dur]
        gaps = [(marks[i + 1] - marks[i], marks[i]) for i in range(len(marks) - 1)]
        worst, at = max(gaps)
        v = PASS if worst <= GAP_MAX else CHECK
        row("Longest still bit", f"{worst:.1f} s", v,
            "" if v == PASS else f"starts at {at:.1f} s, put something there")
        looks += v == CHECK
        row("Visual changes", str(len(cuts)), PASS,
            f"about 1 every {dur / len(cuts):.1f} s")

    if info["acodec"]:
        v = PASS if sil_max <= 0.8 else CHECK
        row("Longest dead air", f"{sil_max:.2f} s", v, f"{sil_n} pause(s) over 0.35 s")
        looks += v == CHECK

    say(f"{C_DIM}  {'=' * 66}{C_END}")

    made = strips(a.video, dur, os.path.join(os.path.dirname(os.path.abspath(a.video)),
                                             "_check"))
    if made:
        say("\n  Open these two. The computer cannot judge them, only you can:\n")
        for m in made:
            say(f"    {m}")
        say(f"\n{C_DIM}    OPENING: do they know what this is about by frame 2?")
        say("    ENDING : is the thing you promised actually VISIBLE, not covered?"
            f"{C_END}")

    say("")
    if fails:
        say(f"{C_BAD}  {fails} FAIL. Fix these before you post.{C_END}\n")
        sys.exit(1)
    if looks:
        say(f"{C_WARN}  No fails, {looks} worth a look. Probably fine.{C_END}\n")
    else:
        say(f"{C_OK}  Clean. Post it.{C_END}\n")


if __name__ == "__main__":
    main()
