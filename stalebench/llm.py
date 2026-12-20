"""LLM detectors, run through the Claude Code CLI (`claude -p`), with an on-disk cache.

Responses are cached in results/llm_cache/<method>/<model>/<doc>.json together with the
exact prompt, so the paper's numbers regenerate offline; delete the cache to re-query.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import methods

SYSTEM = (
    "You are a meticulous research assistant who checks manuscripts for numbers that no "
    "longer match a re-run analysis. Answer with JSON only."
)

TASK = """A researcher re-ran their analysis. The manuscript below was written from the OLD
results and has not been updated yet.

## Results (old -> new)
{table}

## Manuscript (LaTeX, with line numbers)
{numbered}
{hint}
## Task
List every place in the manuscript whose text must change because of the re-analysis:
- numbers that report a result, in any form (rounded, percentages, APA style such as .41,
  numbers inside parentheses or tables, values computed from the results);
- words whose truth depends on the numbers (e.g. "significant", "strongly").
Do NOT list text that would still be printed the same way with the new results at the
precision used in the text. Do not list numbers that are not results of this analysis.

Return a JSON array only, one object per place, in this form:
[{{"line": 12, "text": "<the old number or word exactly as written>", "new": "<replacement>"}}]
Return [] if nothing needs to change."""

HINT = """
## Output of a deterministic checker (stalecheck --scan)
stalecheck matches decimal and percent numbers in the text against the old and new values
of each result, at the precision printed. It does not look at integers, at numbers computed
from results, or at wording, and it may flag a number that only coincidentally equals an
old value. Its candidates (line: text -> suggested new text):
{findings}
Verify these candidates and find anything it missed.
"""


CONVENTIONS = """
## Reporting conventions used in this manuscript
Significance: p < .05 is "statistically significant". Correlation strength (Cohen):
|r| < .3 "weakly", .3 <= |r| < .5 "moderately", |r| >= .5 "strongly".
"""


def _show(v):
    return str(v) if isinstance(v, int) else f"{v:.6g}" if abs(v) < 1e-3 else f"{v:.6f}"


def build_prompt(inst: dict, hint: bool, conventions: bool = False) -> str:
    rows = ["| key | meaning | old | new |", "|---|---|---|---|"]
    for k, desc in inst["key_descriptions"].items():
        rows.append(f"| {k} | {desc} | {_show(inst['old'][k])} | {_show(inst['new'][k])} |")
    numbered = "\n".join(f"L{i}: {line}" for i, line in enumerate(inst["manuscript"].splitlines(), 1))
    h = ""
    if hint:
        from stalecheck import checker

        fs = checker.check_text(inst["manuscript"], inst["registry"], "paper.tex", latex=True, scan=True)
        items = [f"- L{f.line}: {f.literal} -> {f.expected or '?'} ({', '.join(f.keys)})"
                 for f in fs if f.kind == checker.UNTAGGED_STALE]
        h = HINT.format(findings="\n".join(items) or "(none)")
    if conventions:
        h += CONVENTIONS
    return TASK.format(table="\n".join(rows), numbered=numbered, hint=h)


def parse(text: str) -> list[dict]:
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return []
    try:
        items = json.loads(m.group())
    except json.JSONDecodeError:
        return []
    out = []
    for it in items:
        if isinstance(it, dict) and "line" in it and "text" in it:
            try:
                out.append({"line": int(str(it["line"]).lstrip("L")), "text": str(it["text"])})
            except ValueError:
                pass
    return out


def call_claude(prompt: str, model: str, timeout: int = 600) -> dict:
    cmd = ["claude", "-p", "--model", model, "--output-format", "json", "--tools", "",
           "--no-session-persistence", "--system-prompt", SYSTEM]
    t0 = time.time()
    proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout,
                          cwd="/tmp")
    out = json.loads(proc.stdout)
    if out.get("is_error") or not re.search(r"\[.*\]", out.get("result", ""), re.S):
        # e.g. a usage-limit notice: never cache it as if it were the model's answer
        raise RuntimeError(f"no JSON answer from claude: {out.get('result', '')[:200]!r}")
    return {"result": out.get("result", ""), "usage": out.get("usage", {}),
            "cost_usd": out.get("total_cost_usd"), "seconds": round(time.time() - t0, 1),
            "model_usage": list(out.get("modelUsage", {}))}


def _path(cache_dir: Path, method: str, model: str, doc_id: str, rep: int) -> Path:
    sub = cache_dir / method / model
    return (sub if rep == 1 else sub / f"rep{rep}") / f"{doc_id}.json"


def run_one(inst: dict, method: str, model: str, cache_dir: Path, rep: int = 1) -> dict:
    """One model call per (document, method, replicate); replicates are independent samples."""
    path = _path(cache_dir, method, model, inst["id"], rep)
    prompt = build_prompt(inst, hint=(method == "hybrid"), conventions=(method == "llm_conv"))
    digest = hashlib.sha256(prompt.encode()).hexdigest()[:16]
    if path.exists():
        rec = json.loads(path.read_text())
        if rec["prompt_sha"] == digest:
            return rec
    for attempt in range(3):
        try:
            resp = call_claude(prompt, model)
            break
        except (subprocess.TimeoutExpired, json.JSONDecodeError):
            if attempt == 2:
                raise
    rec = {"id": inst["id"], "method": method, "model": model, "rep": rep, "prompt_sha": digest,
           "prompt": prompt, **resp}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, indent=1) + "\n")
    return rec


def run_all(docs: list[dict], method: str, model: str, cache_dir: Path, workers: int = 4,
            offline: bool = False, rep: int = 1) -> dict[str, list[dict]]:
    """Predictions per doc id. With offline=True, only the cache is used."""
    def job(inst):
        if offline:
            path = _path(cache_dir, method, model, inst["id"], rep)
            return inst["id"], parse(json.loads(path.read_text())["result"])
        return inst["id"], parse(run_one(inst, method, model, cache_dir, rep)["result"])

    with ThreadPoolExecutor(workers) as ex:
        return dict(ex.map(job, docs))


def cost_summary(docs: list[dict], method: str, model: str, cache_dir: Path) -> dict:
    recs = [json.loads(_path(cache_dir, method, model, d["id"], 1).read_text()) for d in docs]
    return {"seconds_mean": sum(r["seconds"] for r in recs) / len(recs),
            "cost_usd_total": sum(r["cost_usd"] or 0 for r in recs),
            "output_tokens_mean": sum(r["usage"].get("output_tokens", 0) for r in recs) / len(recs)}


__all__ = ["build_prompt", "parse", "run_all", "cost_summary", "methods"]
