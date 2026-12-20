---
name: error-analysis
description: Explain where a StaleBench detector fails — group its misses and false alarms into patterns with examples and counts. Use when asked why a method misses things, to write the error-analysis paragraph, or after adding a new detector.
---

# Error analysis for a detector

1. `.venv/bin/python scripts/error_analysis.py <method> [--set short|long] --limit 60`
   (methods: find_exact, find_rounded, sc_scan, sc_scan_int, sc_tagged, llm, hybrid, union).
2. Group the misses and false alarms into a small number of patterns by what in the text
   caused them (e.g. "low-precision number equals another key's current value",
   "claim word on a borderline effect size", "dense line with 8+ numbers",
   "p-threshold form"). Count each pattern; every item must belong to exactly one pattern.
3. For LLM methods, open the cached response in
   `results/llm_cache/<method>/sonnet/<doc>.json` for 2-3 examples per pattern to see
   whether the model skipped the item or reported it on a wrong line / with wrong text
   (a scoring artefact, not a model error — report these separately).
4. Verify each pattern claim against the counts before writing it down.

Report a table (pattern, count, example doc:line) and a 3-5 sentence summary suitable
for the paper. Do not edit the paper unless asked.
