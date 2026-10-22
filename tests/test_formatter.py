from bolo.formatter import casual_spelling, format_text, remove_fillers

CFG = {"style": "casual", "casual_spelling": True, "remove_fillers": True, "voice_commands": True}


def fmt(raw, dictionary=(), snippets=(), **over):
    return format_text(raw, {**CFG, **over}, dictionary, snippets)


def test_hinglish_stays_in_english_letters():
    assert fmt("Tum kya kar rahe ho?").text == "Tum kya kar rahe ho?"


def test_casual_spelling():
    assert casual_spelling("Aaj mainne kaam kiya kyonki zaroori tha") == "Aaj maine kaam kiya kyunki zaroori tha"
    assert casual_spelling("Mujhe meeting ke lie chaahie") == "Mujhe meeting ke liye chahiye"
    # English "lie" is left alone
    assert casual_spelling("Don't lie to me") == "Don't lie to me"
    assert casual_spelling("Nahin yaar") == "Nahi yaar"


def test_casual_spelling_can_be_turned_off():
    assert fmt("mainne bola", casual_spelling=False).text == "Mainne bola"


def test_fillers_removed():
    assert remove_fillers("Um, so I was thinking uh we should go") == "so I was thinking we should go"
    assert fmt("Umm, kal milte hain, hmm.").text == "Kal milte hain"
    # words that merely contain filler letters survive
    assert fmt("The umbrella is in the hmmm humble hut.").text == "The umbrella is in the humble hut"


def test_styles():
    raw = "tum kya kar rahe ho? main kal aaunga."
    assert fmt(raw, style="formal").text == "Tum kya kar rahe ho? Main kal aaunga."
    assert fmt(raw, style="casual").text == "Tum kya kar rahe ho? Main kal aaunga."
    assert fmt("main kal aaunga.", style="casual").text == "Main kal aaunga"
    assert fmt("Main kal aaunga.", style="very_casual").text == "main kal aaunga"
    assert fmt("i think I can", style="very_casual").text == "I think I can"
    assert fmt("ok so i think", style="casual").text == "Ok so I think"


def test_voice_commands():
    r = fmt("Hello team, new line, the build is ready. Press enter.")
    assert r.text == "Hello team\nThe build is ready"
    assert r.press_enter
    assert fmt("Point one. New paragraph. Point two.").text == "Point one.\n\nPoint two."
    assert fmt("Kal milte hain. Nahi, scratch that. Parso milte hain.").text == "Kal milte hain. Parso milte hain."
    assert fmt("press enter").text == "" and fmt("press enter").press_enter
    assert fmt("New line", voice_commands=False).text == "New line"


def test_dictionary_replacements_and_snippets():
    d = [{"id": 1, "phrase": "cooper netes", "replacement": "Kubernetes"},
         {"id": 2, "phrase": "Swayam", "replacement": None}]
    s = [{"id": 3, "phrase": "my email", "replacement": "swayam@example.com"},
         {"id": 4, "phrase": "sign off", "replacement": "Thanks,\nSwayam"}]
    r = fmt("Deploy it on cooper netes today.", d, s)
    assert r.text == "Deploy it on Kubernetes today" and r.used_ids == [1]
    r = fmt("My email.", d, s)
    assert r.text == "swayam@example.com" and r.used_ids == [3]
    assert fmt("Mera email hai my email, likh lo", d, s).text == "Mera email hai swayam@example.com, likh lo"
    assert fmt("sign off", d, s).text == "Thanks,\nSwayam"


def test_tidy_spacing():
    assert fmt("hello ,world  .  ok").text == "Hello, world. Ok"
    assert fmt("").text == ""


# editing commands said while dictating
def test_scratch_that_removes_previous_sentence():
    # (casual style: a one-sentence message has no full stop)
    assert fmt("I will meet you on Monday. Scratch that. I will meet you on Tuesday.").text == \
        "I will meet you on Tuesday"
    assert fmt("First point. Second point, scratch that, third point.").text == "First point. Third point."
    assert fmt("Kal milte hain. Nahi, scratch that. Parso milte hain.").text == "Kal milte hain. Parso milte hain."


def test_delete_last_words():
    assert fmt("Send the report to Rahul. Delete last word. Amit, please.").text == "Send the report to Amit, please"
    assert fmt("Call me at 6 in the evening. Delete last 3 words tomorrow morning.").text == \
        "Call me at six tomorrow morning"
    assert fmt("Call me at six in the evening, delete the last two words, tomorrow.").text == "Call me at six in tomorrow"


def test_delete_specific_word_or_phrase():
    assert fmt("The meeting is at 5 in the evening. Delete the word evening, morning.").text == \
        "The meeting is at five in the morning"
    assert fmt("Meet Rahul and Amit at the station. Delete the words and Amit.").text == "Meet Rahul at the station"
    # only the last time it was said
    assert fmt("Red car, red bike. Delete the word red.").text == "Red car, bike"


def test_delete_everything():
    assert fmt("This is all wrong. Delete everything. Hello team, the build is ready.").text == \
        "Hello team, the build is ready"
    assert fmt("Bakwaas. Start over. Theek hai.").text == "Theek hai"


def test_hindi_editing_commands():
    assert fmt("Mujhe chaay chaahie yah hata do mujhe coffee chaahie.").text == "Mujhe coffee chahiye"
    assert fmt("Kal mein nahin aaunga sab hata do aaj mein aaunga.").text == "Aaj mein aaunga"
    assert fmt("Mera kaam ho gaya, aakhiri do shabd hatao, chal raha hai.").text == "Mera kaam chal raha hai"
    assert fmt("Main ghar ja raha hoon aakhiri shabd hatao tha.").text == "Main ghar ja raha tha"
    assert fmt("Pehla message. Isko hata do. Doosra message.").text == "Doosra message"
    assert fmt("Pehla. Doosra, ye hata do, teesra.").text == "Pehla. Teesra."


def test_normal_sentences_are_not_treated_as_commands():
    for s in ("Please delete that file and delete everything in the folder.",
              "We will start over the weekend.",
              "He wanted to delete the last version of the app.",
              "Kaam shuru karte hain, sab theek hai.",
              "I remove the words from the board every day"):
        assert fmt(s, style="formal").text == s.rstrip(".") + ".", s


def test_commands_can_be_turned_off():
    assert fmt("Monday. Scratch that. Tuesday.", voice_commands=False).text == "Monday. Scratch that. Tuesday."


def test_whisper_repetition_loops_are_cut():
    from bolo.engine import collapse_loops
    assert collapse_loops("tha halki halki halki halki halki hava") == "tha halki halki hava"
    assert collapse_loops("I took a lot of I took a lot of I took a lot of") == "I took a lot of"
    # natural speech is untouched
    for s in ("halki halki hava chal rahi thi", "dheere dheere chalo", "a lot of photos and a lot of fun",
              "kya kya hua batao"):
        assert collapse_loops(s) == s


def test_small_numbers_become_words_in_the_right_language():
    assert fmt("Bank ke liye 2.").text == "Bank ke liye do"
    assert fmt("Mujhe 2 din chahiye aur 3 baje aana.").text == "Mujhe do din chahiye aur teen baje aana"
    assert fmt("Kal 8 baje train hai.").text == "Kal aath baje train hai"
    assert fmt("I said I will say 1.").text == "I said I will say one"
    assert fmt("We have 12 apples and 3 bananas.").text == "We have 12 apples and three bananas"
    # real numbers stay digits
    assert fmt("Meeting at 5 pm, then 5:30 dinner, costs ₹500 or 5% or 2.5 kg.", style="formal").text == \
        "Meeting at 5 pm, then 5:30 dinner, costs ₹500 or 5% or 2.5 kg."
    assert fmt("Version 2026 has 10x speed.", style="formal").text == "Version 2026 has 10x speed."
    assert fmt("Bank ke liye 2.", numbers_as_words=False).text == "Bank ke liye 2"


def test_noise_words_and_brackets_are_not_speech():
    from bolo.engine import BRACKETED, NOISE_ONLY
    for s in ("Huh.", "hmm", "Uh?", "Oh.", "Mm-hmm"):
        assert NOISE_ONLY.match(s) or s == "Mm-hmm", s
    for s in ("Haan.", "Huh, kya bola?", "Oh no, I forgot"):
        assert not NOISE_ONLY.match(s), s
    assert BRACKETED.sub(" ", "Hello [Music] team (laughs)").split() == ["Hello", "team"]


def test_doubled_end_punctuation_is_merged():
    from bolo.config import DEFAULTS
    from bolo.formatter import format_text
    assert format_text("Tum kya kar rahe ho? ?", DEFAULTS).text == "Tum kya kar rahe ho?"
    assert format_text("Kya hua?. Bolo!!", DEFAULTS).text == "Kya hua? Bolo!"
    assert format_text("Ruko... phir", DEFAULTS).text == "Ruko... Phir"   # an ellipsis stays
