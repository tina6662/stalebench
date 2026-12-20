---
name: paper-audit
description: Audit paper/main.tex against the latest results — find numbers that are stale, mismatched or untagged, and wording ("outperforms", "near-perfect", "all") that the new numbers no longer support. Use after `make reproduce`, before submitting, or when asked whether the paper is up to date.
---

# Audit the paper against the results

The paper prints every result through `\sv{key}{value}`; `stalebench/run.py` registers each
key in `paper/.stalecheck/results.json` with its history. The stalecheck MCP tools
(`check_manuscript`, `fix_manuscript`, `trace_value`) can be used instead of the CLI.

1. `cd paper && ../.venv/bin/stalecheck check main.tex --scan -v`
2. For each `STALE` / `DIFF` finding on a tagged number: run
   `../.venv/bin/stalecheck fix main.tex` (dry run), show the diff, then `--write`.
3. For each `STALE?` (untagged number equal to an old value) and `tag?` finding: read the
   sentence. If it reports a result, wrap it in `\sv{key}{...}` with the right key
   (`../.venv/bin/stalecheck list` shows keys). If it is a citation or constant, leave it.
4. Read every sentence that interprets a number you just changed — the abstract,
   the contributions list, and the conclusion first. Check that comparatives and
   quantifiers ("higher", "all", "never", "near-perfect", "significantly") still hold
   for the new values, including their confidence intervals. Propose wording edits; do not
   silently change claims.
5. Re-run step 1 until it exits 0, then `make paper` to rebuild the PDF.

Report the fixes made and every wording change proposed, with old/new text.
