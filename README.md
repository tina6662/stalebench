# StaleBench

**After a re-analysis, which tool finds the numbers in your paper that are now wrong?**

This repository contains the benchmark, detectors, cached model outputs, and paper for
*Stale Numbers After Re-analysis: Rule-Based Tagging, LLM Review, or Both?* (HW3 mini-thesis).
It extends [stalecheck](https://github.com/tina6662/stalecheck) (HW2).

| | |
|---|---|
| Paper | [`paper/main.pdf`](paper/main.pdf) (source: `paper/main.tex`) |
| Main result | `results/metrics.json` → Table 2 of the paper |
| AI usage reflection | [`AI_USAGE.md`](AI_USAGE.md) |
| Video (5 min) | https://youtu.be/oN8j4dhy8AA |
| Agent skills (bonus) | [`.claude/skills/`](.claude/skills) |

## Reproduce everything (≈1 minute, offline)

Requirements: Python ≥ 3.10, `git`, and [tectonic](https://tectonic-typesetting.github.io)
for the PDF (`brew install tectonic`).

```sh
make env        # .venv with pinned dependencies (stalecheck @ bfa8af3 from GitHub)
make all        # tests → regenerate data/metrics/figures → audit paper numbers → compile PDF
```

`make all` runs these steps, which can also be run one by one:

| Command | What it does |
|---|---|
| `make test` | 27 unit tests (rendering, ground truth, matching, detectors, prompt parsing) |
| `make reproduce` | `python -m stalebench.run`: regenerates `data/` (seed 0), runs all detectors, reads LLM answers from `results/llm_cache/`, writes `results/metrics.json`, `results/per_doc.json`, `paper/figures/*.pdf`, and registers every number the paper prints in `paper/.stalecheck/results.json` |
| `make audit` | `stalecheck check paper/main.tex --scan`: fails if any number in the paper differs from the latest results |
| `make paper` | compiles `paper/main.pdf` |
| `make live` | same as `reproduce`, but calls the model for any document missing from the cache |

**Randomness.** The benchmark generator is seeded (`SEED = 0` in `stalebench/run.py`;
document *i* uses seed *i*, its long variant uses seed *i* + 1,000,000). Bootstrap CIs use
seed 0 and 2,000 resamples. LLM sampling is not seedable through the CLI; that is why the
exact responses are committed (`results/llm_cache/<method>/sonnet/[rep2/]<doc>.json`, each
with its prompt and a prompt hash) and why we ran a second, independent replicate.

**Re-querying the model** (`make clean-llm && make live`) needs the
[Claude Code CLI](https://docs.claude.com/en/docs/claude-code) logged in. It makes 360 calls
(60 short × 2 methods × 2 replicates + 60 for the conventions ablation + 30 long × 2 methods), about 40 minutes with
4 parallel workers. Results will differ slightly from the paper because sampling is not
deterministic.

## Layout

```
stalebench/
  generate.py   simulated studies, re-analysis scenarios, manuscript templates, ground truth
  methods.py    deterministic detectors (Ctrl-F ×2, stalecheck scan/scan+int/tagged)
  llm.py        LLM and LLM+stalecheck detectors via `claude -p`, with on-disk cache
  evaluate.py   matching, precision/recall, document bootstrap, paired differences
  figures.py    the two paper figures
  run.py        the single entry point that regenerates every result
data/stalebench/        60 short manuscripts (.tex) + ground truth (.json)
data/stalebench_long/   30 long variants of the first 30 studies
results/                metrics.json, per_doc.json, llm_cache/
paper/                  main.tex, refs.bib, arxiv.sty, figures/, .stalecheck/ (number registry)
scripts/                error_analysis.py, check_citations.py, fill_placeholders.py
.claude/skills/         reproduce-results, paper-audit, citation-check, error-analysis
```

## How a StaleBench instance is built

1. Simulate a two-group study with a continuous predictor (one of four domains).
2. Analyse it, apply one re-analysis (*exclude* careless responders, fix a unit *bug*, or
   *add* participants), and analyse again: 16 tracked values, old and new.
3. Write a LaTeX manuscript from the **old** values, printing each value in the forms papers
   use: full precision, rounded, APA bare decimal, percent, integer, `p < .001`, plus a
   hand-derived mean difference and claim words ("significant", "strongly").
4. Label each mention **stale** iff the new value, printed in that mention's own format,
   differs from the text. A value that changed but still rounds the same is *not* stale.

Inspect one: `data/stalebench/doc000.tex` and the `mentions` list in `doc000.json`.

## Adding a detector

Write `fn(instance) -> [{"line": int, "text": str}]`, add it to `methods.DETERMINISTIC`
(or follow `llm.py` for model-based ones) and to `ORDER` in `run.py`, then `make reproduce`.
The `error-analysis` skill explains where it fails.

## Agent skills (bonus)

The pipeline is packaged as Claude Code skills in `.claude/skills/`; open the repo in
Claude Code and ask, e.g., "reproduce the results" or "audit the paper".

| Skill | What the agent does |
|---|---|
| `reproduce-results` | test → regenerate → check that a pure re-run changes nothing → run `paper-audit` |
| `paper-audit` | stalecheck the paper against the latest numbers, fix tagged ones, re-read wording that depends on changed numbers |
| `citation-check` | every `\cite` resolves, no unused entries, each reference verified against PubMed / DOI |
| `error-analysis` | group a detector's misses and false alarms into counted patterns with examples |

## Public sharing

The author agrees to public sharing of the video: the TAs may compile it and send it to the class.
