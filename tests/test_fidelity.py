"""Real clips from the user's own voice notes (offline text = what the Hinglish model heard)."""
from bolo.engine import keeps_words

P2_OFFLINE = "And yah jo oopar bheja hai mainne, this is a growth, international growth plan. So, isko bhi just make a deck of sort this way."


def test_rejects_llm_that_translated_english_into_hindi():
    bad = "Aur yeh jo oopar bheja hai maine, yeh ek international growth plan hai, to isko bhi ek deck bana is tarah."
    assert not keeps_words(P2_OFFLINE, bad)


def test_rejects_whisper_that_translated_hindi_into_english():
    off = "To team idea headline kya hai mere ko samajh nahin aa raha hai ismen? 1 and second vaala."
    bad = "I don't understand what is the team idea, the headline in this. One and second one."
    assert not keeps_words(off, bad)


def test_accepts_better_spelling_of_same_words():
    good = "Aur yeh jo oopar bheja hai maine, this is a growth, international growth plan. So isko bhi just make a deck of sort this way."
    assert keeps_words(P2_OFFLINE, good)
    assert keeps_words("Mainne meeting ke baad repo mein code push kiya", "Maine meeting ke baad repo mein code push kiya")


def test_short_text_is_never_blocked():
    assert keeps_words("ok theek hai", "Okay, theek hai.")
