r"""Fill format placeholders in the paper with current values, once, while drafting.

While writing, a number is entered as \sv{key}{FMT} with FMT one of
N (integer), .0 .1 .2 .3 (decimals), %0 %1 (percent with 0/1 decimals).
This replaces each placeholder with the key's current value from paper/.stalecheck.
Afterwards the paper is kept up to date with `stalecheck fix` (see the paper-audit skill).

    python scripts/fill_placeholders.py paper/main.tex
"""

import json
import re
import sys
from pathlib import Path

from stalebench.generate import fmt

tex_path = Path(sys.argv[1])
store = json.loads((tex_path.parent / ".stalecheck" / "results.json").read_text())
PH = re.compile(r"\\sv\{([A-Za-z0-9_.:-]+)\}\{(N|\.[0-3]|%[01])\}")
missing = []


def repl(m):
    key, spec = m.group(1), m.group(2)
    if key not in store:
        missing.append(key)
        return m.group(0)
    v = store[key][-1]["value"]
    if spec == "N":
        s = f"{int(round(v)):,}"
    elif spec.startswith("%"):
        s = fmt(v, int(spec[1]), scale=100) + r"\%"
    else:
        s = fmt(v, int(spec[1]))
    return rf"\sv{{{key}}}{{{s}}}"


text = PH.sub(repl, tex_path.read_text())
tex_path.write_text(text)
print(f"unfilled keys: {sorted(set(missing))}" if missing else "all placeholders filled")
