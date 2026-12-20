"""Regenerate every number and figure in the paper.

    python -m stalebench.run              # uses cached LLM responses (offline, ~10 s)
    python -m stalebench.run --live       # re-queries the LLM for anything not cached

Writes results/metrics.json, paper/figures/*.pdf, and registers every number the paper
cites in paper/.stalecheck/results.json, so `stalecheck check paper/main.tex` can tell
whether the paper is out of date with respect to this run.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from stalecheck import checker, store

from . import evaluate, figures, generate, llm, methods

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "stalebench"
RESULTS = ROOT / "results"
CACHE = RESULTS / "llm_cache"
PAPER = ROOT / "paper"

N_DOCS, SEED, MODEL = 60, 0, "sonnet"
ORDER = ["find_exact", "find_rounded", "sc_scan", "sc_scan_int", "sc_tagged", "llm", "hybrid"]
LABELS = {
    "find_exact": "Find (exact)",
    "find_rounded": "Find (all roundings)",
    "sc_scan": "stalecheck scan",
    "sc_scan_int": "stalecheck scan +int",
    "sc_tagged": "stalecheck tagged",
    "llm": "LLM",
    "hybrid": "LLM + stalecheck",
    "union": "LLM $\\cup$ scan+int",
    "llm_conv": "LLM + conventions",
}


N_LONG = 30


def load_docs(long: bool = False) -> list[dict]:
    # Deterministic: the same seed always writes the same files.
    if long:
        return generate.generate(N_LONG, DATA.parent / "stalebench_long", SEED, long=True)
    return generate.generate(N_DOCS, DATA, SEED)


def predictions(docs: list[dict], live: bool) -> dict[str, dict[str, list[dict]]]:
    preds = {m: {d["id"]: fn(d) for d in docs} for m, fn in methods.DETERMINISTIC.items()}
    for m in ("llm", "hybrid"):
        preds[m] = llm.run_all(docs, m, MODEL, CACHE, offline=not live)
    preds["union"] = union(preds["sc_scan_int"], preds["llm"])
    return preds


def benchmark_stats(docs: list[dict]) -> dict:
    mentions = [m for d in docs for m in d["mentions"]]
    return {
        "docs": len(docs), "mentions": len(mentions),
        "words_mean": sum(len(d["manuscript"].split()) for d in docs) / len(docs),
        "stale": sum(m["stale"] for m in mentions),
        "not_stale": sum(not m["stale"] for m in mentions),
        "claims": sum(m["category"] == "claim" for m in mentions),
        "claims_stale": sum(m["category"] == "claim" and m["stale"] for m in mentions),
        "collisions": sum(m["category"] == "collision" for m in mentions),
        "fillers": sum(m["category"] == "filler" for m in mentions),
        "by_category": {c: [sum(m["category"] == c for m in mentions),
                            sum(m["category"] == c and m["stale"] for m in mentions)]
                        for c in generate.CATEGORIES},
    }


def masking_analysis(docs: list[dict], preds: dict) -> dict:
    """Why stalecheck scan misses decimal/percent mentions: is the old text equal to some
    key's CURRENT value (so the scan treats it as up to date)?"""
    masked = missed = 0
    for d in docs:
        fs = checker.check_text(d["manuscript"], d["registry"], "p.tex", latex=True, scan=True)
        current = {(f.line, evaluate.norm_number(f.literal)) for f in fs
                   if f.kind == checker.UNTAGGED_CURRENT}
        for m in d["mentions"]:
            if not m["stale"] or m["category"] not in ("full", "rounded", "apa", "percent"):
                continue
            if any(evaluate._matches(p, m) for p in preds["sc_scan"][d["id"]]):
                continue
            missed += 1
            masked += (m["line"], evaluate.norm_number(m["literal"])) in current
    return {"missed": missed, "masked": masked}


def claim_analysis(docs: list[dict], preds: dict) -> dict:
    """Recall on the two kinds of claim word: significance and correlation strength."""
    out = {}
    for m in sorted(preds.keys() & {"llm", "hybrid", "llm_conv"}):
        for kind, words in (("sig", {"significant"}), ("strength", {"weakly", "moderately", "strongly"})):
            stale = [(d, x) for d in docs for x in d["mentions"]
                     if x["category"] == "claim" and x["stale"] and x["literal"] in words]
            found = sum(any(evaluate._matches(p, x) for p in preds[m][d["id"]]) for d, x in stale)
            out[f"{m}.{kind}.total"], out[f"{m}.{kind}.found"] = len(stale), found
    return out


def threshold_analysis(docs: list[dict]) -> dict:
    """Tagged stalecheck on `p < .001`: how many such mentions it flags although unchanged."""
    total = flagged = 0
    for d in docs:
        fs = methods.sc_tagged(d)
        for m in d["mentions"]:
            if m["category"] == "p_threshold" and not m["stale"]:
                total += 1
                flagged += any(evaluate._matches(p, m) for p in fs)
    return {"unchanged_threshold_mentions": total, "flagged": flagged}


def union(a: dict, b: dict) -> dict:
    """Predictions of `a`, plus those of `b` that point at something `a` did not."""
    def key(p):
        return p["line"], evaluate.norm_number(p["text"]) or p["text"].lower()
    return {k: a[k] + [p for p in b[k] if key(p) not in {key(q) for q in a[k]}] for k in a}


def track_paper_numbers(metrics: dict) -> None:
    """Register the numbers the paper prints, for stalecheck to audit the paper itself."""
    path = PAPER / ".stalecheck" / "results.json"
    commit = store.git_commit(ROOT)

    def t(key, value):
        store.record(key, value, store=path, source="stalebench/run.py", commit=commit)

    for set_name, res in metrics["sets"].items():
        pre = "" if set_name == "short" else "long."
        b = res["benchmark"]
        for k in ("docs", "mentions", "words_mean", "stale", "not_stale", "claims",
                  "claims_stale", "collisions", "fillers"):
            t(f"{pre}bench.{k}", b[k])
        t(f"{pre}bench.stale_share", b["stale"] / b["mentions"])
        t(f"{pre}bench.keys", len(generate.KEY_DESCRIPTIONS))
        for c, (total, stale) in b["by_category"].items():
            if total:
                t(f"{pre}cat.{c}.total", total)
                t(f"{pre}cat.{c}.stale", stale)
        for m, a in res["methods"].items():
            for s in ("precision", "recall", "f1"):
                t(f"{pre}{m}.{s}", a[s])
                t(f"{pre}{m}.{s}_lo", a[f"{s}_ci"][0])
                t(f"{pre}{m}.{s}_hi", a[f"{s}_ci"][1])
            for c, r in a["recall_by_category"].items():
                t(f"{pre}{m}.recall.{c}", r)
            for k in ("tp", "fp", "fn", "docs_all_caught", "docs_clean"):
                t(f"{pre}{m}.{k}", a[k])
            for c, n in a["fp_by"].items():
                t(f"{pre}{m}.fp.{c}", n)
        for m, c in res["llm_cost"].items():
            t(f"{pre}{m}.seconds", c["seconds_mean"])
            t(f"{pre}{m}.cost_per_doc", c["cost_usd_total"] / b["docs"])
            t(f"{pre}{m}.output_tokens", c["output_tokens_mean"])
    for k, v in metrics["replicate"].items():
        for s in ("precision", "recall", "diff", "lo", "hi", "docs_clean", "fp", "fn"):
            if s in v:
                t(f"{k}.{s}", v[s])
        if "recall_ci" in v:
            t(f"{k}.recall_lo", v["recall_ci"][0])
            t(f"{k}.recall_hi", v["recall_ci"][1])
    for k, v in metrics["masking"].items():
        t(f"masking.{k}", v)
    for k, v in metrics["claims"].items():
        t(f"claims.{k}", v)
    for k, v in metrics["threshold"].items():
        t(f"threshold.{k}", v)
    for k, v in metrics["scenarios"].items():
        t(f"scenario.{k}", v)


def evaluate_set(docs: list[dict], live: bool) -> tuple[dict, dict, dict]:
    preds = predictions(docs, live)
    per_doc = {m: [evaluate.score_doc(d, preds[m][d["id"]]) for d in docs] for m in preds}
    res = {
        "benchmark": benchmark_stats(docs),
        "methods": {m: evaluate.aggregate(per_doc[m]) for m in per_doc},
        "llm_cost": {m: llm.cost_summary(docs, m, MODEL, CACHE) for m in ("llm", "hybrid")},
    }
    return res, preds, per_doc


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="query the LLM for uncached documents")
    args = ap.parse_args()

    docs, long_docs = load_docs(), load_docs(long=True)
    short, preds, per_doc = evaluate_set(docs, args.live)
    long_, _, long_per_doc = evaluate_set(long_docs, args.live)
    # A second, independent sample of both LLM conditions on the short set.
    rep2 = {}
    for m in ("llm", "hybrid"):
        pr = llm.run_all(docs, m, MODEL, CACHE, offline=not args.live, rep=2)
        rep2[m] = [evaluate.score_doc(d, pr[d["id"]]) for d in docs]
    replicate = {f"rep2_{m}": evaluate.aggregate(rep2[m]) for m in rep2}
    # Ablation: the same LLM prompt plus the reporting conventions for claim words.
    preds["llm_conv"] = llm.run_all(docs, "llm_conv", MODEL, CACHE, offline=not args.live)
    replicate["llm_conv"] = evaluate.aggregate(
        [evaluate.score_doc(d, preds["llm_conv"][d["id"]]) for d in docs])
    short["methods"]["llm_conv"] = replicate["llm_conv"]
    replicate["hybrid_minus_llm_rep1"] = evaluate.paired_recall_diff(per_doc["llm"], per_doc["hybrid"])
    replicate["hybrid_minus_llm_rep2"] = evaluate.paired_recall_diff(rep2["llm"], rep2["hybrid"])
    # The long documents are the first N_LONG studies with prior-work filler added: paired.
    for m in ("llm", "hybrid", "sc_scan", "sc_tagged"):
        replicate[f"long_minus_short_{m}"] = evaluate.paired_recall_diff(
            per_doc[m][:N_LONG], long_per_doc[m])
    replicate["llm_minus_scanint"] = evaluate.paired_recall_diff(per_doc["sc_scan_int"], per_doc["llm"])
    metrics = {
        "sets": {"short": short, "long": long_},
        "replicate": replicate,
        "scenarios": dict(Counter(d["scenario"] for d in docs)),
        "masking": masking_analysis(docs, preds),
        "threshold": threshold_analysis(docs),
        "claims": claim_analysis(docs, preds),
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "metrics.json").write_text(json.dumps(metrics, indent=1, sort_keys=True) + "\n")
    (RESULTS / "per_doc.json").write_text(
        json.dumps({"short": per_doc, "long": long_per_doc}, indent=1, sort_keys=True) + "\n")
    order = ORDER + ["union"]
    figures.make_all(short, order + ["llm_conv"], LABELS, PAPER / "figures")
    track_paper_numbers(metrics)

    print(f"{'method':22s} {'P':>6s} {'R':>6s} {'F1':>6s}   long: {'P':>6s} {'R':>6s}")
    for m in order:
        a, b = short["methods"][m], long_["methods"][m]
        print(f"{LABELS[m]:22s} {a['precision']:6.3f} {a['recall']:6.3f} {a['f1']:6.3f}"
              f"         {b['precision']:6.3f} {b['recall']:6.3f}")


if __name__ == "__main__":
    main()
