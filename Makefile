PY ?= .venv/bin/python
STALECHECK ?= .venv/bin/stalecheck

.PHONY: env reproduce live test audit paper all clean-llm

env:                      ## create the virtualenv and install pinned dependencies
	python3 -m venv .venv
	$(PY) -m pip install -q -e '.[test]'

reproduce:                ## regenerate data, metrics, figures from cached LLM responses
	$(PY) -m stalebench.run

live:                     ## same, but query `claude -p` for documents not in the cache
	$(PY) -m stalebench.run --live

test:
	$(PY) -m pytest -q

audit:                    ## is any number in the paper out of date with results/metrics.json?
	cd paper && ../$(STALECHECK) check main.tex --scan

paper:                    ## compile paper/main.pdf (needs tectonic)
	cd paper && tectonic -X compile main.tex

all: test reproduce audit paper

clean-llm:                ## delete cached LLM responses (next `make live` re-queries; costs money)
	rm -rf results/llm_cache
