"""Check that every \\cite key resolves, every bib entry is cited, and list DOIs to verify.

    python scripts/check_citations.py paper/main.tex paper/refs.bib
Exit code 1 if a cited key is missing from the .bib file.
"""

import re
import sys
from pathlib import Path

tex, bib = Path(sys.argv[1]).read_text(), Path(sys.argv[2]).read_text()
tex = re.sub(r"(?<!\\)%.*", "", tex)
cited = {k.strip() for g in re.findall(r"\\cite[pt]?\*?(?:\[[^\]]*\])?\{([^}]*)\}", tex)
         for k in g.split(",")}
entries = dict(re.findall(r"@\w+\{([^,]+),(.*?)\n\}", bib, re.S))
missing = sorted(cited - entries.keys())
unused = sorted(entries.keys() - cited)
print(f"cited: {len(cited)}  in bib: {len(entries)}")
for k in missing:
    print(f"MISSING  {k}  (cited but not in bib)")
for k in unused:
    print(f"UNUSED   {k}")
for k in sorted(cited & entries.keys()):
    doi = re.search(r"doi\s*=\s*\{([^}]*)\}", entries[k])
    url = re.search(r"\\url\{([^}]*)\}", entries[k])
    print(f"VERIFY   {k}: " + (f"https://doi.org/{doi.group(1)}" if doi else url.group(1) if url
                               else "no DOI/URL - verify by title"))
sys.exit(1 if missing else 0)
