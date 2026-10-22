from bolo.engine import is_pure_hindi, merge_english
from bolo.romanize import romanize


def test_romanize_reads_like_chat():
    assert romanize("मुझे कल की बात समझ नहीं आई") .split()[:3] == ["mujhe", "kal", "ki"]
    assert romanize("करना अपना समझना") == "karna apna samajhna"      # silent schwa
    assert romanize("क्या कर रहे हो") == "kya kar rahe ho"
    assert romanize("में हमें करें") == "mein hamein karein"
    assert romanize("चाहिए लिए") == "chaahiye liye"
    assert romanize("सड़क दौड़ ज़रूर") == "sadak daud zaroor"
    assert romanize("१७६७ में।") == "1767 mein."


def test_merge_keeps_english_words_and_drops_invented_tails():
    assert merge_english("Mujhe bhi ek budget banaana chahiye",
                         "mujhe bhi ek bajat banaana chahiye") == "mujhe bhi ek budget banaana chahiye"
    assert merge_english("Ek bug database connection se juda tha",
                         "ek bag database kanekshan se juda tha") == "Ek bug database connection se juda tha".replace("Ek", "ek")
    # words the Hindi model adds after everything the Hinglish model heard are invented
    out = merge_english("kaam hai", "kaam hai baithak mein steshan ka nirnay")
    assert out == "kaam hai"
    # a word the Hinglish model missed inside the sentence is kept
    assert merge_english("main ghar ja hoon", "main ghar ja raha hoon") == "main ghar ja raha hoon"


def test_pure_hindi_detection():
    assert is_pure_hindi("Haathi aur jiraav jaise kuchh jaanvar kaaron ke bahut karib chale jaate hain")
    assert is_pure_hindi("Mera kaam ho gaya hai aur main ghar ja raha hoon")
    assert not is_pure_hindi("Then I went for a walk in the park")
    assert not is_pure_hindi("Please send the report and the presentation tomorrow")
