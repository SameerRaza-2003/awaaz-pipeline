"""Reporting in English, Roman Urdu or Urdu: Awaaz follows the survivor's language, also without the LLM."""

from app import language, sessions
from app.agents import runner as runner_mod
from app.agents.runner import AgentFailed
from app.workflows import report

from .helpers import Scripts


def test_language_is_detected_from_what_she_writes():
    cases = {
        "My manager keeps sending me messages at night": "en",
        "Mera boss mujhe raat ko ghalat messages bhejta hai": "roman_ur",
        "Pichle mahine": "roman_ur",
        "haan": "roman_ur",
        "میرے دفتر میں ایک ساتھی مجھے تنگ کرتا ہے": "ur",
        "Lahore": None,  # too short to tell: the conversation keeps its language
        "skip": None,
        "0300 1234567": None,
    }
    assert {t: language.detect(t) for t in cases} == cases


def test_every_fixed_message_exists_in_all_three_languages():
    for _, texts in language.FALLBACK_QUESTIONS:
        assert set(texts) == {"en", "roman_ur", "ur"} and all(texts.values())
    for texts in language.MESSAGES.values():
        assert set(texts) == {"en", "roman_ur", "ur"}
    assert "Roman Urdu" in language.GREETING and "اردو" in language.GREETING


async def _start():
    sid = (await sessions.create_session()).id
    await report.start(sid, True)
    return sid


async def test_fallback_interview_follows_urdu_and_roman_urdu():
    Scripts().install()  # no scripts: the Intake Agent fails, so the fixed interview runs
    sid = await _start()
    r = await report.message(sid, "دفتر میں میرا منیجر مجھے تنگ کرتا ہے")
    assert r["reply"] == language.FALLBACK_QUESTIONS[0][1]["ur"]
    r = await report.message(sid, "پچھلے مہینے")
    assert r["reply"] == language.FALLBACK_QUESTIONS[1][1]["ur"]
    r = await report.message(sid, "Lahore")  # a bare city name keeps the conversation in Urdu
    assert r["reply"] == language.FALLBACK_QUESTIONS[2][1]["ur"]

    sid = await _start()
    r = await report.message(sid, "Mera boss office mein mujhe ghalat baatein karta hai")
    assert r["reply"] == language.FALLBACK_QUESTIONS[0][1]["roman_ur"]
    r = await report.message(sid, "My manager at the factory, I do not know his full name")  # she switches to English
    assert r["reply"] == language.FALLBACK_QUESTIONS[1][1]["en"]


async def test_urdu_skip_words_skip_a_question():
    Scripts().install()
    sid = await _start()
    await report.message(sid, "بازار میں ایک آدمی نے میرا پیچھا کیا")
    await report.message(sid, "پتہ نہیں")  # date: skipped
    state = await sessions.load_state(sid)
    assert not state["slots"].get("date_time") and state["lang"] == "ur"


async def test_the_agent_is_told_her_language(monkeypatch):
    seen = []

    async def capture(spec, *, session_id, messages, state):
        seen.append(messages[-1].content)
        raise AgentFailed("captured")

    monkeypatch.setattr(runner_mod.runner, "run", capture)
    monkeypatch.setattr(report.runner, "run", capture)
    sid = await _start()
    await report.message(sid, "یونیورسٹی میں ایک سینئر میرا پیچھا کرتا ہے")
    assert "her language is Urdu script" in seen[-1]
    sid = await _start()
    await report.message(sid, "University mein ek senior mujhe stalk karta hai")
    assert "her language is Roman Urdu" in seen[-1]


def test_one_question_guard_keeps_the_first_question_and_later_statements():
    q = language.one_question
    assert q("Samajh gayi. Kya aap manager ka naam bata sakti hain? Aur aap kis company mein kaam karti hain?") == \
        "Samajh gayi. Kya aap manager ka naam bata sakti hain?"
    # a later statement (the privacy promise) is kept; only the extra question goes
    assert q("Aapka contact number kya hai? Yeh sirf authorities tak jayega. Aap bata sakti hain?") == \
        "Aapka contact number kya hai? Yeh sirf authorities tak jayega."
    assert q("شکریہ۔\n\nکیا آپ اس شخص کے بارے میں بتا سکتی ہیں؟ اس کی کوئی پہچان ہے؟") == "شکریہ۔\n\nکیا آپ اس شخص کے بارے میں بتا سکتی ہیں؟"
    for fine in ("When did this happen? An approximate date is fine.", "I am preparing two drafts for you now."):
        assert q(fine) == fine
