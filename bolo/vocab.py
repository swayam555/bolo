"""Vocabulary that makes the recogniser spell YOUR words right.

Two sources, both feeding the dictionary the same way:

* a built-in pack of tech terms and Indian brands (spoken-form fixes like "git hub" -> "GitHub"
  that are safe in any sentence), and
* learning from the edits you make in Bolo's editor (what Wispr Flow's auto-dictionary and
  TypeWhisper's correction learning do): fix "cloud code" to "Claude Code" once and Bolo
  remembers the right word as vocabulary; fix it twice and it corrects the mistake by itself.

Everything stays on this computer.
"""
import difflib
import re

# Safe spoken-form fixes: the left side is how a recogniser splits or respells the word, and it
# is never a normal phrase on its own. (A fix like "cloud code" -> "Claude Code" is NOT here:
# "cloud code" can be a real phrase, so it is only learned from your own edits.)
PACK_FIXES = {
    "git hub": "GitHub", "get hub": "GitHub", "github": "GitHub", "git lab": "GitLab",
    "java script": "JavaScript", "type script": "TypeScript", "node js": "Node.js",
    "react js": "React", "next js": "Next.js", "mongo db": "MongoDB", "my sql": "MySQL",
    "post gres": "Postgres", "postgre sql": "PostgreSQL", "fast api": "FastAPI",
    "open ai": "OpenAI", "chat gpt": "ChatGPT", "chat g p t": "ChatGPT", "g p t": "GPT",
    "whats app": "WhatsApp", "what's app": "WhatsApp", "you tube": "YouTube", "linked in": "LinkedIn",
    "insta gram": "Instagram", "face book": "Facebook", "net flix": "Netflix", "wi fi": "Wi-Fi",
    "phone pe": "PhonePe", "google pay": "Google Pay", "pay tm": "Paytm", "gpay": "GPay",
    "swiggy": "Swiggy", "zomato": "Zomato", "flipkart": "Flipkart",
    "a p i": "API", "u r l": "URL", "u p i": "UPI", "p d f": "PDF", "c s v": "CSV",
    "s q l": "SQL", "h t m l": "HTML", "c s s": "CSS", "l l m": "LLM",
    "o t p": "OTP", "k y c": "KYC", "g s t": "GST", "e m i": "EMI", "s i p": "SIP",
    "vs code": "VS Code", "v s code": "VS Code", "ui ux": "UI/UX",
}

# Words the recogniser should be told to expect (they go into the Whisper prompt).
PACK_TERMS = [
    "GitHub", "repo", "commit", "deploy", "API", "frontend", "backend", "database", "Docker",
    "Python", "React", "Node.js", "Claude", "ChatGPT", "WhatsApp", "LinkedIn", "YouTube",
    "Instagram", "Gmail", "Zoom", "Slack", "Notion", "UPI", "Paytm", "PhonePe", "Flipkart",
    "Swiggy", "Zomato", "Aadhaar", "PAN", "GST", "Reliance", "Tata", "Adani", "Infosys", "Wipro",
]

# Words that carry no information as a "correction" (the user rewrote the sentence instead).
_STOP = set("""a an the and or but so if of to in on at for with by is are was were be been am i you he
she it we they my your his her our their this that these those not no yes ok okay hai hain ka ki ke ko se
mein me par pe aur bhi nahi kya ho tha thi the hu hoon ye woh wo""".split())


def _tokens(text):
    return re.findall(r"[\w'+#./-]+|[^\w\s]", text)


def _ratio(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def learn_from_edit(before, after, max_words=3):
    """(wrong, right) pairs from the words you changed between `before` (what Bolo typed) and
    `after` (your edit). Only small fixes count: a rewritten sentence teaches nothing, a changed
    word does. Case-only and punctuation-only edits are ignored."""
    a, b = _tokens(before), _tokens(after)
    if not a or not b or len(a) > 400:
        return []
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "replace":
            continue
        old, new = a[i1:i2], b[j1:j2]
        if not (1 <= len(old) <= max_words and 1 <= len(new) <= max_words):
            continue
        if any(not re.search(r"\w", t) for t in old + new):
            continue                                    # punctuation edit
        wrong, right = " ".join(old), " ".join(new)
        if wrong.lower() == right.lower() or wrong.lower() in _STOP or len(right) < 2:
            continue
        # a recognition mistake sounds like the right word; a rewrite does not
        if _ratio(wrong.replace(" ", ""), right.replace(" ", "")) < 0.45:
            continue
        out.append((wrong, right))
    return out


def terms_for_prompt(entries, limit=250, pack=True):
    """The prompt handed to Whisper: your dictionary words first, then the built-in pack,
    cut at `limit` characters on a word boundary."""
    words = []
    for e in entries:
        if not e.get("is_snippet"):
            words.append(e["replacement"] or e["phrase"])
    if pack:
        words += PACK_TERMS
    seen, out, size = set(), [], 0
    for w in words:
        k = w.lower()
        if k in seen:
            continue
        if size + len(w) + 2 > limit:
            break
        seen.add(k)
        out.append(w)
        size += len(w) + 2
    return (", ".join(out) + ".") if out else None
