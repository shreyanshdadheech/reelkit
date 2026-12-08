"""
Devanagari to Roman Hinglish, offline, no model, no internet.

Whisper writes Hindi in Devanagari. Most people write Hinglish in English letters.
This turns one into the other the casual way people actually type on WhatsApp,
not the academic way with dots under the letters.

    from _translit import to_roman
    to_roman("मैं सीधा F tier में डालता हूँ")  ->  "main seedha F tier mein daalta hoon"

Run it on its own to see it work:   python3 _translit.py
"""

import re

VIRAMA = "्"        # halant, kills the built in 'a'
ANUSVARA = "ं"      # bindu
CHANDRABINDU = "ँ"
VISARGA = "ः"
NUKTA = "़"

CONS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "ळ": "l",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
    # precomposed nukta letters. People type बड़ा as "bada", so ड़ is d.
    "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "d",
    "ढ़": "dh", "फ़": "f", "य़": "y",
}

# the same letters when the nukta arrives as its own character
NUKTA_COMBO = {"क": "q", "ख": "kh", "ग": "gh", "ज": "z",
               "ड": "d", "ढ": "dh", "फ": "f"}

VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
    "ऑ": "o", "ऍ": "e", "ॲ": "a",
}

MATRA = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u",
    "ू": "oo", "ृ": "ri", "े": "e", "ै": "ai",
    "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e",
}

DIGITS = {"०": "0", "१": "1", "२": "2", "३": "3", "४": "4",
          "५": "5", "६": "6", "७": "7", "८": "8", "९": "9"}

# At the end of a word, casual Hinglish shortens the long vowels.
FINAL_SHORT = {"aa": "a", "ee": "i", "oo": "u"}

# Words that come out wrong letter by letter, plus English words Whisper
# wrote in Devanagari because they were spoken in a Hindi sentence.
COMMON = {
    # grammar
    "है": "hai", "हैं": "hain", "हूँ": "hoon", "हूं": "hoon", "हो": "ho",
    "था": "tha", "थी": "thi", "थे": "the", "हुआ": "hua", "हुई": "hui",
    "मैं": "main", "मुझे": "mujhe", "मेरा": "mera", "मेरी": "meri",
    "मेरे": "mere", "हम": "hum", "हमें": "humein", "हमारा": "hamara",
    "हमारी": "hamari", "हमारे": "hamare", "तुम": "tum", "तुम्हें": "tumhe",
    "तुम्हारा": "tumhara", "आप": "aap", "आपको": "aapko", "आपका": "aapka",
    "वो": "wo", "ये": "ye", "यह": "yeh", "वह": "woh", "उसको": "usko",
    "इसको": "isko", "क्या": "kya", "क्यों": "kyun", "कैसे": "kaise",
    "कहाँ": "kahan", "कौन": "kaun", "नहीं": "nahi", "और": "aur",
    "लेकिन": "lekin", "अगर": "agar", "तो": "to", "फिर": "phir",
    "अभी": "abhi", "सब": "sab", "को": "ko", "का": "ka", "की": "ki",
    "के": "ke", "में": "mein", "से": "se", "पे": "pe", "भी": "bhi",
    "ही": "hi", "जो": "jo", "कि": "ki", "एक": "ek", "बहुत": "bahut",
    "थोड़ा": "thoda", "ज्यादा": "zyada", "कुछ": "kuch", "चाहिए": "chahiye",
    "लिए": "liye", "वाला": "wala", "वाली": "wali", "वाले": "wale",
    "सकता": "sakta", "सकते": "sakte", "सकती": "sakti", "भाई": "bhai",
    "पहला": "pehla", "पहले": "pehle", "सीधा": "seedha", "सिद्धा": "seedha",
    "बिकोज": "because", "रुपये": "rupaye", "रुपए": "rupaye",
    "लाख": "lakh", "करोड़": "crore", "हज़ार": "hazaar", "हजार": "hazaar",
    # English words Whisper spells in Devanagari
    "विंडोज": "Windows", "लैपटॉप": "laptop", "लैप्टॉप": "laptop",
    "कंप्यूटर": "computer", "प्राइस": "price", "प्राइज": "price",
    "एक्साइटेड": "excited", "वीडियो": "video", "फोन": "phone",
    "इंटरनेट": "internet", "गेमिंग": "gaming", "ग्राफिक": "graphic",
    "ग्राफिक्स": "graphics", "मैकबुक": "MacBook", "टियर": "tier",
    "टीर": "tier", "रैम": "RAM", "रैंकिंग": "ranking", "बजट": "budget",
    "मॉडल": "model", "चैनल": "channel", "कमेंट": "comment",
    "शेयर": "share", "फॉलो": "follow", "बिल्ड": "build",
}

_DEV = re.compile(r"[ऀ-ॿ]")
_STRIP = "।॥,.?!\"'()[]:;“”‘’"


def _units(word):
    """Break a Devanagari word into syllable units."""
    units = []
    i, n = 0, len(word)
    while i < n:
        ch = word[i]
        nxt = word[i + 1] if i + 1 < n else ""

        cons = None
        if ch in CONS:
            cons = CONS[ch]
            step = 1
            if nxt == NUKTA and ch in NUKTA_COMBO:
                cons = NUKTA_COMBO[ch]
                step = 2
        if cons is not None:
            after = word[i + step] if i + step < n else ""
            if after in MATRA:
                units.append({"c": cons, "v": MATRA[after], "inh": False, "post": ""})
                i += step + 1
            elif after == VIRAMA:
                units.append({"c": cons, "v": None, "inh": False, "post": ""})
                i += step + 1
            else:
                units.append({"c": cons, "v": "a", "inh": True, "post": ""})
                i += step
            continue

        if ch in VOWELS:
            units.append({"c": "", "v": VOWELS[ch], "inh": False, "post": ""})
            i += 1
        elif ch in (ANUSVARA, CHANDRABINDU):
            if units:
                units[-1]["post"] += "n"
            else:
                units.append({"c": "n", "v": None, "inh": False, "post": ""})
            i += 1
        elif ch == VISARGA:
            if units:
                units[-1]["post"] += "h"
            i += 1
        elif ch in (NUKTA,):
            i += 1
        elif ch in MATRA:
            if units:
                units[-1]["v"] = MATRA[ch]
                units[-1]["inh"] = False
            i += 1
        elif ch in DIGITS:
            units.append({"c": DIGITS[ch], "v": None, "inh": False, "post": ""})
            i += 1
        elif ch in ("।", "॥"):
            units.append({"c": ".", "v": None, "inh": False, "post": ""})
            i += 1
        elif ch == "ऽ":
            i += 1
        else:
            units.append({"c": ch, "v": None, "inh": False, "post": ""})
            i += 1
    return units


def _word_to_roman(word):
    u = _units(word)
    if not u:
        return ""

    # Schwa deletion, the thing that makes it read like Hinglish and not Sanskrit.
    # 1. the built in 'a' at the end of a word disappears: daalataa -> daaltaa
    if len(u) > 1 and u[-1]["inh"] and u[-1]["c"] and not u[-1]["post"]:
        u[-1]["v"] = None
    # 2. a built in 'a' between two sounded syllables disappears: sabase -> sabse
    for i in range(1, len(u) - 1):
        if (u[i]["inh"] and u[i]["c"] and not u[i]["post"]
                and u[i - 1]["v"] is not None and u[i + 1]["v"] is not None):
            u[i]["v"] = None

    # 3. a long vowel at the end gets short: daaltaa -> daalta, sastee -> sasti
    last = next((x for x in reversed(u) if x["v"]), None)
    if last is not None and last is u[-1] and last["v"] in FINAL_SHORT:
        last["v"] = FINAL_SHORT[last["v"]]

    s = "".join((x["c"] or "") + (x["v"] or "") + x["post"] for x in u)
    s = re.sub(r"(.)\1{2,}", r"\1\1", s)
    return s


def to_roman(text):
    """Turn any Devanagari in this string into readable Roman Hinglish."""
    if not text or not _DEV.search(text):
        return text

    def fix(token):
        if not _DEV.search(token):
            return token
        lead_n = len(token) - len(token.lstrip(_STRIP))
        trail_n = len(token) - len(token.rstrip(_STRIP))
        lead = token[:lead_n]
        trail = token[len(token) - trail_n:] if trail_n else ""
        core = token[lead_n:len(token) - trail_n] if trail_n else token[lead_n:]
        trail = trail.replace("।", ".").replace("॥", ".")
        if not core:
            return lead + trail
        if core in COMMON:
            return lead + COMMON[core] + trail
        return lead + _word_to_roman(core) + trail

    return " ".join(fix(t) for t in text.split())


if __name__ == "__main__":
    import sys
    tests = [
        "विंडोज लैप्टॉप को मैं सीधा F tier में डालता हूँ",
        "मुझे इसकी प्राइस बिलकुल सही नहीं लगी",
        "ये मेरा पहला PC है और मैं बहुत एक्साइटेड हूँ",
        "RAM अभी सबसे सस्ती है, इससे बड़ा झूठ कुछ हो ही नहीं सकता",
        "क्या तुम्हें पता है कि ये कितना महंगा है?",
        "मैंने अपनी जॉब छोड़ दी है ताकि मैं रोज़ पाँच वीडियो डाल सकूँ।",
    ]
    for t in (sys.argv[1:] or tests):
        print(f"  {t}\n  -> {to_roman(t)}\n")
