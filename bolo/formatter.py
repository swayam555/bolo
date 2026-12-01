"""Turns raw speech-to-text output into the text that gets typed.

Wispr Flow does this step ("polish") with a cloud LLM. Bolo does it offline
with rules: voice commands, filler removal, chat-style Hinglish spelling,
style, dictionary replacements and snippets.
"""
import re
from dataclasses import dataclass, field

# The Hinglish model writes careful romanisation (mainne, kyonki, chaahie).
# People type chat spelling (maine, kyunki, chahiye). Only unambiguous words.
CASUAL = {
    "mainne": "maine", "kyonki": "kyunki", "kyon": "kyun", "nahin": "nahi", "naheen": "nahi",
    "kyaa": "kya", "kie": "kiye", "gae": "gaye", "gai": "gayi", "bhaarat": "Bharat",
    "achchha": "accha", "achchhe": "acche", "achchhi": "acchi", "achchhaa": "accha",
    "thik": "theek", "chaahie": "chahiye", "chaahiye": "chahiye", "chahie": "chahiye",
    "chaahta": "chahta", "chaahti": "chahti", "chaahte": "chahte",
    "kahaan": "kahan", "yahaan": "yahan", "vahaan": "wahan", "vah": "woh", "vo": "wo",
    "ham": "hum", "hamen": "humein", "tumhen": "tumhe", "unhen": "unhe", "inhen": "inhe", "mujhen": "mujhe",
    "javaab": "jawab", "vaala": "wala", "vaali": "wali", "vaale": "wale", "vaapas": "wapas",
    "vaise": "waise", "shaayad": "shayad", "pahale": "pehle", "pahle": "pehle",
    "lagata": "lagta", "lagati": "lagti", "lagate": "lagte", "karata": "karta", "karati": "karti",
    "karate": "karte", "rahata": "rehta", "rahati": "rehti", "rahate": "rehte",
    "kahata": "kehta", "kahati": "kehti", "kahate": "kehte", "sakata": "sakta", "sakati": "sakti",
    "sakate": "sakte", "chalata": "chalta", "chalati": "chalti", "chalate": "chalte",
    "dekhata": "dekhta", "dekhati": "dekhti", "dekhate": "dekhte", "bolata": "bolta",
    "bolati": "bolti", "bolate": "bolte", "milata": "milta", "milati": "milti", "milate": "milte",
    "samajhata": "samajhta", "sochata": "sochta", "likhata": "likhta", "padhata": "padhta",
    "uthana": "uthna", "dekhana": "dekhna", "bolana": "bolna", "milana": "milna", "chalana": "chalna",
    "likhana": "likhna", "padhana": "padhna", "samajhana": "samajhna", "sochana": "sochna",
    "bhejana": "bhejna", "rakhana": "rakhna", "khelana": "khelna", "baithana": "baithna",
    "tumhaara": "tumhara", "tumhaari": "tumhari", "tumhaare": "tumhare",
    "hamaara": "hamara", "hamaari": "hamari", "hamaare": "hamare",
    "unaka": "unka", "unaki": "unki", "unake": "unke", "usaka": "uska", "usaki": "uski", "usake": "uske",
    "isaka": "iska", "isaki": "iski", "isake": "iske", "jisaka": "jiska", "kisaka": "kiska",
    "aapaka": "aapka", "aapaki": "aapki", "aapake": "aapke",
    "kitana": "kitna", "kitani": "kitni", "kitane": "kitne", "itana": "itna", "itani": "itni",
    "itane": "itne", "jitana": "jitna", "utana": "utna", "apana": "apna", "apani": "apni", "apane": "apne",
    "sapana": "sapna", "khaana": "khana", "khaane": "khane", "zyaada": "zyada", "jyaada": "zyada",
    "sirph": "sirf", "bataana": "batana", "bataao": "batao", "aaenge": "aayenge", "jaenge": "jayenge",
    "aaega": "aayega", "jaega": "jayega", "aaegi": "aayegi", "jaegi": "jayegi",
}
# "lie" is English unless a Hindi postposition comes before it ("ke lie" -> "ke liye").
LIYE_AFTER = {"ke", "ki", "kar", "iske", "uske", "unke", "inke", "kiske", "jiske", "aapke", "mere",
              "tere", "hamare", "tumhare", "isi", "kisi", "is", "us", "sabke", "apne", "iss", "uss"}

FILLERS = r"(?:u+m+|u+h+m*|e+r+m+|h+m+|m+h*m+)"
FILLER_RE = re.compile(rf"(?i)(^|[\s,]){FILLERS}[,.]?(?=\s|$)")

# A comma before the command goes; a full stop or question mark stays.
NEWPARA_RE = re.compile(r"(?i)[,;]?\s*\bnew paragraph\b[,.;!?]?\s*")
NEWLINE_RE = re.compile(r"(?i)[,;]?\s*\b(?:new line|next line|nayi line|nai line)\b[,.;!?]?\s*")
ENTER_RE = re.compile(r"(?i)[,.;!?]?\s*\bpress enter\b[,.!?]?\s*$")


@dataclass
class Result:
    text: str
    press_enter: bool = False
    used_ids: list = field(default_factory=list)


def _match_case(src, repl):
    if src[:1].isupper() and repl[:1].islower():
        return repl[0].upper() + repl[1:]
    return repl


def casual_spelling(text):
    out, prev = [], ""
    for tok in re.split(r"(\W+)", text):
        low = tok.lower()
        if low in CASUAL:
            tok = _match_case(tok, CASUAL[low])
        elif low == "lie" and prev in LIYE_AFTER:
            tok = _match_case(tok, "liye")
        if tok.strip() and re.match(r"\w", tok):
            prev = tok.lower()
        out.append(tok)
    return "".join(out)


def remove_fillers(text):
    text = FILLER_RE.sub(lambda m: m.group(1), text)
    text = re.sub(r",(\s*,)+", ",", text)
    return re.sub(r" {2,}", " ", re.sub(r"^[\s,]+|[\s,]+$", "", text))


# Editing commands said while dictating. Each one acts on what was said before it.
# Ambiguous English ones ("delete that", "delete everything") only count as a
# separate phrase (punctuation or start/end around them), so "please delete that
# file" stays as text. Hindi ones and "scratch that" count anywhere.
_B = r"(?:^|(?<=[.,!?;:\n]))\s*"              # clause start
_E = r"\s*(?:[.,!?;:]+|$)"                      # clause end
_NUMS = (r"\d+|one|two|three|four|five|six|seven|eight|nine|ten|"
         r"ek|teen|char|chaar|paanch|panch|chhah|che|saat|aath|nau|das")
_NUM = rf"(?P<n>{_NUMS})"
NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10, "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5,
           "panch": 5, "chhah": 6, "che": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10}
_HATAO = r"(?:hata\s*do|hatao|hata\s*dijiye|hata\s*dena|mita\s*do|mitao|delete\s*kar\s*do|delete\s*karo)"
EDITS = [
    ("all", re.compile(rf"(?i)\b(?:sab|sab\s*kuchh|sab\s*kuch|saara|sara)\s+{_HATAO}\b[.,!?]?")),
    ("all", re.compile(rf"(?i){_B}(?:delete|clear|erase)\s+(?:everything|all\s+of\s+(?:it|that)|it\s+all)"
                       rf"|{_B}start\s+(?:over|again)(?={_E})")),
    ("words", re.compile(rf"(?i)\b(?:delete|remove|erase)\s+(?:the\s+)?last\s+(?:{_NUM}\s+)?words?\b[.,!?]?")),
    ("words", re.compile(rf"(?i)\b(?:aakhiri|akhiri|aakhri|akhri|last|pichhla|pichla|pichhle|pichle)\s+"
                         rf"(?:(?P<n2>do|{_NUMS})\s+)?(?:shabd|word|words|lafz)\s+{_HATAO}\b[.,!?]?")),
    ("phrase", re.compile(r"(?i)\b(?:delete|remove|erase)\s+the\s+words?\s+")),
    ("sentence", re.compile(r"(?i)\bscratch\s+that\b[.,!?]?")),
    ("sentence", re.compile(rf"(?i){_B}(?:delete|remove|erase)\s+(?:that|(?:the\s+)?last\s+sentence)(?={_E})[.,!?]?")),
    ("sentence", re.compile(rf"(?i)\b(?:ye|yeh|yah|yahi|ise|isse|isko|is\s+ko|ye\s+wala|yah\s+vaala|pichhla|pichla"
                            rf"|last\s+wala|last\s+line|ye\s+line)\s+{_HATAO}\b[.,!?]?")),
]


def _drop_sentence(out):
    stripped = out.rstrip(" ,;")
    cut = max(stripped.rfind(c, 0, len(stripped) - 1) for c in ".!?\n")
    return out[:cut + 1] if cut >= 0 else ""


def _drop_words(out, n):
    out = out.rstrip(" ,.!?;")
    return re.sub(r"(?:\s*[^\s]+){%d}$" % n, "", out) if n > 0 else out


def _drop_phrase(out, rest):
    """Removes the longest run of upcoming words (up to the next punctuation)
    that was said earlier. The words after it carry on as normal text."""
    m = re.match(r"\s*([^.,!?;:\n]*)", rest)
    words = m.group(1).split()[:8]
    for k in range(len(words), 0, -1):
        rx = re.compile(r"(?i)(?<!\w)" + r"[\s,]+".join(map(re.escape, words[:k])) + r"(?!\w)")
        hits = list(rx.finditer(out))
        if hits:
            h = hits[-1]
            tail = out[h.end():]
            if re.fullmatch(r"[\s.,!?;:]*", tail):
                tail = ""  # it ended the text: what follows replaces it, so drop its full stop too
            out = out[:h.start()].rstrip(" ") + " " + tail.lstrip(" ,")
            rest = re.sub(r"^\s*" + r"\s+".join(map(re.escape, words[:k])) + r"[.,!?;:]*", "", rest, flags=re.I)
            return out.strip(), rest, True
    return out, rest, False


def _continue_sentence(rest):
    """After deleting words mid-sentence, the next word continues that sentence:
    "evening. Morning" -> "morning". Names (not ordinary words) keep their capital."""
    m = re.match(r"([\s,.;!?]*)([A-Z][a-z]+)", rest)
    if m:
        from .engine import _vocab
        word = m.group(2).lower()
        if word in _vocab()[0]:
            rest = rest[:m.start(2)] + word + rest[m.end(2):]
    return rest


def apply_edits(text):
    out, rest = "", text
    while True:
        found = None
        for kind, rx in EDITS:
            m = rx.search(rest)
            if m and (found is None or m.start() < found[1].start()):
                found = (kind, m)
        if not found:
            return (out + " " + rest).strip() if out else rest.strip()
        kind, m = found
        out = (out + " " + rest[:m.start()]).strip()
        rest = rest[m.end():]
        if kind == "all":
            out = ""
        elif kind == "sentence":
            out = _drop_sentence(out)
        elif kind == "words":
            n = (m.groupdict().get("n") or m.groupdict().get("n2") or "1").lower()
            out = _drop_words(out, int(n) if n.isdigit() else NUMBERS.get(n, 1))
        elif kind == "phrase":
            out, rest, ok = _drop_phrase(out, rest)
            if not ok:  # nothing like that was said: it was ordinary speech, keep it
                out = (out + " " + m.group(0)).strip()
                continue
        if kind in ("phrase", "words") and out and out[-1] not in ".!?\n":
            rest = _continue_sentence(rest)
        rest = re.sub(r"^[\s,.;!?]+", " ", rest)


# Whisper turns spoken numbers into digits, so Hindi "do" (give / two) becomes "2"
# and "one" becomes "1". Small standalone numbers go back to words, in the
# language of their sentence. Times, money, units, decimals and big numbers stay digits.
HINDI_NUM = ["shunya", "ek", "do", "teen", "chaar", "paanch", "chhe", "saat", "aath", "nau", "das"]
ENGLISH_NUM = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
HINDI_HINTS = set("""hai hain ka ki ke ko se mein main par aur bhi nahi nahin kya ho tha thi kar karo karna
karta karti raha rahi rahe liye liya mujhe mera meri mere tum tera teri aap hum yeh ye yah woh wo vo jo
toh bahut kuch kuchh sab abhi kal aaj baje din ghante saal log wala wali wale haan accha theek yaar bhai
de dena dijiye diya lo lena chahiye sakta sakti gaya gayi jaana ja jao aana aao hoga hogi tha the""".split())
ENGLISH_HINTS = set("""the is are was were i you he she it we they a an of to and in on for with that this
will would can could should my your our their be have has had not but at from by what which when""".split())
_NUM_RE = re.compile(r"(?<![\w₹$€£.,:/#+-])(\d{1,2})(?![\w%:/]|[.,]\d|\s*(?:am|pm|a\.m|p\.m|kg|km|cm|mm|gb|mb|"
                     r"kb|rs|percent|%|x)\b)", re.I)


def numbers_to_words(text):
    out = []
    for sent in re.split(r"(?<=[.!?])(?=\s)|(?<=\n)", text):
        toks = re.findall(r"[a-z]+", sent.lower())
        hindi = sum(t in HINDI_HINTS for t in toks) > sum(t in ENGLISH_HINTS for t in toks)
        names = HINDI_NUM if hindi else ENGLISH_NUM
        out.append(_NUM_RE.sub(lambda m: names[int(m.group(1))] if int(m.group(1)) <= 10 else m.group(1), sent))
    return "".join(out)


def _capitalize_sentences(text):
    text = re.sub(r"(^|[.!?]\s+|\n\s*)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)
    return re.sub(r"\bi\b(?=['\s,.!?]|$)", "I", text)


def apply_style(text, style):
    if not text:
        return text
    if style == "very_casual":
        text = re.sub(r"\bi\b(?=['\s,.!?]|$)", "I", text.lower())
        return re.sub(r"\.$", "", text)
    text = _capitalize_sentences(text)
    if style == "formal":
        if text[-1] not in ".!?:;…)\"'":
            text += "."
        return text
    # casual: one-sentence messages don't need a full stop, like chat
    if text.endswith(".") and not text.endswith("...") and len(re.findall(r"[.!?](?:\s|$)", text)) == 1:
        text = text[:-1]
    return text


def _phrase_re(phrase):
    words = [re.escape(w) for w in phrase.split()]
    return re.compile(r"(?i)(?<!\w)" + r"[\s,]+".join(words) + r"(?!\w)")


def apply_entries(text, entries, used):
    # Longest phrases first, so "my work email" wins over "email".
    for e in sorted(entries, key=lambda e: -len(e["phrase"])):
        if not e.get("replacement"):
            continue
        rx = _phrase_re(e["phrase"])
        if rx.search(text):
            repl = e["replacement"]
            text = rx.sub(lambda m: repl, text)
            used.append(e["id"])
    return text


def tidy(text):
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" +([,.!?;:])", r"\1", text)
    text = re.sub(r"([,;:])(?=[^\s\d])", r"\1 ", text)
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    text = re.sub(r",([.!?])", r"\1", text)
    text = re.sub(r",(\s*,)+", ",", text)
    text = re.sub(r"^[\s,]+", "", text)
    text = re.sub(r"\.{4,}", "...", text)
    # a stray "?" or "." from a separately decoded last piece: "ho? ?" -> "ho??" -> "ho?"
    text = re.sub(r"([?!])[?!.]+", r"\1", text)
    text = re.sub(r"(?<!\.)\.([?!])", r"\1", text)
    return text.strip(" \t")


_BUILTIN = []


def _builtin_entries():
    if not _BUILTIN:
        from .vocab import PACK_FIXES
        _BUILTIN.extend({"id": None, "phrase": k, "replacement": v} for k, v in PACK_FIXES.items())
    return _BUILTIN


def format_text(raw, cfg, dictionary=(), snippets=()):
    text = " ".join(raw.split())
    press_enter = False
    if cfg.get("voice_commands", True):
        if ENTER_RE.search(text):
            press_enter = True
            text = ENTER_RE.sub("", text)
        text = apply_edits(text)
        text = NEWPARA_RE.sub("\n\n", text)
        text = NEWLINE_RE.sub("\n", text)
    if cfg.get("remove_fillers", True):
        text = remove_fillers(text)
    if cfg.get("numbers_as_words", True):
        text = numbers_to_words(text)
    if cfg.get("casual_spelling", True):
        text = casual_spelling(text)
    text = tidy(text)
    text = apply_style(text, cfg.get("style", "casual"))
    used = []
    if cfg.get("builtin_terms", True):
        text = apply_entries(text, _builtin_entries(), used)
        used[:] = [i for i in used if i is not None]
    text = apply_entries(text, dictionary, used)
    # A snippet said on its own replaces the whole thing, punctuation included.
    bare = re.sub(r"[^\w\s]", "", text).strip().lower()
    whole = [s for s in snippets if " ".join(s["phrase"].lower().split()) == " ".join(bare.split())]
    if whole:
        text = whole[0]["replacement"]
        used.append(whole[0]["id"])
    else:
        text = apply_entries(text, snippets, used)
    return Result(tidy(text), press_enter, used)
