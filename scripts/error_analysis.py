"""Print each detector's misses and false alarms with the manuscript line, for error analysis.

    python scripts/error_analysis.py llm               # misses + false alarms of one method
    python scripts/error_analysis.py hybrid --set long --limit 20
"""

import argparse
import json
from pathlib import Path

from stalebench import evaluate, run

ap = argparse.ArgumentParser()
ap.add_argument("method", choices=run.ORDER + ["union"])
ap.add_argument("--set", choices=["short", "long"], default="short")
ap.add_argument("--limit", type=int, default=40)
a = ap.parse_args()

docs = run.load_docs(long=a.set == "long")
preds = run.predictions(docs, live=False)[a.method]
misses, alarms = [], []
for d in docs:
    lines = d["manuscript"].splitlines()
    for m in d["mentions"]:
        if m["stale"] and not any(evaluate._matches(p, m) for p in preds[d["id"]]):
            misses.append((d["id"], m["line"], m["category"], m["key"],
                           f'{m["literal"]} -> {m["new_literal"]}', lines[m["line"] - 1]))
    for p in preds[d["id"]]:
        if not any(evaluate._matches(p, m) and m["stale"] for m in d["mentions"]):
            hit = [m for m in d["mentions"] if evaluate._matches(p, m)]
            kind = hit[0]["category"] if hit else "no_mention"
            alarms.append((d["id"], p["line"], kind, p["text"], lines[p["line"] - 1]
                           if 0 < p["line"] <= len(lines) else ""))

print(f"## {a.method} on {a.set}: {len(misses)} misses, {len(alarms)} false alarms\n")
print("### Misses (doc, line, category, key, change)")
for row in misses[: a.limit]:
    print(" | ".join(map(str, row[:5])))
    print("    " + row[5][:200])
print("\n### False alarms (doc, line, what it matched, text)")
for row in alarms[: a.limit]:
    print(" | ".join(map(str, row[:4])))
    print("    " + row[4][:200])
