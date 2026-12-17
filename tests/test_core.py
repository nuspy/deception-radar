"""Test di base del motore: parti pure, senza modelli né GPU."""
import numpy as np

from radar.fusion.scorer import Baseline, Scorer
from radar.text import claims as cl
from radar.text import language as lang
from radar.video import events as ev
from radar.video.face import BS
from radar.factcheck.checker import _norm
from radar import profiles


def test_claim_split_on_punctuation_pause_and_speaker():
    w = lambda t, s, e, spk=0: {"w": t, "s": s, "e": e, "spk": spk}
    words = [w("I", 0, .2), w("was", .2, .4), w("there.", .4, .7), w("Then", .8, 1), w("we", 1, 1.2), w("left", 1.2, 1.5),
             w("home", 3.0, 3.3), w("again", 3.3, 3.6), w("now", 3.6, 3.9), w("Who", 4.0, 4.2, 1), w("are", 4.2, 4.4, 1), w("you?", 4.4, 4.7, 1)]
    groups = cl.split(words)
    texts = [cl.text_of(g) for g in groups]
    assert texts == ["I was there.", "Then we left", "home again now", "Who are you?"]


def test_language_features_count_hedges_and_repeats():
    f = lang.features("I think I I probably did, honestly, something like that", "en")
    assert f["hedges_n"] >= 2 and f["boosters_n"] == 1 and f["corrections_n"] >= 1 and f["vague_n"] >= 1


def test_scorer_baseline_and_labels():
    sc = Scorer(thresholds=(0.55, 0.7))
    base = Baseline()
    rng = np.random.default_rng(0)
    for _ in range(12):
        base.add({"pitch_st": rng.normal(0, 0.5), "avert_frac": rng.uniform(0.05, 0.2), "blink_rate": rng.normal(18, 3),
                  "speech_rate": rng.normal(2.8, 0.2), "pause_ratio": rng.uniform(0.05, 0.15)})
    calm = sc.score({"pitch_st": 0.1, "avert_frac": 0.1, "blink_rate": 18, "speech_rate": 2.8, "pause_ratio": 0.1}, {"dur": 4}, base)
    tense = sc.score({"pitch_st": 4.0, "avert_frac": 0.9, "blink_rate": 70, "speech_rate": 1.2, "pause_ratio": 0.5,
                      "fillers": 0.2}, {"dur": 4, "avert_s": 3.6, "blinks": 5}, base)
    assert calm["label"] == "GENUINE" and calm["p"] < 0.3
    assert tense["label"] in ("LIE", "FABRICATED") and tense["p"] > 0.7
    # pause, esitazioni e sguardo distolto: profilo d'improvvisazione
    assert tense["profile"]["improv"] > 0
    rows = {r["id"]: r for r in tense["rows"]}
    assert rows["gaze"]["level"] == "lie" and rows["voice"]["value"] in ("LIE", "STILL LIE")


def test_words_do_not_count_in_the_index():
    sc = Scorer(thresholds=(0.55, 0.7))
    base = Baseline()
    for _ in range(6):
        base.add({"hedges": 0.0, "vague": 0.0, "pitch_st": 0.0})
    plain = sc.score({"pitch_st": 0.0}, {"dur": 3}, base)
    wordy = sc.score({"pitch_st": 0.0, "hedges": 0.4, "vague": 0.4, "llm_language": 1.0, "contradiction": 1.0},
                     {"dur": 3, "hedges_list": "x", "vague_list": "y"}, base)
    assert wordy["p"] == plain["p"] and wordy["S"] == plain["S"]
    rows = {r["id"]: r for r in wordy["rows"]}
    assert rows["language"]["info"] and rows["language"]["level"] == "note"
    assert all(c["w"] == 0 for c in wordy["contribs"] if c["row"] in ("language", "consistency"))


def test_personal_multiplier_changes_evidence():
    sc = Scorer(thresholds=(0.55, 0.7))
    base = Baseline()
    for v in (0.1, 0.12, 0.11, 0.09, 0.1):
        base.add({"avert_frac": v})
    a = sc.score({"avert_frac": 0.5}, {"dur": 3, "avert_s": 1.5}, base)["S"]
    sc.signal_mult = {"avert": 0.5}
    b = sc.score({"avert_frac": 0.5}, {"dur": 3, "avert_s": 1.5}, base)["S"]
    assert b < a


def test_blink_detection():
    t = np.arange(0, 6, 1 / 30)
    bs = np.zeros((len(t), 52), np.float32)
    for c in (1.0, 3.0, 4.5):
        m = (t > c) & (t < c + 0.15)
        bs[m, BS["eyeBlinkLeft"]] = bs[m, BS["eyeBlinkRight"]] = 0.8
    assert len(ev.detect_blinks(t, bs)) == 3


def test_micro_expression_detection_and_mouth_masking():
    t = np.arange(0, 6, 1 / 30)
    bs = np.zeros((len(t), 52), np.float32)
    m = (t > 2.0) & (t < 2.25)
    bs[m, BS["browDownLeft"]] = bs[m, BS["browDownRight"]] = 0.5
    k = (t > 4.0) & (t < 4.25)
    bs[k, BS["mouthPressLeft"]] = bs[k, BS["mouthPressRight"]] = 0.5
    found = ev.detect_micro(t, bs, speaking=np.zeros(len(t), bool))
    kinds = {e["kind"] for e in found}
    assert "brow lowerer" in kinds and "lip press" in kinds
    found2 = ev.detect_micro(t, bs, speaking=np.ones(len(t), bool))
    assert "lip press" not in {e["kind"] for e in found2}


def test_eye_squint_during_smile_is_not_micro():
    t = np.arange(0, 6, 1 / 30)
    bs = np.zeros((len(t), 52), np.float32)
    m = (t > 2.0) & (t < 2.25)
    bs[m, BS["eyeSquintLeft"]] = bs[m, BS["eyeSquintRight"]] = 0.5
    assert "eye squint" in {e["kind"] for e in ev.detect_micro(t, bs)}
    bs[(t > 1.5) & (t < 3.0), BS["mouthSmileLeft"]] = 0.6
    bs[(t > 1.5) & (t < 3.0), BS["mouthSmileRight"]] = 0.6
    assert "eye squint" not in {e["kind"] for e in ev.detect_micro(t, bs)}


def test_factcheck_confirmed_needs_independent_source():
    d = {"outcome": "confirmed", "sources": [{"title": "a", "url": "u", "alignment": "aligned"},
                                             {"title": "b", "url": "v", "alignment": "aligned"}]}
    assert _norm(d)["outcome"] == "only aligned sources"
    d["sources"][1]["alignment"] = "independent"
    assert _norm(d)["outcome"] == "confirmed"


def test_profile_labels_prefer_human_rating():
    assert profiles.label_of({"human": {"lie": 80, "truthful": 10}})[0] == "false"
    assert profiles.label_of({"human": {"truthful": 90}, "external_check": {"outcome": "contradicted"}})[0] == "true"
    # le notizie non fanno da etichetta
    assert profiles.label_of({"external_check": {"outcome": "contradicted"}}) == (None, "")
    assert profiles.label_of({"external_check": {"outcome": "confirmed", "sources": [{"alignment": "independent"}]}})[0] is None


def test_profile_auc():
    assert profiles._auc([3, 4, 5], [0, 1, 2]) == 1.0
    assert profiles._auc([1], [1]) == 0.5
