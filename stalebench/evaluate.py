"""Score predictions against StaleBench ground truth.

A prediction matches a mention when it is on the same line and names the same thing:
the same numeric value as written (".70", "0.70" and "70\\%" are all the number in
the text; we compare the parsed decimal, so a detector is not punished for quoting the
number with or without its percent sign) or, for claims, contains the claimed word.
Matching is one-to-one, so two predictions cannot both claim the same mention.
"""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal, InvalidOperation

import numpy as np

NUM_RE = re.compile(r"[-−]?(?:\d{1,3}(?:,\d{3})+|\d+)?\.?\d+")


def norm_number(text: str) -> Decimal | None:
    m = NUM_RE.search(text)
    if not m:
        return None
    try:
        return Decimal(m.group().replace(",", "").replace("−", "-"))
    except InvalidOperation:
        return None


def numbers(text: str) -> list[Decimal]:
    out = []
    for tok in NUM_RE.findall(text):
        try:
            out.append(Decimal(tok.replace(",", "").replace("\u2212", "-")))
        except InvalidOperation:
            pass
    return out


def _matches(pred: dict, mention: dict) -> bool:
    """Does the prediction point at this mention? Any number quoted in the prediction counts,
    so "t(118) = 4.00" points at both the 118 and the 4.00 on that line."""
    if pred["line"] != mention["line"]:
        return False
    if mention["category"] == "claim":
        return mention["literal"].lower() in pred["text"].lower()
    mv = norm_number(mention["literal"])
    return mv is not None and mv in numbers(pred["text"])


def score_doc(inst: dict, preds: list[dict]) -> dict:
    """TP/FP/FN for one document.

    A prediction is credited with every not-yet-matched stale mention on its line whose number
    it quotes (each quoted number at most once). It is a false alarm only if it points at no
    stale mention; the false alarm is then attributed to the first non-stale mention it hits.
    """
    mentions = inst["mentions"]
    used = [False] * len(mentions)
    tp, fp_cats = 0, Counter()
    for p in preds:
        nums = numbers(p["text"])
        hits = []
        for i, m in enumerate(mentions):
            if used[i] or not m["stale"] or not _matches(p, m):
                continue
            if m["category"] != "claim":
                v = norm_number(m["literal"])
                if v not in nums:
                    continue
                nums.remove(v)  # one quoted number credits one mention
            hits.append(i)
            if m["category"] == "claim" or not nums:
                break
        if hits:
            for i in hits:
                used[i] = True
            tp += len(hits)
            continue
        other = next((i for i, m in enumerate(mentions)
                      if not used[i] and not m["stale"] and _matches(p, m)), None)
        if other is None:
            fp_cats["no_mention"] += 1
            continue
        used[other] = True
        m = mentions[other]
        if m["category"] in ("collision", "filler"):
            fp_cats[m["category"]] += 1
        elif m["category"] == "p_threshold":
            fp_cats["p_threshold"] += 1
        elif m["old_value"] is not None and m["old_value"] != m["new_value"]:
            fp_cats["changed_same_text"] += 1  # value moved but still prints the same
        else:
            fp_cats["unchanged"] += 1
    found = Counter(mentions[i]["category"] for i in range(len(mentions))
                    if used[i] and mentions[i]["stale"])
    total = Counter(m["category"] for m in mentions if m["stale"])
    fp = sum(fp_cats.values())
    return {"tp": tp, "fp": fp, "fn": sum(total.values()) - tp,
            "fp_by": dict(fp_cats), "found_by": dict(found), "stale_by": dict(total)}


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def aggregate(per_doc: list[dict], n_boot: int = 2000, seed: int = 0) -> dict:
    """Micro-averaged P/R/F1 with document-level bootstrap 95% CIs."""
    arr = np.array([[d["tp"], d["fp"], d["fn"]] for d in per_doc])
    p, r, f = prf(*arr.sum(0))
    rng = np.random.default_rng(seed)
    boots = np.array([prf(*arr[rng.integers(0, len(arr), len(arr))].sum(0)) for _ in range(n_boot)])
    lo, hi = np.percentile(boots, [2.5, 97.5], axis=0)
    found, stale, fps = Counter(), Counter(), Counter()
    for d in per_doc:
        found.update(d["found_by"]), stale.update(d["stale_by"]), fps.update(d["fp_by"])
    return {
        "tp": int(arr[:, 0].sum()), "fp": int(arr[:, 1].sum()), "fn": int(arr[:, 2].sum()),
        "precision": p, "recall": r, "f1": f,
        "precision_ci": [lo[0], hi[0]], "recall_ci": [lo[1], hi[1]], "f1_ci": [lo[2], hi[2]],
        "recall_by_category": {c: found[c] / stale[c] for c in sorted(stale)},
        "stale_by_category": dict(stale),
        "fp_by": dict(fps),
        "docs_all_caught": int(sum(d["fn"] == 0 for d in per_doc)),
        "docs_clean": int(sum(d["fn"] == 0 and d["fp"] == 0 for d in per_doc)),
    }


def paired_recall_diff(a: list[dict], b: list[dict], n_boot: int = 2000, seed: int = 0) -> dict:
    """Recall(b) - recall(a) on the same documents, with a paired document bootstrap CI."""
    A = np.array([[d["tp"], d["tp"] + d["fn"]] for d in a])
    B = np.array([[d["tp"], d["tp"] + d["fn"]] for d in b])

    def diff(idx):
        return B[idx, 0].sum() / B[idx, 1].sum() - A[idx, 0].sum() / A[idx, 1].sum()

    rng = np.random.default_rng(seed)
    n = len(A)
    boots = [diff(rng.integers(0, n, n)) for _ in range(n_boot)]
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"diff": float(diff(np.arange(n))), "lo": float(lo), "hi": float(hi)}
