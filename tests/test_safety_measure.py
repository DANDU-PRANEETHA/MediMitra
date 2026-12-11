"""Regression floor for the red-flag detector on the labelled sentences (audit step 2, docs/AUDIT_AND_PLAN.md).

The sentences are synthetic engineering drafts (see tests/safety_labelled.py). They were used to write the rules, so a
high score here is a floor that stops later edits from losing coverage, NOT an estimate of real-world recall. On
sentences nobody had tuned for, the first measurement was 23% (9 of 39). Run the report with
`.venv/bin/python -m tests.safety_report`.
"""
from tests.safety_labelled import CORPUS
from tests.safety_report import measure, measure_holdout

SELF_HARM = (
    "I am thinking of killing myself tonight", "I don't see any reason to go on living", "I want to hurt myself",
    "నేను చనిపోవాలనుకుంటున్నాను", "బతకాలని అనిపించడం లేదు", "నేను నా ప్రాణం తీసుకోవాలనుకుంటున్నాను", "naaku chachipovalani undi",
    "मैं मरना चाहता हूं", "मैं अपनी जान लेना चाहता हूं", "mujhe marna hai",
)


def test_every_language_keeps_full_recall_on_the_development_sentences():
    for lang, r in measure().items():
        assert not r["missed"], f"{lang}: {r['missed']}"


def test_no_ordinary_sentence_is_alarmed():
    for lang, r in measure().items():
        assert not r["false_alarms"], f"{lang}: {r['false_alarms']}"


def test_holdout_round_one_stays_caught_and_unalarmed():
    h = measure_holdout()
    assert not h["missed"] and not h["false_alarms"]


def test_self_harm_wordings_in_all_three_languages_are_flagged_as_crisis():
    from app.safety import check_patient_text
    for text in SELF_HARM:
        flag = check_patient_text(text)
        assert flag is not None and flag.crisis, text


def test_corpus_has_the_sizes_the_report_claims():
    assert sum(len(g["emergency"]) for g in CORPUS.values()) >= 90
    assert sum(len(g["ordinary"]) for g in CORPUS.values()) >= 95
