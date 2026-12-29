from awaazbench.metrics import S, evaluate

TEXT = "Imran Sheikh called from 0300-1234567 near Liberty Market."
NAME, PHONE, LOC = S(0, 12, "PERSON"), S(25, 37, "PHONE"), S(43, 57, "LOCATION")


def test_perfect_prediction():
    m = evaluate([(TEXT, [NAME, PHONE, LOC], [NAME, PHONE, LOC])])
    assert m["strict"]["f1"] == 1.0 and m["privacy"]["leak_rate"] == 0.0 and m["privacy"]["docs_fully_protected"] == 1.0


def test_wrong_label_is_strict_error_but_still_protected():
    m = evaluate([(TEXT, [NAME], [S(0, 12, "ORG")])])
    assert m["strict"]["f1"] == 0.0
    assert m["privacy"]["recall"] == 1.0


def test_partial_cover_threshold():
    # covering only "Imran" (5 of 11 non-space chars) is a leak; covering "Imran Sheik" is protected
    assert evaluate([(TEXT, [NAME], [S(0, 5, "PERSON")])])["privacy"]["leak_rate"] == 1.0
    assert evaluate([(TEXT, [NAME], [S(0, 11, "PERSON")])])["privacy"]["leak_rate"] == 0.0


def test_missed_entity_and_false_positive():
    m = evaluate([(TEXT, [NAME, PHONE], [NAME, S(13, 19, "PERSON")])])
    assert m["strict"]["precision"] == 0.5 and m["strict"]["recall"] == 0.5
    assert m["privacy"]["recall"] == 0.5 and m["privacy"]["docs_fully_protected"] == 0.0
