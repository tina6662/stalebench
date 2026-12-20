"""Stale-number detectors compared in the paper.

Every detector takes a benchmark instance and returns predictions
[{"line": int, "text": str}], where `text` is the stale number or word as it appears
in the old manuscript.

  find_exact      Ctrl-F the old values as the analysis script printed them
  find_rounded    Ctrl-F every plausible rendering of every changed old value
  sc_scan         stalecheck --scan on the untagged manuscript (decimals and percents only)
  sc_scan_int     same, but integers are scanned too (ablation)
  sc_tagged       stalecheck on a fully tagged manuscript (needs author effort; reference)
  llm             an LLM reads the manuscript and the old/new results
  hybrid          the LLM additionally sees stalecheck's scan output
"""

from __future__ import annotations

import re
from unittest import mock

from stalecheck import checker, manuscript

NUM_BOUNDARY = r"(?<![\d.]){}(?!\.?\d)"


def _find(text: str, needle: str) -> list[dict]:
    out = []
    for ln, line in enumerate(text.splitlines(), 1):
        for m in re.finditer(NUM_BOUNDARY.format(re.escape(needle)), line):
            out.append({"line": ln, "text": needle, "_pos": m.start()})
    return out


def _changed(inst: dict) -> list[str]:
    return [k for k in inst["old"] if inst["old"][k] != inst["new"][k]]


def find_exact(inst: dict) -> list[dict]:
    """The old value exactly as the analysis printed it: 3 decimals, or an integer."""
    preds = []
    for k in _changed(inst):
        v = inst["old"][k]
        preds += _find(inst["manuscript"], str(v) if isinstance(v, int) else f"{v:.3f}")
    return _dedupe(preds)


def find_rounded(inst: dict) -> list[dict]:
    """Every rendering a diligent author would try: 0-3 decimals, bare, percent, integer.

    It cannot tell whether the NEW value would print the same, so it flags every hit.
    """
    from .generate import fmt

    preds = []
    for k in _changed(inst):
        v = inst["old"][k]
        if isinstance(v, int):
            needles = {str(v)}
        else:
            needles = set()
            for dec in (1, 2, 3):
                needles |= {fmt(v, dec), fmt(v, dec, bare=True)}
            if abs(v) <= 1:
                needles |= {fmt(v, dec, scale=100) for dec in (0, 1)}
        for nd in needles:
            if re.fullmatch(r"-?\.?0*", nd.replace(".", "")) or nd in {"0", "1"}:
                continue  # "0.0" / "0" would match everything
            preds += _find(inst["manuscript"], nd)
    return _dedupe(preds)


def _sc_preds(findings, kinds) -> list[dict]:
    return [{"line": f.line, "text": f.literal} for f in findings if f.kind in kinds]


def sc_scan(inst: dict) -> list[dict]:
    fs = checker.check_text(inst["manuscript"], inst["registry"], "paper.tex", latex=True, scan=True)
    return _sc_preds(fs, {checker.UNTAGGED_STALE})


# Same as stalecheck's CANDIDATE pattern, but integers qualify as candidates too.
CANDIDATE_WITH_INT = re.compile(
    r"(?<![\w.\\])[-−]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s*\\?%)?|\.\d+(?:\s*\\?%)?)(?![\w.]*\d)"
)


def sc_scan_int(inst: dict) -> list[dict]:
    with mock.patch.object(manuscript, "CANDIDATE", CANDIDATE_WITH_INT):
        return sc_scan(inst)


def sc_tagged(inst: dict) -> list[dict]:
    fs = checker.check_text(inst["manuscript_tagged"], inst["registry"], "paper.tex", latex=True)
    return _sc_preds(fs, {checker.STALE, checker.MISMATCH})


def _dedupe(preds: list[dict]) -> list[dict]:
    """One prediction per text position, even if several needles or keys hit it."""
    seen, out = set(), []
    for p in preds:
        k = (p["line"], p.pop("_pos"))
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out


DETERMINISTIC = {
    "find_exact": find_exact,
    "find_rounded": find_rounded,
    "sc_scan": sc_scan,
    "sc_scan_int": sc_scan_int,
    "sc_tagged": sc_tagged,
}
