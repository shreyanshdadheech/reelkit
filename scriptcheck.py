#!/usr/bin/env python3
"""
scriptcheck.py  -  check a reel script BEFORE you shoot it.

    python3 scriptcheck.py myscript.txt

Paste whatever ChatGPT or Gemini gave you into a text file and run this.
It checks the things a language model cannot check about itself.

Why this exists: both ChatGPT and Gemini printed a word count that was wrong.
One said 166 when it was 171. The other said 171 when it was 158, which was
under the minimum. They are not lying on purpose. They tokenize text, they do
not count words. So the counting has to happen here.

No internet, no AI, no keys.
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from _common import banner, die, ok, say, warn
except Exception:                                    # standalone fallback
    def banner(s): print("\n" + "=" * 66 + "\n  " + s + "\n" + "=" * 66)
    def ok(s): print("  PASS  " + s)
    def warn(s): print("  FAIL  " + s)
    def say(s): print(s)
    def die(s): print("ERROR: " + s); sys.exit(1)

WORDS_MIN, WORDS_MAX = 160, 180
SECONDS_MIN, SECONDS_MAX = 53, 60
PACE = 3.0                       # his measured words per second
HOOK_MAX = 12

HEDGE = ["sakta hai", "sakti hai", "sakte hain", "ho sakta", "shayad",
         "might", "possibly", "perhaps", "can affect", "may be", "maybe"]
HEDGE_WORD = ["may", "could"]    # checked as whole words only

AI_TELLS = ["let that sink in", "here's why", "here is why", "game changer",
            "game-changer", "in today's world", "delve", "furthermore",
            "moreover", "it's important to note", "buckle up"]


def strip_markers(text):
    """Remove time markers like 0s / 12s / 25s and markdown furniture."""
    out = []
    for line in text.split("\n"):
        s = line.strip()
        if re.fullmatch(r"\d+\s*s", s, re.I):        # a bare "12s" line
            continue
        if s.startswith(("#", ">", "|", "```")):
            continue
        if re.fullmatch(r"-{3,}", s):
            continue
        out.append(line)
    return "\n".join(out)


def count_words(text):
    return len([w for w in text.split() if re.search(r"\w", w)])


def main():
    ap = argparse.ArgumentParser(
        description="Check a reel script before shooting it.")
    ap.add_argument("script", help="a .txt or .md file with the teleprompter in it")
    ap.add_argument("--english", action="store_true",
                    help="skip the Hinglish specific checks")
    a = ap.parse_args()

    if not os.path.isfile(a.script):
        die(f"No such file:\n  {a.script}")

    raw = open(a.script, encoding="utf-8").read()
    body = strip_markers(raw)
    lines = [l.strip() for l in body.split("\n") if l.strip()]
    if not lines:
        die("That file has no script in it.")

    words = count_words(body)
    seconds = words / PACE

    # The hook is the first SENTENCE, not the first line. Lines wrap, so
    # line one is often three sentences and the check was nonsense.
    flat = " ".join(lines)
    m_sent = re.search(r"^(.+?[.?!])(\s|$)", flat)
    hook = m_sent.group(1) if m_sent else flat[:120]
    hook_words = count_words(hook)

    # His working pattern is: state it, then ask. "Kaise?" often comes a
    # sentence later. So look for the question anywhere in the opening.
    opening = " ".join(flat.split()[:30])
    q_pos = None
    if "?" in opening:
        q_pos = count_words(opening[:opening.index("?")]) + 1

    last = lines[-1]

    banner(f"Checking: {os.path.basename(a.script)}")
    fails = 0

    # 1. length
    if WORDS_MIN <= words <= WORDS_MAX:
        ok(f"Word count          {words}   (need {WORDS_MIN} to {WORDS_MAX})")
    else:
        warn(f"Word count          {words}   (need {WORDS_MIN} to {WORDS_MAX}, "
             f"{'add' if words < WORDS_MIN else 'cut'} "
             f"{abs(words - (WORDS_MIN if words < WORDS_MIN else WORDS_MAX))})")
        fails += 1

    if SECONDS_MIN <= seconds <= SECONDS_MAX:
        ok(f"Length              {seconds:.1f} s  (need {SECONDS_MIN} to {SECONDS_MAX})")
    else:
        warn(f"Length              {seconds:.1f} s  (need {SECONDS_MIN} to {SECONDS_MAX})")
        fails += 1

    # 2. hook
    if hook_words <= HOOK_MAX:
        ok(f"Hook length         {hook_words} words  (max {HOOK_MAX})")
    else:
        warn(f"Hook length         {hook_words} words  (max {HOOK_MAX}, "
             f"cut {hook_words - HOOK_MAX})")
        fails += 1

    if q_pos:
        ok(f"Hook question       asked at word {q_pos}  (must be in the first 30)")
    else:
        warn("NO question in the opening. The golden rule says the hook asks one")
        say("        State it, then ask. 'Kaise?' or 'Kyun?' works.")
        fails += 1

    # 3. hedging, checked on the last third where the payoff lives
    payoff_zone = " ".join(lines[max(0, len(lines) * 2 // 3):]).lower()
    found = [h for h in HEDGE if h in payoff_zone]
    found += [w for w in HEDGE_WORD
              if re.search(rf"\b{w}\b", payoff_zone)]
    if not found:
        ok("No hedge words in the payoff")
    else:
        warn(f"HEDGE WORDS in the payoff: {', '.join(found)}")
        say("        Nobody forwards a maybe. Make it decisive or change the topic.")
        fails += 1

    # 4. dashes
    dashes = re.findall(r"[–—]", raw)
    if not dashes:
        ok("No em or en dashes")
    else:
        warn(f"Found {len(dashes)} em or en dash(es). Use a comma or a full stop")
        fails += 1

    # 5. script
    if not a.english:
        dev = re.findall(r"[ऀ-ॿ]", body)
        if not dev:
            ok("Roman letters only, no Devanagari")
        else:
            warn(f"Found {len(dev)} Devanagari characters. Hinglish must be Roman")
            fails += 1

    # 6. turns. His real scripts use "par ab asli baat suno" and "matlab",
    #    not just BUT and THEREFORE, so look for all of them.
    TURNS = [r"\blekin\b", r"\bbut\b", r"\bisliye\b", r"\btherefore\b",
             r"\bpar ab\b", r"\bmatlab\b", r"\basli baat\b", r"\basli jawab\b",
             r"\bab suno\b", r"\byehi nahi\b", r"\baur ab\b", r"\bhere's the\b",
             r"\bnow here\b", r"\bexcept\b", r"\bphir bhi\b"]
    turns = sum(len(re.findall(p, body, re.I)) for p in TURNS)
    if turns >= 2:
        ok(f"Turns found         {turns}  (a turn every 10 to 15 s)")
    else:
        warn(f"Only {turns} turn(s). You need one every 10 to 15 seconds")
        say("        Words that count: lekin, par ab, matlab, isliye, asli baat, but, therefore")
        fails += 1

    # 7. the ending, three parts
    tail = " ".join(lines[-3:]).lower()
    has_comment = "comment" in tail
    has_share = "share" in tail
    has_follow = "follow" in tail
    for name, found_it in (("Comment ask", has_comment),
                           ("Share line", has_share),
                           ("Follow ask", has_follow)):
        if found_it:
            ok(f"{name:<19} present")
        else:
            warn(f"{name:<19} MISSING from the last lines")
            fails += 1

    m = re.search(r'comment\s*karo\s*[:\-]?\s*["“]?([\w]+)["”]?', tail)
    if m:
        ok(f'Comment word        "{m.group(1)}"  (must be exactly one word)')
    elif has_comment:
        warn("Comment ask is not a single word in quotes")
        say('        Right: Ek word comment karo: "pagal"')
        fails += 1

    # 8. AI tells
    low = body.lower()
    tells = [t for t in AI_TELLS if t in low]
    if not tells:
        ok("No obvious AI phrases")
    else:
        warn(f"AI phrases found: {', '.join(tells)}")
        fails += 1

    # summary
    say("")
    if fails == 0:
        banner("READY TO SHOOT")
    else:
        banner(f"{fails} PROBLEM(S). Fix these before you shoot.")
    say("")
    say(f"  Hook   : {hook[:70]}")
    say(f"  Ending : {last[:70]}")
    say("")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
