# Everything here runs offline. Nothing deploys or calls Google Cloud.
UV ?= uv
RUN := $(UV) run --extra dev

.PHONY: help install test lint fmt demo eval generate clean

help:      ## list targets
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-10s %s\n", $$1, $$2}'

install:   ## create the virtualenv with dev dependencies
	$(UV) sync --extra dev

test:      ## run the test suite
	$(RUN) pytest

lint:      ## ruff check
	$(RUN) ruff check .

fmt:       ## ruff autofix
	$(RUN) ruff check --fix .

demo:      ## scorecard plus one translated case narrative (seed 7)
	$(RUN) constellation demo --seed 7 --lang ja

eval:      ## scorecard with the peer-group ablation (seed 7)
	$(RUN) constellation evaluate --seed 7 --ablation

generate:  ## write synthetic raw events and episodes to data/
	$(RUN) constellation generate --seed 42 --out data

clean:     ## remove synthetic data and caches
	rm -rf data .pytest_cache .ruff_cache
