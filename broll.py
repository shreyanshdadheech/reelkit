#!/usr/bin/env python3
"""
broll.py  -  find free VIDEO clips for a script. No account, no key, no payment.

    python3 broll.py myscript.md
    python3 broll.py --terms "rocket launch, data centre" --out /tmp/clips
    python3 broll.py myscript.md --seconds 8      trim every clip to 8 seconds

Makes  myscript_broll/  holding the clips, plus INDEX.md and CREDITS.md.

Where the clips come from, all free and all legal to use:
    NASA              rockets, space, Earth, launches. Public domain.
    Internet Archive  a huge public domain film and video library.
    Wikimedia Commons Creative Commons video of real objects and places.

Clips are trimmed and converted to 1080x1920 so they drop straight into a reel.
Use --keep-original if you would rather cut them yourself.
"""

import argparse
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (C_DIM, C_END, banner, die, fetch, fetch_json, ffmpeg_ok,
                     human_time, ok, ollama_models, probe, run, safe_name, say,
                     step, warn)
from images import (contextualise, detect_domain, read_lines, terms_heuristic,
                    terms_with_ollama, WORDS_PER_SEC)

TIMEOUT = 30
VIDEO_EXT = (".mp4", ".webm", ".ogv", ".mov", ".m4v", ".mpeg", ".mpg", ".avi")


# ------------------------------------------------------------------ sources

def src_nasa_video(term, limit):
    out = []
    try:
        url = ("https://images-api.nasa.gov/search?media_type=video&q=" +
               urllib.parse.quote(term))
        items = fetch_json(url, TIMEOUT)["collection"]["items"][:limit]
    except Exception:
        return out
    for it in items:
        try:
            d = it["data"][0]
            coll = it.get("href")
            if not coll:
                continue
            files = fetch_json(coll, TIMEOUT)
            mp4s = [f for f in files if f.lower().endswith(".mp4")]
            if not mp4s:
                continue
            # the middle sized one, not the giant original
            mp4s.sort(key=lambda u: ("orig" in u.lower(), len(u)))
            out.append({"url": mp4s[0], "title": d.get("title", term)[:70],
                        "author": d.get("center", "NASA"),
                        "license": "Public domain (NASA)",
                        "page": d.get("nasa_id", mp4s[0]), "source": "nasa"})
        except Exception:
            continue
    return out


def src_archive(term, limit):
    out = []
    try:
        q = urllib.parse.quote(f'title:("{term}") AND mediatype:(movies)')
        url = (f"https://archive.org/advancedsearch.php?q={q}"
               f"&fl%5B%5D=identifier&fl%5B%5D=title&rows={limit}"
               f"&page=1&output=json")
        docs = fetch_json(url, TIMEOUT)["response"]["docs"]
    except Exception:
        return out
    for d in docs:
        ident = d.get("identifier")
        if not ident:
            continue
        try:
            meta = fetch_json(f"https://archive.org/metadata/{ident}", TIMEOUT)
            files = meta.get("files", [])
            vids = [f for f in files
                    if f.get("name", "").lower().endswith((".mp4", ".ogv"))
                    and int(f.get("size") or 0) < 240_000_000]
            if not vids:
                continue
            vids.sort(key=lambda f: int(f.get("size") or 0))
            pick = vids[len(vids) // 2]
            out.append({
                "url": f"https://archive.org/download/{ident}/"
                       + urllib.parse.quote(pick["name"]),
                "title": str(d.get("title", ident))[:70],
                "author": "Internet Archive",
                "license": "see item page (public domain or CC)",
                "page": f"https://archive.org/details/{ident}",
                "source": "archive"})
        except Exception:
            continue
    return out


def src_wikimedia_video(term, limit):
    out = []
    url = ("https://commons.wikimedia.org/w/api.php?action=query&format=json"
           "&generator=search&gsrsearch=" +
           urllib.parse.quote(f"filetype:video {term}") +
           f"&gsrlimit={limit}&gsrnamespace=6"
           "&prop=imageinfo&iiprop=url|size|extmetadata")
    try:
        pages = fetch_json(url, TIMEOUT).get("query", {}).get("pages", {})
    except Exception:
        return out
    for p in pages.values():
        ii = (p.get("imageinfo") or [{}])[0]
        u = ii.get("url")
        if not u or not u.lower().endswith(VIDEO_EXT):
            continue
        ex = ii.get("extmetadata", {})
        out.append({"url": u,
                    "title": p.get("title", "").replace("File:", "")[:70],
                    "author": "Wikimedia contributor",
                    "license": ex.get("LicenseShortName", {}).get("value", "CC"),
                    "page": ii.get("descriptionurl", u),
                    "source": "wikimedia"})
    return out


SPACEY = ("rocket", "space", "nasa", "planet", "mars", "moon", "satellite",
          "orbit", "launch", "earth", "astronaut", "telescope", "galaxy", "star")


def search_video(term, limit):
    order = [src_archive, src_wikimedia_video, src_nasa_video]
    if any(k in term.lower() for k in SPACEY):
        order = [src_nasa_video, src_wikimedia_video, src_archive]
    found, seen = [], set()
    for fn in order:
        for r in fn(term, limit + 2):
            if r["url"] in seen:
                continue
            seen.add(r["url"])
            found.append(r)
        if len(found) >= limit:
            break
    return found[:limit]


# ------------------------------------------------------------------ fetching

def grab(rec, dest_base, seconds, vertical, keep_original):
    """Download, then trim and reframe unless told not to."""
    raw = dest_base + "_raw" + os.path.splitext(
        urllib.parse.urlparse(rec["url"]).path)[1].lower()
    try:
        data = fetch(rec["url"], 90)
    except Exception:
        return None
    if len(data) < 60_000:
        return None
    try:
        with open(raw, "wb") as f:
            f.write(data)
    except OSError:
        return None

    out, rc = run(["ffprobe", "-v", "quiet", "-show_streams", raw])
    if rc != 0 or "codec_type=video" not in out:
        os.remove(raw)
        return None

    if keep_original:
        rec["path"] = raw
        rec["file"] = os.path.basename(raw)
        return rec

    final = dest_base + ".mp4"
    vf = ("scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
          "crop=1080:1920") if vertical else "scale=1080:-2:flags=lanczos"
    cmd = ["ffmpeg", "-v", "error", "-y", "-t", str(seconds), "-i", raw,
           "-vf", vf, "-an", "-c:v", "libx264", "-crf", "18",
           "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "30", final]
    _, rc = run(cmd)
    try:
        os.remove(raw)
    except OSError:
        pass
    if rc != 0 or not os.path.exists(final):
        return None
    rec["path"] = final
    rec["file"] = os.path.basename(final)
    return rec


# ------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser(description="Find free b-roll video for a script.")
    ap.add_argument("script", nargs="?")
    ap.add_argument("--terms")
    ap.add_argument("--out", default=None)
    ap.add_argument("--per-line", type=int, default=1)
    ap.add_argument("--per-term", type=int, default=2)
    ap.add_argument("--seconds", type=float, default=6.0,
                    help="trim each clip to this many seconds")
    ap.add_argument("--keep-original", action="store_true",
                    help="do not trim or reframe, give me the raw file")
    ap.add_argument("--wide", action="store_true",
                    help="keep it landscape instead of 1080x1920")
    ap.add_argument("--no-ollama", action="store_true")
    a = ap.parse_args()

    ffmpeg_ok()
    if not a.script and not a.terms:
        die('Give me a script file, or --terms "rocket launch, data centre"')

    if a.terms:
        lines = [t.strip() for t in a.terms.split(",") if t.strip()]
        per_line_terms = {i: [t] for i, t in enumerate(lines)}
        folder = a.out or os.path.join(os.getcwd(), "reelkit_broll")
        title = "search terms"
    else:
        if not os.path.isfile(a.script):
            die(f"No such file:\n  {a.script}")
        lines = read_lines(a.script)
        if not lines:
            die("I could not find any sentences in that file.")
        folder = a.out or (os.path.splitext(os.path.abspath(a.script))[0] + "_broll")
        title = os.path.basename(a.script)
        per_line_terms = None

    os.makedirs(folder, exist_ok=True)
    banner(f"Finding video clips for: {title}")
    say(f"  {len(lines)} line(s)   ->   {folder}")

    if per_line_terms is None:
        if not a.no_ollama and ollama_models():
            step("asking your local model to choose the search words")
            per_line_terms = terms_with_ollama(lines, a.per_line)
        if not per_line_terms:
            step("choosing search words")
            per_line_terms = {i: terms_heuristic(ln, a.per_line)
                              for i, ln in enumerate(lines)}

    every = [t for v in per_line_terms.values() for t in v]
    domain = detect_domain(every)
    if domain:
        step(f"this script is about: {domain}")

    at, running = {}, 0
    for i, ln in enumerate(lines):
        at[i] = running / WORDS_PER_SEC
        running += len(ln.split())

    index, credits, cache = [], [], {}
    got = 0
    for i, ln in enumerate(lines):
        words = per_line_terms.get(i) or []
        picked = []
        for term in words:
            query = contextualise(term, domain)
            if query not in cache:
                cache[query] = search_video(query, a.per_term + 2)
            for n, rec in enumerate(cache[query][:a.per_term + 2]):
                if len(picked) >= a.per_term:
                    break
                base = os.path.join(folder, f"L{i+1:02d}_"
                                            f"{safe_name(term, 24)}_"
                                            f"{rec['source']}{n+1}")
                if os.path.exists(base + ".mp4"):
                    continue
                r2 = grab(dict(rec), base, a.seconds, not a.wide,
                          a.keep_original)
                if r2:
                    picked.append(r2)
                    credits.append(r2)
                    got += 1
        say(f"{C_DIM}    line {i+1:>2}  {human_time(at[i])}  "
            f"[{', '.join(words) or 'nothing'}]  -> {len(picked)} clip(s){C_END}")
        index.append((i, at[i], ln, picked))

    if got == 0:
        die("No clips found. Video is much thinner than images on the free "
            "libraries. Try --terms with simpler, more physical words.")

    with open(os.path.join(folder, "INDEX.md"), "w", encoding="utf-8") as f:
        f.write(f"# B-roll for {title}\n\n")
        for i, t, ln, picked in index:
            f.write(f"### {human_time(t)}  line {i+1}\n> {ln}\n\n")
            for r in picked:
                f.write(f"- `{r['file']}`  ({r['source']})\n")
            if not picked:
                f.write("- nothing found, shoot this one yourself\n")
            f.write("\n")

    with open(os.path.join(folder, "CREDITS.md"), "w", encoding="utf-8") as f:
        f.write("# Credits and licences\n\n")
        f.write("| file | title | author | licence | source |\n|---|---|---|---|---|\n")
        for r in credits:
            f.write(f"| `{r['file']}` | {r['title']} | {r['author']} | "
                    f"{r['license']} | {r['page']} |\n")

    covered = sum(1 for _, _, _, p in index if p)
    say("")
    banner("What I did")
    say(f"  searched     {len(cache)} terms on NASA, Internet Archive and Wikimedia")
    say(f"  downloaded   {got} video clips")
    if not a.keep_original:
        say(f"  trimmed      each to {a.seconds:g}s"
            + ("" if a.wide else " and reframed to 1080x1920"))
    say(f"  covered      {covered} of {len(lines)} lines")
    say(f"  wrote        INDEX.md and CREDITS.md")
    say(f"\n  Folder:  {folder}\n")


if __name__ == "__main__":
    main()
