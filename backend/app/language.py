"""The survivor's language: English, Roman Urdu or Urdu script, detected from what she writes.

Awaaz follows her language message by message instead of asking her to pick one: the Intake Agent is told to
reply in it, and every fixed message (greeting, fallback interview, system replies) exists in all three. The
drafts for the authorities and the public stay in English.

Danger is still detected only by the Intake Agent (signal_danger), never by keyword lists.
"""

import re
from typing import Literal

Lang = Literal["en", "roman_ur", "ur"]

ARABIC = re.compile(r"[؀-ۿ]")
LATIN = re.compile(r"[A-Za-z]")
# Roman Urdu function words. Words that are also common English ("he", "me", "or", "us") are left out.
ROMAN_UR = {"hai", "ha", "hain", "ka", "ki", "ke", "ko", "ne", "se", "mein", "main", "mai", "mujhe", "mujhay", "mjhe",
            "nahi", "nhi", "nai", "aur", "tha", "thi", "thay", "wo", "woh", "ye", "yeh", "kya", "kar", "kr", "raha",
            "rahi", "rha", "rhi", "bhi", "jab", "phir", "usne", "uska", "uski", "mera", "meri", "mere", "hum", "aap",
            "ap", "kal", "abhi", "pata", "haan", "han", "ji", "bohat", "bohot", "bahut", "sath", "saath", "kuch",
            "koi", "gaya", "gayi", "diya", "liya", "karta", "karti", "kiya", "hua", "hui", "wala", "wali", "lekin",
            "magar", "pehle", "pichle", "baad", "ghar", "bas", "shukriya", "batana", "chahti", "sakti", "hoon", "hun"}


def detect(text: str) -> Lang | None:
    """Her language in this message, or None when it is too short to tell (a city name, "skip", a number)."""
    arabic, latin = len(ARABIC.findall(text)), len(LATIN.findall(text))
    if arabic and arabic >= latin:
        return "ur"
    words = re.findall(r"[a-z']+", text.lower())
    if not words:
        return None
    roman = sum(w in ROMAN_UR for w in words)
    if roman >= 2 or (roman and len(words) <= 4) or roman / len(words) >= 0.15:
        return "roman_ur"
    return "en" if len(words) >= 4 else None


def follow(state: dict, text: str) -> Lang:
    """Update and return the conversation language: a message that clearly has one switches it."""
    lang = detect(text) or state.get("lang") or "en"
    state["lang"] = lang
    return lang


GREETING = (
    "Thank you for trusting us. I'm here to listen, and you can skip any question. "
    "Whenever you're ready, could you tell me in your own words what happened?\n\n"
    "Aap Roman Urdu ya Urdu mein bhi likh sakti hain. آپ اردو میں بھی لکھ سکتی ہیں۔"
)

MESSAGES: dict[str, dict[Lang, str]] = {
    "preparing": {
        "en": "Thank you. I'm preparing two drafts for you to review now.",
        "roman_ur": "Shukriya. Main ab aap ke review ke liye do drafts tayyar kar rahi hoon.",
        "ur": "شکریہ۔ میں اب آپ کے جائزے کے لیے دو مسودے تیار کر رہی ہوں۔",
    },
    "trouble": {
        "en": "I'm sorry, I had trouble understanding that. Could you tell me again, in any words you like?",
        "roman_ur": "Maazrat, main yeh theek se samajh nahi saki. Kya aap dobara bata sakti hain, jaise bhi aap chahein?",
        "ur": "معذرت، میں یہ ٹھیک سے سمجھ نہیں سکی۔ کیا آپ دوبارہ بتا سکتی ہیں، جیسے بھی آپ چاہیں؟",
    },
}

# Deterministic interview used when the LLM is unavailable (fail open: the complaint must still be possible).
FALLBACK_QUESTIONS: list[tuple[str, dict[Lang, str]]] = [
    ("date_time", {
        "en": "Thank you for telling me. When did this happen? An approximate date is fine.",
        "roman_ur": "Batane ka shukriya. Yeh kab hua? Andazan tareekh bhi kaafi hai.",
        "ur": "بتانے کا شکریہ۔ یہ کب ہوا؟ اندازاً تاریخ بھی کافی ہے۔"}),
    ("city_area", {
        "en": "Which city or area did it happen in?",
        "roman_ur": "Yeh kis sheher ya ilaqay mein hua?",
        "ur": "یہ کس شہر یا علاقے میں ہوا؟"}),
    ("accused", {
        "en": "Who did this? Their role or relationship to you, and their name if you know it.",
        "roman_ur": "Yeh kis ne kiya? Un ka ohda ya aap se rishta, aur agar maloom ho to naam.",
        "ur": "یہ کس نے کیا؟ ان کا عہدہ یا آپ سے رشتہ، اور اگر معلوم ہو تو نام۔"}),
    ("witnesses", {
        "en": "Did anyone else see or hear what happened?",
        "roman_ur": "Kya kisi aur ne yeh dekha ya suna?",
        "ur": "کیا کسی اور نے یہ دیکھا یا سنا؟"}),
    ("evidence_available", {
        "en": "Do you have anything like messages, photos or recordings?",
        "roman_ur": "Kya aap ke paas messages, tasveerein ya recordings jaisa kuch hai?",
        "ur": "کیا آپ کے پاس پیغامات، تصاویر یا ریکارڈنگ جیسا کچھ ہے؟"}),
    ("prior_reports", {
        "en": "Have you reported this to anyone before, like HR, the institution or the authorities?",
        "roman_ur": "Kya aap ne pehle kisi ko is ki shikayat ki hai, jaise HR, idara ya hukaam?",
        "ur": "کیا آپ نے پہلے کسی کو اس کی شکایت کی ہے، جیسے ادارہ یا حکام؟"}),
    ("complainant_name", {
        "en": "For the authorities only (never public): what name should go on the complaint? You can say skip.",
        "roman_ur": "Sirf hukaam ke liye (kabhi public nahi): shikayat par kaun sa naam likha jaye? Aap skip keh sakti hain.",
        "ur": "صرف حکام کے لیے (کبھی عوامی نہیں): شکایت پر کون سا نام ہو؟ آپ چھوڑ سکتی ہیں۔"}),
    ("complainant_contact", {
        "en": "For the authorities only: a phone number or email where they can reach you?",
        "roman_ur": "Sirf hukaam ke liye: koi phone number ya email jis par woh aap se rabta kar saken?",
        "ur": "صرف حکام کے لیے: کوئی فون نمبر یا ای میل جس پر وہ رابطہ کر سکیں؟"}),
    ("complainant_address", {
        "en": "For the authorities only: your address? You can skip.",
        "roman_ur": "Sirf hukaam ke liye: aap ka pata? Aap skip kar sakti hain.",
        "ur": "صرف حکام کے لیے: آپ کا پتہ؟ آپ چھوڑ سکتی ہیں۔"}),
]
SKIP_WORDS = {"skip", "no", "none", "pass", "n/a", "na", "-", "nahi", "nhi", "pata nahi", "maloom nahi", "chhor dein",
              "chor dein", "rehne dein", "نہیں", "چھوڑیں", "چھوڑ دیں", "معلوم نہیں", "پتہ نہیں"}


_SENTENCE = re.compile(r"[^.!?؟۔\n]*(?:[.!?؟۔]+|\n+|$)")


def one_question(reply: str) -> str:
    """Keep one question per reply, as the interview promises: everything up to the first question, then any later
    sentences that are not questions (for example "this goes only to the authorities"). Extra questions are dropped;
    the agent asks them in a later turn. The model breaks the rule mostly in Urdu and Roman Urdu ("...? Aur ...?"),
    and a prompt instruction did not change that measurably, so the app enforces it."""
    parts = [p for p in _SENTENCE.findall(reply) if p]  # whitespace-only parts keep the line breaks
    asked, out = False, []
    for p in parts:
        is_question = "?" in p or "؟" in p
        if is_question and asked:
            continue
        asked |= is_question
        out.append(p)
    return "".join(out).strip() or reply
