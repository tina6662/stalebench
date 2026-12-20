import re

import pytest

from stalebench import evaluate, llm, methods
from stalebench.generate import fmt, fmt_p, make_instance


@pytest.mark.parametrize("value,dec,kw,out", [
    (0.8465, 3, {}, "0.847"),          # half-up, unlike Python's round()
    (0.705, 2, {"bare": True}, ".71"),
    (-0.15, 2, {"bare": True}, "-.15"),
    (0.4049, 1, {"scale": 100}, "40.5"),
    (-0.0004, 2, {}, "0.00"),          # no "-0.00"
])
def test_fmt(value, dec, kw, out):
    assert fmt(value, dec, **kw) == out


def test_fmt_p():
    assert fmt_p(0.0004) == ("<", ".001")
    assert fmt_p(0.0123) == ("=", ".012")


def test_instance_is_deterministic():
    assert make_instance(3) == make_instance(3)


@pytest.mark.parametrize("seed", range(12))
def test_ground_truth_consistent(seed):
    inst = make_instance(seed)
    lines = inst["manuscript"].splitlines()
    for m in inst["mentions"]:
        assert m["literal"] in lines[m["line"] - 1]          # the mention is really on that line
        if m["category"] in ("claim", "p_threshold"):
            continue  # literal is the word / number only; new_literal may add words or "="
        assert m["stale"] == (m["literal"] != m["new_literal"] and m["category"] != "collision")


def test_changed_value_same_text_is_not_stale():
    found = False
    for seed in range(30):
        for m in make_instance(seed)["mentions"]:
            if (m["category"] not in ("claim", "p_threshold") and m["old_value"] is not None
                    and m["old_value"] != m["new_value"] and not m["stale"]):
                found = True
                assert m["literal"] == m["new_literal"]
    assert found, "benchmark should contain values that changed but print the same"


def test_tagged_text_strips_back_to_manuscript():
    inst = make_instance(5)
    stripped = re.sub(r"\\sv\{[^}]*\}\{([^}]*)\}", r"\1", inst["manuscript_tagged"])
    assert stripped == inst["manuscript"]


def test_tagged_stalecheck_finds_all_tracked_non_threshold_stale():
    inst = make_instance(7)
    preds = methods.sc_tagged(inst)
    for m in inst["mentions"]:
        if m["stale"] and m["tracked"]:
            assert any(evaluate._matches(p, m) for p in preds), m


def test_matching_rules():
    m = {"line": 3, "literal": ".70", "category": "apa", "stale": True,
         "old_value": 0.7, "new_value": 0.69}
    assert evaluate._matches({"line": 3, "text": "0.70"}, m)
    assert evaluate._matches({"line": 3, "text": "r = .70"}, m)
    assert not evaluate._matches({"line": 4, "text": ".70"}, m)
    c = {"line": 2, "literal": "significant", "category": "claim", "stale": True,
         "old_value": 0.01, "new_value": 0.2}
    assert evaluate._matches({"line": 2, "text": "statistically significant"}, c)


def test_score_is_one_to_one():
    inst = {"mentions": [{"line": 1, "literal": "12.0", "category": "full", "stale": True,
                          "old_value": 12.0, "new_value": 13.0}]}
    s = evaluate.score_doc(inst, [{"line": 1, "text": "12.0"}, {"line": 1, "text": "12.0"}])
    assert (s["tp"], s["fp"], s["fn"]) == (1, 1, 0)


def test_find_respects_number_boundaries():
    hits = methods._find("a 70.5 b 170 c 70 d .70", "70")
    assert [h["_pos"] for h in hits] == [15]


def test_llm_parse():
    assert llm.parse('Sure:\n[{"line": "L4", "text": ".25", "new": ".34"}]') == [{"line": 4, "text": ".25"}]
    assert llm.parse("no json here") == []


def test_prompt_contains_old_and_new():
    inst = make_instance(1)
    p = llm.build_prompt(inst, hint=True)
    assert "stalecheck" in p and "L1: " in p and "| n |" in p


def test_prediction_quoting_context_is_credited():
    ms = [{"line": 5, "literal": "118", "category": "integer", "stale": False,
           "old_value": 118, "new_value": 118},
          {"line": 5, "literal": "4.00", "category": "full", "stale": True,
           "old_value": 4.0, "new_value": 4.2}]
    s = evaluate.score_doc({"mentions": ms}, [{"line": 5, "text": "t(118) = 4.00"}])
    assert (s["tp"], s["fp"], s["fn"]) == (1, 0, 0)


def test_prediction_quoting_two_stale_numbers_credits_both():
    ms = [{"line": 2, "literal": lit, "category": "full", "stale": True,
           "old_value": 0.0, "new_value": 1.0} for lit in ("0.23", "0.69")]
    s = evaluate.score_doc({"mentions": ms}, [{"line": 2, "text": "[0.23, 0.69]"}])
    assert (s["tp"], s["fp"], s["fn"]) == (2, 0, 0)
