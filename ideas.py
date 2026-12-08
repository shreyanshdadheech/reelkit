#!/usr/bin/env python3
"""
ideas.py  -  read the whole tech, business and science press every morning and
             hand you the few stories that could actually become a reel.

    python3 ideas.py
    python3 ideas.py --count 25 --days 5
    python3 ideas.py --show-all        include the ones it scored low

Free. No key, no account, no Google, no Claude. It reads public RSS feeds.

It scores every headline against what ACTUALLY worked on your account:
  a real physical object you can put on screen   (quantum fridge 2.9m, planet 1.1m)
  a name everyone already knows                  (NASA, Apple, Tesla, China)
  a number, money, a record, a first
and marks DOWN the things that die in a week: funding rounds, appointments,
quarterly results, lawsuits, share prices.

Headlines you have already been shown are remembered, so tomorrow is new.
Writes  ideas/YYYY-MM-DD.md  next to this script, in English.
"""

import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import (C_DIM, C_END, UA, banner, ok, ollama_ask, ollama_models,
                     say, step, warn)

HERE = os.path.dirname(os.path.abspath(__file__))
IDEAS_DIR = os.path.join(HERE, "ideas")
SEEN_FILE = os.path.join(IDEAS_DIR, ".seen.json")

FEEDS = [
    # ---- MAIN ACCOUNT lane: tech, gadgets, systems, money. Hinglish ----
    ("Hacker News", "https://hnrss.org/frontpage?points=150", "main"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index", "main"),
    ("The Verge", "https://www.theverge.com/rss/index.xml", "main"),
    ("Tom's Hardware", "https://www.tomshardware.com/feeds/all", "main"),
    ("The Register", "https://www.theregister.com/headlines.atom", "main"),
    ("MIT Tech Review", "https://www.technologyreview.com/feed/", "main"),
    ("IEEE Spectrum", "https://spectrum.ieee.org/feeds/feed.rss", "main"),
    ("TechCrunch", "https://techcrunch.com/feed/", "main"),
    ("ET Tech", "https://economictimes.indiatimes.com/tech/rssfeeds/13357270.cms",
     "main"),
    ("VentureBeat", "https://feeds.feedburner.com/venturebeat/SZYF", "main"),

    # ---- DECODES lane: code, AI tooling, MCP, security, SaaS. English ----
    ("Simon Willison", "https://simonwillison.net/atom/everything/", "decodes"),
    ("GitHub Blog", "https://github.blog/feed/", "decodes"),
    ("HN newest", "https://hnrss.org/newest?points=100", "decodes"),
    ("The Hacker News", "https://thehackernews.com/feeds/posts/default", "decodes"),
    ("BleepingComputer", "https://www.bleepingcomputer.com/feed/", "decodes"),
    ("Krebs on Security", "https://krebsonsecurity.com/feed/", "decodes"),
    ("Register Security", "https://www.theregister.com/security/headlines.atom",
     "decodes"),
    ("TechCrunch Startups", "https://techcrunch.com/category/startups/feed/",
     "decodes"),
    ("Y Combinator", "https://www.ycombinator.com/blog/rss", "decodes"),

    # ---- OBJECT lane: space and physics. This is what made 5.7M, but it
    #      builds the topic and not you. OFF by default. Use --lane object.
    ("Quanta Magazine", "https://api.quantamagazine.org/feed/", "object"),
    ("NASA", "https://www.nasa.gov/feed/", "object"),
    ("Phys.org", "https://phys.org/rss-feed/", "object"),
    ("ScienceDaily", "https://www.sciencedaily.com/rss/top/science.xml", "object"),
    ("New Scientist", "https://www.newscientist.com/feed/home/", "object"),
]

# Lanes shown when you do not pass --lane. The object lane is deliberately
# left out: it gets views but it builds the topic's brand, not yours.
DEFAULT_LANES = ("main", "decodes")

OBJECT = set("""
computer chip processor gpu cpu ram memory wafer silicon transistor semiconductor
robot drone satellite rocket telescope microscope reactor engine turbine battery
laser magnet antenna radar supercomputer datacenter datacentre server
quantum refrigerator cryostat accelerator collider spacecraft rover lander probe
planet star galaxy nebula moon asteroid comet blackhole supernova exoplanet
brain neuron dna cell virus protein crystal atom molecule material metal alloy
car engine aircraft jet submarine bridge tunnel factory mine machine prototype
glass diamond gold lithium cobalt uranium hydrogen fusion solar nuclear
""".split())

BIG_NAME = set("""
nasa spacex tesla apple google microsoft amazon meta openai anthropic nvidia
intel amd samsung tsmc isro china india japan russia europe america us uk
elon musk jeff bezos sam altman bill gates mark zuckerberg
iphone android chatgpt claude gemini windows youtube instagram whatsapp
mit stanford harvard oxford cambridge cern
""".split())

HOT = re.compile(r"\b(first|world'?s|never|secret|hidden|why|how|finally|"
                 r"breakthrough|record|largest|smallest|fastest|cheapest|"
                 r"oldest|discovered|found|built|banned|quit|shut)\b", re.I)
MONEY = re.compile(r"(\$|₹|€|£)\s?[\d,.]+|\b\d+\s?(billion|million|trillion|"
                   r"crore|lakh)\b", re.I)
NUMBER = re.compile(r"\b\d[\d,.]*\b")

DIES_FAST = re.compile(
    r"\b(raises?|funding|series\s+[a-f]|valuation|ipo|acquires?|acquisition|"
    r"appoints?|hires?|steps?\s+down|resigns?|lawsuit|sues?|settle[sd]?|"
    r"quarterly|earnings|revenue\s+up|shares?\s+(rise|fall|jump|drop)|"
    r"stock|layoffs?|partnership|deal\s+with|rebrand|price\s+cut|"
    r"review:|hands.on|deals?:|best\s+\w+\s+deals|coupon|sale)\b", re.I)


# ------------------------------------------------------------------ feeds

def parse_feed(args):
    name, url, lane = args
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
    except Exception:
        return name, lane, []
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return name, lane, []

    out = []
    # RSS 2.0
    for it in root.iter("item"):
        t = it.findtext("title") or ""
        link = it.findtext("link") or ""
        date = (it.findtext("pubDate") or it.findtext("date") or "")
        if t:
            out.append({"title": t.strip(), "url": link.strip(), "date": date,
                        "feed": name, "lane": lane})
    # Atom
    if not out:
        ns = "{http://www.w3.org/2005/Atom}"
        for e in root.iter(f"{ns}entry"):
            t = (e.findtext(f"{ns}title") or "").strip()
            ln = e.find(f"{ns}link")
            link = ln.get("href") if ln is not None else ""
            date = e.findtext(f"{ns}updated") or e.findtext(f"{ns}published") or ""
            if t:
                out.append({"title": t, "url": link or "", "date": date,
                            "feed": name, "lane": lane})
    return name, lane, out


# ------------------------------------------------------------------ scoring

def score(item):
    t = item["title"]
    low = re.sub(r"[^a-z0-9' ]", " ", t.lower())
    words = set(low.split())
    pts, why = 0, []

    objs = words & OBJECT
    if objs:
        pts += 30
        why.append(f"a real object you can show ({', '.join(sorted(objs)[:2])})")

    names = words & BIG_NAME
    if names:
        pts += 20
        why.append(f"a name everyone knows ({', '.join(sorted(names)[:2])})")

    if MONEY.search(t):
        pts += 18
        why.append("has money in it")
    elif NUMBER.search(t):
        pts += 8
        why.append("has a number in it")

    if HOT.search(t):
        pts += 16
        why.append("a first, a record or a secret")

    if item["lane"] == "science":
        pts += 10
        why.append("the lane your 5.7m reel came from")

    if DIES_FAST.search(t):
        pts -= 34
        why.append("NEWS, dies in a week")

    n = len(t.split())
    if n < 5 or n > 18:
        pts -= 5

    return max(0, pts), why


def make_hook(title, use_local):
    """Turn a headline into a hook that asks a question, your golden rule."""
    if use_local:
        txt = ollama_ask(
            "Turn this headline into a 10 word hook for a short video.\n"
            "It MUST be a QUESTION the viewer cannot answer, about a real thing.\n"
            "No hashtags, no quotes, no explanation. Just the one line.\n\n"
            f"Headline: {title}", timeout=60)
        if txt:
            line = txt.strip().splitlines()[0].strip().strip('"')
            if 10 < len(line) < 120:
                return line if line.endswith("?") else line + "?"
    core = re.sub(r"^(the|a|an)\s+", "", title.strip(), flags=re.I)
    core = core.rstrip(".")
    return f"{core}, but do you know how?"


# ------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser(description="Find today's reel ideas, free.")
    ap.add_argument("--lane", default=None,
                    choices=["main", "decodes", "object", "all"],
                    help="main = tech money gadgets (Hinglish), "
                         "decodes = code AI security SaaS (English), "
                         "object = space and physics, all = everything. "
                         "Default is main plus decodes.")
    ap.add_argument("--count", type=int, default=15)
    ap.add_argument("--days", type=int, default=4, help="how far back to look")
    ap.add_argument("--min-score", type=int, default=35)
    ap.add_argument("--show-all", action="store_true")
    ap.add_argument("--no-ollama", action="store_true")
    ap.add_argument("--fresh", action="store_true",
                    help="forget what you have already been shown")
    a = ap.parse_args()

    os.makedirs(IDEAS_DIR, exist_ok=True)
    seen = set()
    if not a.fresh and os.path.isfile(SEEN_FILE):
        try:
            with open(SEEN_FILE) as f:
                seen = set(json.load(f))
        except Exception:
            seen = set()

    banner(f"Reel ideas for {dt.date.today():%d %b %Y}")
    if a.lane == "all":
        feeds = list(FEEDS)
    elif a.lane:
        feeds = [f for f in FEEDS if f[2] == a.lane]
    else:
        feeds = [f for f in FEEDS if f[2] in DEFAULT_LANES]

    lane_label = a.lane or " + ".join(DEFAULT_LANES)
    step(f"reading {len(feeds)} feeds   [lane: {lane_label}]")

    items, dead = [], []
    with ThreadPoolExecutor(max_workers=9) as ex:
        for name, lane, got in ex.map(parse_feed, feeds):
            if got:
                items += got
            else:
                dead.append(name)
    if dead:
        warn(f"{len(dead)} feed(s) did not answer: {', '.join(dead[:5])}")
    if not items:
        say("\n  No feeds answered at all. Check your internet.\n")
        sys.exit(1)
    ok(f"read {len(items)} headlines from {len(feeds) - len(dead)} feeds")

    use_local = (not a.no_ollama) and bool(ollama_models())
    if use_local:
        step("your local model is running, it will write the hooks")

    ranked, fresh_keys = [], []
    for it in items:
        key = re.sub(r"\W+", "", it["title"].lower())[:90]
        if key in seen:
            continue
        pts, why = score(it)
        it["score"], it["why"], it["key"] = pts, why, key
        ranked.append(it)
    ranked.sort(key=lambda x: -x["score"])

    pool = ranked if a.show_all else [r for r in ranked if r["score"] >= a.min_score]

    # five headlines about the same telescope is one idea, not five
    keep, taken = [], []
    for r in pool:
        sig = {w for w in re.sub(r"[^a-z0-9 ]", " ", r["title"].lower()).split()
               if len(w) > 3 and w not in ("that", "with", "from", "this", "have",
                                           "will", "your", "about", "into")}
        if sig and any(len(sig & old) / max(1, min(len(sig), len(old))) > 0.55
                       for old in taken):
            continue
        taken.append(sig)
        keep.append(r)
        if len(keep) >= a.count:
            break
    if not keep:
        say("\n  Nothing scored high enough today. Try --min-score 20 "
            "or --show-all.\n")
        sys.exit(0)

    step(f"writing hooks for the top {len(keep)}")
    for r in keep:
        r["hook"] = make_hook(r["title"], use_local)
        fresh_keys.append(r["key"])

    path = os.path.join(IDEAS_DIR, f"{dt.date.today():%Y-%m-%d}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# Reel ideas, {dt.date.today():%d %B %Y}\n\n")
        f.write(f"From {len(items)} headlines across {len(feeds)} free feeds. "
                "Scored on what actually worked on your account: a real object "
                "on screen, a name everyone knows, a number, a first.\n\n")
        f.write("Remember the golden rule. The hook asks a question and the "
                "payoff answers THAT question.\n\n---\n\n")
        for n, r in enumerate(keep, 1):
            f.write(f"## {n}. {r['title']}\n\n")
            f.write(f"- **Hook:** {r['hook']}\n")
            f.write(f"- **Score:** {r['score']}  ({'; '.join(r['why']) or 'no strong signal'})\n")
            f.write(f"- **Lane:** {r['lane']}  |  **Source:** {r['feed']}\n")
            if r["url"]:
                f.write(f"- **Read it:** {r['url']}\n")
            f.write(f"- **Make it:** "
                    + ("faceless, one object on screen, your 5.7m format"
                       if r["lane"] == "science" or (set(re.sub(r"[^a-z ]", " ", r['title'].lower()).split()) & OBJECT)
                       else "face to camera, hand them one thing they can use")
                    + "\n\n")
        f.write("---\n\n*Check every number on the primary source before you "
                "shoot. One invented number costs you the audience.*\n")

    try:
        with open(SEEN_FILE, "w") as f:
            json.dump(sorted(seen | set(fresh_keys))[-4000:], f)
    except OSError:
        pass

    say("")
    for n, r in enumerate(keep[:10], 1):
        say(f"  {r['score']:>3}  {r['title'][:68]}")
        say(f"{C_DIM}       {r['hook'][:70]}{C_END}")

    say("")
    banner("What I did")
    say(f"  read        {len(items)} headlines from {len(feeds) - len(dead)} free feeds")
    say(f"  skipped     {len(items) - len(ranked)} you have already been shown")
    say(f"  scored      every one on object, name, number, first, and news decay")
    say(f"  kept        {len(keep)} worth making")
    say(f"  wrote       hooks "
        + ("with your local model" if use_local else "from a template "
           "(run 'ollama serve' for better ones)"))
    say(f"\n  {path}\n")


if __name__ == "__main__":
    main()
