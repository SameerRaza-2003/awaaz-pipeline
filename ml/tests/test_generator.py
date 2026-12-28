import pytest

from awaazbench import markup, validate
from awaazbench.pools import CITIES, FEMALE, MALE, _is_test
from awaazbench.scenarios import sample
from awaazbench.schema import Span


def test_parse_offsets_and_render_roundtrip():
    marked = "Mera boss [[PERSON|Imran Sheikh]] ne [[PHONE|0300-1234567]] se call ki."
    text, spans = markup.parse(marked)
    assert text == "Mera boss Imran Sheikh ne 0300-1234567 se call ki."
    assert [(text[s.start:s.end], s.label) for s in spans] == [("Imran Sheikh", "PERSON"), ("0300-1234567", "PHONE")]
    assert markup.render(text, spans) == marked


@pytest.mark.parametrize("bad", ["[[NAME|x]]", "[[PERSON|]]", "[[PERSON|a [[ORG|b]]]]", "text [[PERSON|open"])
def test_parse_rejects_bad_markup(bad):
    with pytest.raises(markup.MarkupError):
        markup.parse(bad)


def test_propagate_tags_repeat_and_first_name_mentions():
    text = "Imran Sheikh called me. Later Imran came to the office again."
    spans = [Span(0, 12, "PERSON", "Imran Sheikh")]
    out = validate.propagate(text, spans)
    assert [(s.text, s.label) for s in out] == [("Imran Sheikh", "PERSON"), ("Imran", "PERSON")]


def test_untagged_phone_is_caught():
    text = "He sent messages from 0333 1234567 every night."
    assert validate.check_untagged(text, []).startswith("untagged PHONE")
    assert validate.check_untagged(text, [Span(22, 34, "PHONE", "0333 1234567")]) is None


def test_summary_leak_checks():
    spans = [Span(0, 12, "PERSON", "Imran Sheikh"), Span(20, 35, "ORG", "Zarnab Textiles")]
    ok = ("A woman in Lahore reports that a senior colleague at a textile company repeatedly sent her "
          "unwanted messages and touched her without consent at work over several weeks this year.")
    assert validate.check_summary(ok, spans, []) is None
    assert "leaks" in validate.check_summary(ok + " The man, Imran, denied it.", spans, [])
    assert "leaks" in validate.check_summary(ok + " It happened at Zarnab.", spans, [])


def test_leaks_lists_every_surviving_identifier():
    spans = [Span(0, 12, "PERSON", "Imran Sheikh"), Span(20, 32, "PHONE", "0300-1234567"),
             Span(40, 55, "ORG", "Zarnab Textiles")]
    clean = "A woman in Lahore says a senior colleague at a textile company harassed her."
    assert validate.leaks(clean, spans) == []
    leaky = "Imran harassed her and called from 03001234567 at Zarnab."
    assert {lab for lab, _ in validate.leaks(leaky, spans)} == {"PERSON", "PHONE", "ORG"}
    # a name written in Urdu script in the narrative still counts if its Latin original appears
    urdu = [Span(0, 9, "PERSON", "عمران شیخ")]
    assert validate.leaks("The man, Imran, followed her.", urdu, [("PERSON", "Imran Sheikh")]) == [("PERSON", "Imran Sheikh")]


def test_language_checks():
    assert validate.check_language("Mujhe office mein mera manager tang kar raha hai aur wo nahi rukta", "roman_ur") is None
    assert validate.check_language("My manager has been harassing me at the office and he does not stop", "en") is None
    assert validate.check_language("میرا مینیجر مجھے دفتر میں تنگ کرتا ہے", "ur") is None
    assert validate.check_language("My manager has been harassing me at the office", "ur") is not None


def test_test_split_names_come_only_from_the_test_side():
    first_names = set(FEMALE) | set(MALE)
    for split, want_test in (("test", True), ("adversarial", True), ("train", False)):
        for i in range(80):
            for label, value in sample(split, i).entities:
                if label == "PERSON":
                    first = value.split()[0]
                    assert first in first_names and _is_test(first) == want_test, (split, value)


def test_scenarios_are_deterministic_and_cities_known():
    assert sample("train", 7) == sample("train", 7)
    assert sample("train", 7) != sample("train", 8)
    assert all(sample("train", i).city in CITIES for i in range(30))
