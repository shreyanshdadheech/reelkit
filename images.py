#!/usr/bin/env python3
"""
images.py  -  read a script, go and find the pictures for it. Free, legal, local.

    python3 images.py myscript.md
    python3 images.py myscript.md --cutout          (also make see through PNGs)
    python3 images.py --terms "rtx 3060, dilution refrigerator" --out /tmp/pics

Makes a folder called  myscript_images/  next to the script, holding:
    the images, named by which line of the script they belong to
    INDEX.md    which picture goes with which line, and roughly when it is said
    CREDITS.md  the licence and link for every single file

Where the pictures come from, all free and no account needed:
    Wikimedia Commons  real objects, machines, labs, equipment, people
    Openverse          Flickr and friends, everything Creative Commons
    NASA               space, planets, rockets, telescopes

It works on its own. If 'ollama serve' is running it uses your local model to
choose better search words, but it never needs it.
"""

import argparse
import json
import os
import re
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _quality import rank as rank_images
from _common import (C_DIM, C_END, banner, die, fetch, fetch_json, ok,
                     ollama_ask, ollama_models, safe_name, say, step, warn,
                     human_time)

WORDS_PER_SEC = 2.8          # how fast he actually speaks
MIN_WIDTH = 700
TIMEOUT = 25

STOP = set("""
a an the and or but if then than that this these those is are was were be been being am
of in on at to for from by with without into onto over under about as it its it's he she
they them his her their we us our you your i me my mine do does did done have has had
will would can could should shall may might must not no nor so very just only also even
what which who whom whose when where why how all any both each few more most other some
such own same too s t don now get got go goes going make makes made take takes say says
one two three new old first last next thing things way ways lot lots really actually
basically literally
ye yeh wo woh ka ki ke ko se me mein par pe hai hain hoon ho tha thi the hua hui aur ya
lekin agar to toh phir ab abhi sab kuch bahut thoda zyada main mera meri mere hum humein
tum tumhe aap aapko kya kyun kaise kahan kaun nahi na mat bhi hi jo ki ek do bohot
karna karta karte kiya karo liye wala wali wale sakta sakte sakti chahiye matlab yaar
bhai dekho suno bolo jaise waise iska uska unka isme usme agar warna bas sirf
sabse isse usse jhooth sach khareed kharid daal daalta daalte lagta lagti pata
chalta chalti milta milti dekha dekhi suna suni raha rahi rahe hota hoti hote
banana banata banate samajh soch socha pehle baad andar bahar upar niche saath
scratch overpriced worth genuinely obviously basically fairly simply honestly
best better worse good bad great nice cool amazing awesome crazy insane
machine machines device devices thing things stuff
january february march april may june july august september october november december
""".split())

# Words that mean "there is a real object here you can photograph"
VISUAL = set("""
computer pc laptop desktop server chip processor cpu gpu graphics card ram memory ssd
drive motherboard cooler fan monitor screen phone smartphone tablet watch camera lens
robot drone satellite rocket telescope microscope reactor engine turbine battery cable
factory lab laboratory machine printer scanner headset keyboard mouse console
planet star galaxy nebula moon sun earth mars jupiter asteroid comet spacecraft rover
car bike truck train plane aircraft jet ship submarine bridge tower building office
brain heart cell dna virus bacteria atom molecule crystal magnet laser mirror
money cash coin note currency gold diamond card wallet bank building stadium
quantum refrigerator cryostat accelerator collider antenna radar
""".split())

# A term is only worth searching if it is a real thing: a product code, a proper
# noun, or a concrete English noun. A Hinglish verb returns nothing but junk.
EXTRA_OK = set("""
ai model models data chip chips server servers cloud silicon wafer wafers
price prices cost money budget market factory plant mine mining
man woman people crowd city street road office home house room desk table
food water fire ice snow tree forest mountain river ocean sky cloud
dog cat bird fish animal plant flower
king queen soldier army police doctor teacher student worker farmer
book paper pen letter map flag coin stamp clock calendar
rocket launch landing orbit mission crew module lander capsule
""".split())

# Single generic words find the wrong thing. "ram" finds a Hindu deity, "machine"
# finds a washing machine. So we work out what the whole script is ABOUT and glue
# that on to any term that is too generic to stand on its own.
DOMAINS = {
    "computer hardware": set("""ram ssd nvme gpu cpu pc laptop desktop computer
        motherboard ddr4 ddr5 hbm chip processor graphics vram memory cooler psu
        wafer silicon macbook mac windows intel amd nvidia rtx geforce ryzen
        gaming server render""".split()),
    "spacecraft": set("""planet star galaxy nebula rocket nasa satellite telescope
        orbit moon mars jupiter saturn asteroid comet spacecraft rover astronaut
        launch mission crew lander capsule solar cosmic universe""".split()),
    "finance": set("""rupee rupees crore lakh price market stock bank money cash
        currency investment profit revenue economy inflation loan""".split()),
    "laboratory": set("""quantum refrigerator cryostat accelerator collider atom
        molecule laser microscope reactor physics experiment laboratory""".split()),
}
# words that mean nothing on their own in an image search
TOO_GENERIC = set("""machine device thing system unit item object stuff gear kit
    power card board drive model memory chip part component product tool""".split())

AMBIGUOUS = {
    "ram": "RAM memory module",
    "memory": "RAM memory module",
    "chip": "silicon chip microprocessor",
    "board": "circuit board",
    "card": "graphics card",
    "battery": "battery cell",
    "air": "MacBook Air laptop",
    "mac": "Apple Mac computer",
    "windows": "Windows laptop computer",
    "apple": "Apple company logo",
}


def detect_domain(all_terms):
    """Work out what this script is about, from every term we picked."""
    words = set()
    for t in all_terms:
        words.update(t.lower().split())
    best, best_n = None, 0
    for name, vocab in DOMAINS.items():
        n = len(words & vocab)
        if n > best_n:
            best, best_n = name, n
    return best if best_n >= 2 else None


def contextualise(term, domain):
    """Make a weak search term specific enough to find the right picture."""
    t = term.strip().lower()
    if t in AMBIGUOUS:
        t = AMBIGUOUS[t]
    words = t.split()
    if len(words) == 1 and domain and (t in TOO_GENERIC or len(t) <= 4):
        t = f"{t} {domain}"
    return t


MODEL_PAT = re.compile(r"\b(?:[A-Z]{2,}[\s-]?\d{2,5}[A-Za-z]*|[A-Z][a-z]+\s?\d{1,3}\b)")
PROPER_PAT = re.compile(r"\b([A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){0,2})\b")
DEV_PAT = re.compile(r"[ऀ-ॿ]")


# ------------------------------------------------------------- script reading

META_PAT = re.compile(
    r"^(language|source|format|note|notes|pace|structure|title|hook|payoff|"
    r"cta|duration|words|result|changed from|machine checked|every word|"
    r"nothing was|only cutting|shoot|version|script)\b[: ]", re.I)

# Hinglish teleprompter scripts are one long breath with no full stops, so we
# break them where a person actually pauses.
SPLIT_PAT = re.compile(r"(?<=[,;])\s+|\s+(?:and|but|so|toh|par|kuki|kyunki|"
                       r"because|aur|lekin|phir|jabki)\s+", re.I)
MAX_WORDS = 20
TARGET_WORDS = 13


def _break_long(sent):
    """Cut a long run on line into pieces you could actually say in one breath."""
    if len(sent.split()) <= MAX_WORDS:
        return [sent]
    pieces, cur = [], []
    for part in SPLIT_PAT.split(sent):
        if not part or not part.strip():
            continue
        words = part.strip().split()
        if len(cur) + len(words) > MAX_WORDS and cur:
            pieces.append(" ".join(cur))
            cur = []
        cur += words
        if len(cur) >= TARGET_WORDS:
            pieces.append(" ".join(cur))
            cur = []
    if cur:
        pieces.append(" ".join(cur))

    out = []
    for p in pieces:                      # still too long? cut it hard
        w = p.split()
        if len(w) <= MAX_WORDS:
            out.append(p)
        else:
            for i in range(0, len(w), TARGET_WORDS):
                out.append(" ".join(w[i:i + TARGET_WORDS]))
    return [o for o in out if len(o.split()) >= 3]


def read_lines(path):
    """
    Pull the spoken words out of a script file.
    Headings, notes and 'Language: HINGLISH' style metadata are thrown away,
    because they are not said out loud and do not need a picture.
    """
    with open(path, encoding="utf-8", errors="replace") as f:
        raw = f.read()
    raw = re.sub(r"```.*?```", " ", raw, flags=re.S)
    raw = re.sub(r"^\s*\|.*\|\s*$", "", raw, flags=re.M)      # md tables
    raw = re.sub(r"<[^>]+>", " ", raw)

    lines = []
    for block in raw.splitlines():
        block = block.strip()
        if not block or block.startswith(("#", ">", "---", "===", "***")):
            continue                                            # heading or rule
        block = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", block)   # list marker
        block = re.sub(r"[*_`\[\]()]", " ", block)
        block = re.sub(r"\s+", " ", block).strip()
        if len(block) < 12 or META_PAT.match(block):
            continue
        if block.count(":") and len(block.split(":")[0].split()) <= 3 \
                and len(block) < 60:
            continue                                            # "Key: value"
        for sent in re.split(r"(?<=[.?!\u0964])\s+", block):
            sent = sent.strip(" .")
            if len(sent.split()) < 3 or META_PAT.match(sent):
                continue
            if re.match(r"^\d{1,2}\s+\w+\s+\d{4}$", sent):
                continue                                    # a bare date line
            lines.extend(_break_long(sent))
    return lines


# ------------------------------------------------------------- term picking

def _worth_searching(term, proper):
    """True only if an English image search would actually find this."""
    if term in proper:
        return True
    if any(ch.isdigit() for ch in term):
        return True
    words = term.split()
    return all(w in VISUAL or w in EXTRA_OK for w in words)


def terms_heuristic(line, want=2):
    found, seen, proper = [], set(), set()

    def add(t, score):
        t = re.sub(r"\s+", " ", t).strip(" .,!?-").lower()
        parts = t.split()
        while parts and parts[0] in STOP:
            parts.pop(0)
        while parts and parts[-1] in STOP:
            parts.pop()
        t = " ".join(parts)
        if len(t) < 3 or t in seen or t in STOP:
            return
        seen.add(t)
        found.append((score, t))

    for mo in MODEL_PAT.finditer(line):
        m = mo.group(0)
        # "MacBook Air 1.6 lakh" must not become "Air 1"
        tail = line[mo.end():mo.end() + 2]
        if tail[:1] == "." and tail[1:2].isdigit():
            continue
        before = line[:mo.start()].rstrip().split()
        if before:
            prev = before[-1].strip(".,!?")
            if prev[:1].isupper() and prev.lower() not in STOP and len(prev) > 1:
                continue          # it is the tail of a longer name, skip it
        proper.add(m.lower().strip())
        add(m, 100)
    words = line.split()
    for m in PROPER_PAT.findall(line):
        if words and m.split()[0] == words[0] and len(m.split()) == 1:
            continue                      # just the first word of the sentence
        proper.add(m.lower().strip())
        add(m, 80)
    low = re.sub(r"[^a-z0-9 ]", " ", line.lower())
    toks = [w for w in low.split() if w not in STOP and len(w) > 2]
    for i, w in enumerate(toks):
        if w in VISUAL:
            if i and toks[i - 1] in (VISUAL | EXTRA_OK):
                add(f"{toks[i-1]} {w}", 65)
            add(w, 60)
        elif w in EXTRA_OK:
            add(w, 40)

    found.sort(key=lambda x: -x[0])
    keep = [t for _, t in found if _worth_searching(t, proper)]
    return keep[:want]


def terms_with_ollama(lines, want=2):
    models = ollama_models()
    if not models:
        return None
    numbered = "\n".join(f"{i+1}. {ln}" for i, ln in enumerate(lines))
    prompt = (
        "You choose what to SHOW on screen in a short video.\n"
        "For each numbered line below, give one or two short ENGLISH image search "
        "terms for a photo that shows what the line is about.\n"
        "Prefer real physical things: products, machines, places, famous people, "
        "animals, space objects. Never abstract words like 'success' or 'price'.\n"
        "If a line has nothing to show, write: skip\n"
        "Answer ONLY with lines in this exact shape:\n"
        "1 | rtx 3060 graphics card\n"
        "2 | skip\n\n" + numbered)
    raw = ollama_ask(prompt, timeout=240)
    if not raw:
        return None
    out = {}
    for m in re.finditer(r"^\s*(\d+)\s*\|\s*(.+)$", raw, re.M):
        idx = int(m.group(1)) - 1
        val = m.group(2).strip().lower()
        if val in ("skip", "none", "-") or not (0 <= idx < len(lines)):
            continue
        parts = [p.strip() for p in re.split(r"[,;/]| and ", val) if len(p.strip()) > 2]
        if parts:
            out[idx] = parts[:want]
    return out or None


# ------------------------------------------------------------- the sources

def src_wikimedia(term, limit):
    url = ("https://commons.wikimedia.org/w/api.php?action=query&format=json"
           "&generator=search&gsrsearch=" +
           urllib.parse.quote(f"filetype:bitmap {term}") +
           f"&gsrlimit={limit}&gsrnamespace=6"
           "&prop=imageinfo&iiprop=url|size|extmetadata&iiurlwidth=1600")
    out = []
    try:
        pages = fetch_json(url, TIMEOUT).get("query", {}).get("pages", {})
    except Exception:
        return out
    for p in pages.values():
        ii = (p.get("imageinfo") or [{}])[0]
        if not ii.get("url") or int(ii.get("width") or 0) < MIN_WIDTH:
            continue
        ex = ii.get("extmetadata", {})
        out.append({
            "url": ii.get("thumburl") or ii["url"],
            "full": ii["url"],
            "title": re.sub(r"^File:|\.\w+$", "", p.get("title", "")),
            "author": re.sub(r"<[^>]+>", "", ex.get("Artist", {}).get("value", "")
                             or "unknown")[:70],
            "license": ex.get("LicenseShortName", {}).get("value", "see page"),
            "page": ii.get("descriptionurl", ii["url"]),
            "source": "wikimedia",
            "w": ii.get("width"), "h": ii.get("height"),
        })
    return out


def src_openverse(term, limit):
    url = ("https://api.openverse.org/v1/images/?q=" + urllib.parse.quote(term) +
           f"&page_size={limit}")
    out = []
    try:
        res = fetch_json(url, TIMEOUT).get("results", [])
    except Exception:
        return out
    for r in res:
        u = r.get("url")
        if not u:
            continue
        if r.get("width") and int(r["width"]) < MIN_WIDTH:
            continue
        out.append({
            "url": u, "full": u,
            "title": (r.get("title") or term)[:70],
            "author": (r.get("creator") or "unknown")[:70],
            "license": f"{r.get('license', '?')} {r.get('license_version', '')}".strip(),
            "page": r.get("foreign_landing_url") or u,
            "source": f"openverse/{r.get('provider', '?')}",
            "w": r.get("width"), "h": r.get("height"),
        })
    return out


def src_nasa(term, limit):
    url = ("https://images-api.nasa.gov/search?media_type=image&q=" +
           urllib.parse.quote(term))
    out = []
    try:
        items = fetch_json(url, TIMEOUT)["collection"]["items"][:limit]
    except Exception:
        return out
    for it in items:
        try:
            d = it["data"][0]
            links = it.get("links") or []
            href = next((l["href"] for l in links if l.get("render") == "image"), None)
            if not href:
                continue
            out.append({
                "url": href, "full": href,
                "title": d.get("title", term)[:70],
                "author": d.get("center", "NASA"),
                "license": "Public domain (NASA)",
                "page": d.get("nasa_id", href),
                "source": "nasa", "w": None, "h": None,
            })
        except (KeyError, IndexError):
            continue
    return out


SOURCES = [("wikimedia", src_wikimedia), ("openverse", src_openverse),
           ("nasa", src_nasa)]
SPACEY = re.compile(r"\b(planet|star|galaxy|nebula|moon|mars|jupiter|saturn|space|"
                    r"rocket|satellite|telescope|nasa|asteroid|comet|orbit|astronaut|"
                    r"spacecraft|rover|solar|cosmic|universe)\b", re.I)


def search(term, per_term):
    """Ask the free libraries, best source first for this kind of word."""
    order = list(SOURCES)
    if SPACEY.search(term):
        order.sort(key=lambda s: s[0] != "nasa")
    results, seen = [], set()
    for _, fn in order:
        for r in fn(term, per_term + 3):
            key = r["url"].split("?")[0]
            if key in seen:
                continue
            seen.add(key)
            results.append(r)
        if len(results) >= per_term:
            break
    return results[:per_term]


# ------------------------------------------------------------- downloading

def download(rec, path):
    try:
        data = fetch(rec["url"], TIMEOUT)
    except Exception:
        return False
    if len(data) < 9000:
        return False
    head = data[:12]
    if head[:3] == b"\xff\xd8\xff":
        ext = ".jpg"
    elif head[:8] == b"\x89PNG\r\n\x1a\n":
        ext = ".png"
    elif head[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext = ".webp"
    elif head[:6] in (b"GIF87a", b"GIF89a"):
        ext = ".gif"
    else:
        return False
    final = path + ext
    try:
        with open(final, "wb") as f:
            f.write(data)
    except OSError:
        return False
    rec["file"] = os.path.basename(final)
    rec["path"] = final
    return True


def make_cutouts(folder, files):
    try:
        from rembg import remove, new_session
    except ImportError:
        warn("--cutout needs rembg.  Fix it with:  pip install rembg onnxruntime")
        return 0
    from PIL import Image
    from _common import onnx_providers
    out_dir = os.path.join(folder, "cutouts")
    os.makedirs(out_dir, exist_ok=True)
    try:
        sess = new_session("u2net", providers=onnx_providers())
    except Exception:
        sess = None
    n = 0
    for p in files:
        try:
            img = Image.open(p).convert("RGBA")
            res = remove(img, session=sess) if sess else remove(img)
            dst = os.path.join(out_dir,
                               os.path.splitext(os.path.basename(p))[0] + "_cut.png")
            res.save(dst)
            n += 1
        except Exception:
            continue
    return n


# ------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Find the pictures for a script.")
    ap.add_argument("script", nargs="?", help="script.md or script.txt")
    ap.add_argument("--terms", help="search these instead, comma separated")
    ap.add_argument("--out", default=None, help="where to put the folder")
    ap.add_argument("--per-line", type=int, default=2, help="search words per line")
    ap.add_argument("--per-term", type=int, default=3,
                    help="how many pictures to KEEP per word")
    ap.add_argument("--bulk", type=int, default=8,
                    help="how many to download per word before picking the best")
    ap.add_argument("--render", action="store_true",
                    help="prefer clean product render style images")
    ap.add_argument("--keep-all", action="store_true",
                    help="do not move the lower scoring ones out of the way")
    ap.add_argument("--cutout", action="store_true",
                    help="also save see through PNGs with the background removed")
    ap.add_argument("--no-ollama", action="store_true")
    a = ap.parse_args()

    if not a.script and not a.terms:
        die("Give me a script file, or --terms \"thing one, thing two\"")

    # ---- work out the lines and the folder
    if a.terms:
        lines = [t.strip() for t in a.terms.split(",") if t.strip()]
        per_line_terms = {i: [t] for i, t in enumerate(lines)}
        folder = a.out or os.path.join(os.getcwd(), "reelkit_images")
        title = "search terms"
    else:
        if not os.path.isfile(a.script):
            die(f"No such file:\n  {a.script}")
        lines = read_lines(a.script)
        if not lines:
            die("I could not find any sentences in that file.")
        stem = os.path.splitext(os.path.abspath(a.script))[0]
        folder = a.out or (stem + "_images")
        title = os.path.basename(a.script)
        per_line_terms = None

    os.makedirs(folder, exist_ok=True)
    banner(f"Finding pictures for: {title}")
    say(f"  {len(lines)} line(s)   ->   {folder}")

    # ---- choose the search words
    if per_line_terms is None:
        per_line_terms = None
        if not a.no_ollama and ollama_models():
            step("asking your local model to choose the search words")
            per_line_terms = terms_with_ollama(lines, a.per_line)
            if per_line_terms:
                ok(f"the local model picked words for {len(per_line_terms)} lines")
            else:
                warn("the local model did not answer, using the built in method")
        if per_line_terms is None:
            step("choosing search words")
            per_line_terms = {i: terms_heuristic(ln, a.per_line)
                              for i, ln in enumerate(lines)}

    # ---- what is this script about, so weak terms can be made specific
    every_term = [t for v in per_line_terms.values() for t in v]
    domain = detect_domain(every_term)
    if domain:
        step(f"this script is about: {domain}")

    # ---- rough timing, so you know when each picture is needed
    at, running = {}, 0
    for i, ln in enumerate(lines):
        at[i] = running / WORDS_PER_SEC
        running += len(ln.split())

    # ---- download in bulk, then keep only the best looking ones
    index, credits, got_files = [], [], []
    cache = {}
    downloaded = kept = dropped = 0
    others_dir = os.path.join(folder, "_others")

    for i, ln in enumerate(lines):
        words = per_line_terms.get(i) or []
        if not words:
            index.append((i, at[i], ln, []))
            say(f"{C_DIM}    line {i+1:>2}  {human_time(at[i])}  "
                f"nothing worth showing, shoot this one yourself{C_END}")
            continue

        cands = []
        for term in words:
            query = contextualise(term, domain)
            if query in cache:
                hits = cache[query]
            else:
                hits = search(query, max(a.bulk, a.per_term))
                cache[query] = hits
            for n, rec in enumerate(hits):
                base = os.path.join(folder,
                                    f"L{i+1:02d}_{safe_name(term, 28)}_"
                                    f"{rec['source'].split('/')[0]}{n+1}")
                if any(os.path.exists(base + e)
                       for e in (".jpg", ".png", ".webp", ".gif")):
                    continue
                r2 = dict(rec)
                if download(r2, base):
                    cands.append(r2)
                    downloaded += 1

        ranked = rank_images([c["path"] for c in cands], prefer_render=a.render)
        by_path = {c["path"]: c for c in cands}
        picked, rejects = [], []
        for pth, qinfo in ranked:
            rec = by_path.get(pth)
            if rec is None:
                continue
            rec["q"] = qinfo
            (picked if len(picked) < a.per_term else rejects).append(rec)
        # anything the scorer could not read at all is a reject
        rejects += [c for c in cands if "q" not in c]

        if not a.keep_all and rejects:
            os.makedirs(others_dir, exist_ok=True)
            for rec in rejects:
                try:
                    dst = os.path.join(others_dir, os.path.basename(rec["path"]))
                    os.replace(rec["path"], dst)
                    rec["path"] = dst
                    dropped += 1
                except OSError:
                    pass

        kept += len(picked)
        got_files += [r["path"] for r in picked]
        credits += picked + rejects
        best = f" best {picked[0]['q']['score']:.0f}/100" if picked else ""
        say(f"{C_DIM}    line {i+1:>2}  {human_time(at[i])}  "
            f"[{', '.join(words)}]  {len(cands)} found, kept {len(picked)}"
            f"{best}{C_END}")
        index.append((i, at[i], ln, picked))

    total = downloaded
    if total == 0:
        die("Found nothing. Check your internet, or try --terms with simpler words.")
    ok(f"downloaded {downloaded}, kept the best {kept}"
       + (f", moved {dropped} into _others/" if dropped else ""))

    # ---- cutouts
    cut_n = 0
    if a.cutout:
        step("removing backgrounds (first run downloads a model, about 180 MB)")
        cut_n = make_cutouts(folder, got_files)
        if cut_n:
            ok(f"made {cut_n} see through PNGs in {os.path.basename(folder)}/cutouts")

    # ---- the two notes files
    with open(os.path.join(folder, "INDEX.md"), "w", encoding="utf-8") as f:
        f.write(f"# Pictures for {title}\n\n")
        f.write("Times are a rough guess from the word count, "
                f"at {WORDS_PER_SEC} words a second.\n\n")
        for i, t, ln, picked in index:
            f.write(f"### {human_time(t)}  line {i+1}\n")
            f.write(f"> {ln}\n\n")
            if picked:
                for r in picked:
                    q = r.get("q") or {}
                    tag = "  RENDER LOOK" if q.get("render_look") else ""
                    f.write(f"- `{r['file']}`  {q.get('score', '?')}/100  "
                            f"{q.get('w', '?')}x{q.get('h', '?')}  "
                            f"({r['source']}){tag}\n")
            else:
                f.write("- nothing found, shoot this one yourself\n")
            f.write("\n")

    with open(os.path.join(folder, "CREDITS.md"), "w", encoding="utf-8") as f:
        f.write(f"# Credits and licences\n\n")
        f.write("Everything here is free to use. Keep this file. "
                "Some licences need the author named if you reuse the image "
                "outside a video.\n\n")
        f.write("| file | title | author | licence | source |\n")
        f.write("|---|---|---|---|---|\n")
        for r in credits:
            f.write(f"| `{r['file']}` | {r['title']} | {r['author']} | "
                    f"{r['license']} | {r['page']} |\n")

    # ---- say plainly what just happened
    lines_with = sum(1 for _, _, _, pk in index if pk)
    say("")
    banner("What I did")
    say(f"  read            {len(lines)} lines out of {title}")
    say(f"  searched        {len(cache)} terms on Wikimedia, Openverse and NASA")
    say(f"  downloaded      {downloaded} images")
    say(f"  scored them     on sharpness, size, contrast, colour and clean edges")
    say(f"  kept            {kept} best images"
        + (f", moved {dropped} weaker ones into _others/" if dropped else ""))
    if cut_n:
        say(f"  cut out         {cut_n} see through PNGs in cutouts/")
    say(f"  covered         {lines_with} of {len(lines)} lines "
        f"({len(lines) - lines_with} need something you shoot yourself)")
    say(f"  wrote           INDEX.md and CREDITS.md")
    say("")
    say(f"  Folder:  {folder}")
    say(f"{C_DIM}  INDEX.md   which picture goes with which line, and its score")
    say(f"  CREDITS.md the licence and link for every file, keep this{C_END}")
    say("")


if __name__ == "__main__":
    main()
