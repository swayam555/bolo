from bolo.config import DEFAULTS
from bolo.formatter import format_text
from bolo.store import Store
from bolo.vocab import PACK_TERMS, learn_from_edit, terms_for_prompt


def test_pack_fixes_split_brand_names():
    out = format_text("push it to get hub and send on whats app, pay on phone pe", DEFAULTS).text
    assert "GitHub" in out and "WhatsApp" in out and "PhonePe" in out


def test_pack_can_be_turned_off():
    cfg = {**DEFAULTS, "builtin_terms": False}
    assert "git hub" in format_text("push to git hub", cfg).text.lower()


def test_pack_does_not_touch_normal_words():
    s = "the cloud code review went well, yaar"
    assert format_text(s, DEFAULTS).text.lower().rstrip(".") == s


def test_learn_name_fix():
    assert learn_from_edit("Ask Shriya about it", "Ask Shreya about it") == [("Shriya", "Shreya")]


def test_learn_multiword_fix():
    pairs = learn_from_edit("use cloud and cold now", "use Claude Code now")
    assert pairs == [("cloud and cold", "Claude Code")]


def test_learn_ignores_rewrites_case_and_punctuation():
    assert learn_from_edit("send it today", "please ship tomorrow morning") == []
    assert learn_from_edit("hello there", "Hello there") == []
    assert learn_from_edit("hello there", "hello, there!") == []


def test_learn_ignores_stopwords():
    assert learn_from_edit("it is good", "it was good") == []


def test_store_counts_corrections():
    s = Store(":memory:")
    assert s.note_correction("cloud code", "Claude Code") == 1
    assert s.note_correction("cloud code", "Claude Code") == 2
    assert not s.has_entry("Claude Code")
    s.add_entry("Claude Code")
    assert s.has_entry("Claude Code")


def test_prompt_puts_your_words_first_and_fits():
    s = Store(":memory:")
    s.add_entry("Shreya")
    s.add_entry("Claude Code")
    s.add_entry("cloud code", "Claude Code")
    p = terms_for_prompt(s.entries(False), 250)
    assert p.startswith("Claude Code, Shreya") or p.startswith("Shreya")
    assert len(p) <= 252 and p.count("Claude Code") == 1
    assert terms_for_prompt([], 250, pack=False) is None
    assert PACK_TERMS[0] in terms_for_prompt([], 250)


def test_erase_presses_backspace_per_character():
    from bolo.inject import KS_BACKSPACE, Inserter

    sent = []

    class FakeKb:
        def send(self, events):
            sent.extend(events)

    ins = Inserter.__new__(Inserter)
    ins.kb, ins.backend = FakeKb(), "mutter"
    assert ins.erase(3)
    assert sent == [(KS_BACKSPACE, True), (KS_BACKSPACE, False)] * 3
    assert ins.erase(0)
