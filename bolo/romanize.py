"""Devanagari → the Roman spelling people use in chat (Hinglish).

करना → karna, समझना → samajhna, मुझे → mujhe, चाहिए → chaahiye, हूँ → hoon.
Applies Hindi schwa deletion (the silent inherent "a"), so words don't come
out as "karana". Spellings are then made chat-like by formatter.casual_spelling.
"""
import re

CONS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh",
    "ञ": "n", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d",
    "ध": "dh", "न": "n", "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r",
    "ल": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h", "ळ": "l",
}
NUKTA = {"क": "q", "ख": "kh", "ग": "g", "ज": "z", "ड": "d", "ढ": "dh", "फ": "f"}  # ड़ → d, as in chat (sadak)
MATRA = {"ा": "aa", "ि": "i", "ी": "i", "ु": "u", "ू": "oo", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
         "ृ": "ri", "ॅ": "e", "ॉ": "o"}
VOWEL = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ए": "e", "ऐ": "ai", "ओ": "o",
         "औ": "au", "ऋ": "ri", "ऑ": "o", "ऍ": "e"}
NASAL = {"ं", "ँ"}
HALANT, NUKTA_SIGN, VISARGA = "्", "़", "ः"
DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
PRECOMPOSED = {"क़": "क़", "ख़": "ख़", "ग़": "ग़", "ज़": "ज़", "ड़": "ड़", "ढ़": "ढ़", "फ़": "फ़"}


def _syllables(word):
    """Splits a word into [consonant(s), vowel, nasal] units. vowel None = inherent schwa,
    "" = no vowel (halant)."""
    units, i = [], 0
    while i < len(word):
        ch = word[i]
        if ch in CONS:
            cons = CONS[ch]
            if i + 1 < len(word) and word[i + 1] == NUKTA_SIGN:
                cons = NUKTA.get(ch, cons)
                i += 1
            unit = {"c": cons, "v": None, "n": ""}
            i += 1
            if i < len(word) and word[i] in MATRA:
                unit["v"] = MATRA[word[i]]
                i += 1
            elif i < len(word) and word[i] == HALANT:
                unit["v"] = ""
                i += 1
            units.append(unit)
        elif ch in VOWEL:
            units.append({"c": "", "v": VOWEL[ch], "n": ""})
            i += 1
        elif ch in NASAL or ch == VISARGA:
            if units:
                units[-1]["n"] += "n" if ch in NASAL else "h"
            i += 1
        else:
            units.append({"raw": ch})
            i += 1
    return units


def _word(word):
    units = _syllables(word)
    letters = [u for u in units if "raw" not in u]
    # schwa deletion, right to left: a hidden "a" between a vowel and a consonant+vowel is silent
    for k in range(len(letters) - 1, -1, -1):
        u = letters[k]
        if u["v"] is not None or not u["c"]:
            continue
        if k == len(letters) - 1:
            u["v"] = "" if len(letters) > 1 else "a"  # final schwa is silent (except one-letter words)
            continue
        if k == 0:
            u["v"] = "a"
            continue
        nxt, prv = letters[k + 1], letters[k - 1]
        nxt_has_vowel = nxt["v"] not in ("", None) or (nxt["v"] is None)
        prv_has_vowel = prv["v"] != ""
        u["v"] = "" if (nxt_has_vowel and prv_has_vowel and not u["n"]) else "a"
    out = []
    for u in units:
        if "raw" in u:
            out.append(u["raw"])
        else:
            out.append(u["c"] + (u["v"] or "") + u["n"])
    w = "".join(out)
    w = re.sub(r"ie$", "iye", w)        # चाहिए → chaahiye, लिए → liye
    w = re.sub(r"en$", "ein", w)        # में → mein, करें → karein, हमें → hamein
    w = re.sub(r"(?<=.)aa$", "a", w)     # chat spelling: karna, apna, kya (not karnaa)
    return w


def romanize(text):
    for k, v in PRECOMPOSED.items():
        text = text.replace(k, v)
    text = text.translate(DIGITS).replace("।", ".").replace("॥", ".")
    return re.sub(r"[ऀ-ॿ]+", lambda m: _word(m.group(0)), text)


def has_devanagari(text):
    return bool(re.search(r"[ऀ-ॿ]", text))
