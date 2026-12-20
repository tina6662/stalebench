---
name: reproduce-results
description: Regenerate StaleBench data, metrics, figures and the paper's number registry, then report whether the paper still matches. Use when asked to rerun the experiments, regenerate figures, check reproducibility, or after changing any code in stalebench/.
---

# Reproduce the paper's results

Run from the repository root.

1. `make test` — stop and report if any test fails; do not continue to regenerate numbers
   from code that fails its tests.
2. `make reproduce` — offline, from `results/llm_cache/`. It rewrites
   `data/`, `results/metrics.json`, `paper/figures/*.pdf` and appends any changed number to
   `paper/.stalecheck/results.json`.
   - Use `make live` only if the user asked to re-query the model or a cache file is
     missing. It calls `claude -p` once per uncached document (about $0.03 each, short set;
     more for the long set) — say how many documents are uncached before running it.
3. `git diff --stat data/ results/ paper/figures/` — the generator and the offline path are
   deterministic, so after a pure re-run this must be empty except for timestamps. If data
   or metrics changed, say which numbers changed and why (which code edit caused it).
4. Run the `paper-audit` skill so the paper is checked against the new numbers.

Report: the printed results table, whether anything changed, and the audit outcome.
