---
name: citation-check
description: Verify the paper's references — every \cite resolves, no unused entries, and each reference really exists with the stated authors, year and venue. Use before submission or after adding citations.
---

# Check citations

1. `.venv/bin/python scripts/check_citations.py paper/main.tex paper/refs.bib`
   - `MISSING` keys must be fixed (add the entry or correct the key).
   - `UNUSED` entries: remove them or cite them.
2. For each `VERIFY` line, confirm the reference exists and its metadata matches:
   - Biomedical / psychology journals: look it up with the PubMed tools
     (`lookup_article_by_citation` with author, journal, year, volume, first page).
   - Otherwise fetch the DOI page or the URL and compare title, authors, year, venue.
   - Never add or keep a reference you could not confirm; flag it to the user instead.
3. Read each sentence that cites a reference and check the reference supports that
   sentence (not just that it exists).

Report a table: key, exists (yes/no/unverified), metadata fixes, and whether the citing
sentence is supported.
