.DEFAULT_GOAL := help
.PHONY: help setup data day nb export test lint format check clean

# The range and the world come from CONFIG; FROM, TO and SEED, when given, win over it.
CONFIG ?= clickstream.yaml
OUT    ?= data
ARGS    = --config $(CONFIG) --out $(OUT) $(if $(SEED),--seed $(SEED))

help: ## Show available targets
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-8s %s\n", $$1, $$2}'

setup: ## Install the locked dependencies into .venv
	uv sync

data: ## Write the days set in CONFIG (clickstream.yaml) under OUT [FROM=... TO=... SEED=...] (~15 s)
	uv run python -m clickstream_gen $(ARGS) $(if $(FROM),--from $(FROM)) $(if $(TO),--to $(TO))

day: ## Write one day with CONFIG's world: make day DATE=2026-02-10 [FAULT=truncated|duplicated|bad_event_type]
	uv run python -m clickstream_gen $(ARGS) --date $(DATE) $(if $(FAULT),--fault $(FAULT))

nb: ## Open the notebooks in marimo
	uv run marimo edit notebooks

export: ## Run the notebooks and write them as HTML into docs/, for GitHub Pages
	mkdir -p docs && touch docs/.nojekyll
	for nb in notebooks/[0-9]*.py; do \
	  uv run marimo export html "$$nb" -o "docs/$$(basename "$$nb" .py).html" -f || exit 1; \
	done
	{ echo '<!DOCTYPE html><html><head><meta charset="utf-8"><title>$(notdir $(CURDIR)) notebooks</title></head><body>'; \
	  echo '<h1>$(notdir $(CURDIR))</h1><p>The notebooks, run and exported. Source: <a href="https://github.com/jjabuk/$(notdir $(CURDIR))">github.com/jjabuk/$(notdir $(CURDIR))</a></p><ul>'; \
	  for nb in notebooks/[0-9]*.py; do \
	    name=$$(basename "$$nb" .py); \
	    title=$$(grep -m1 -E '^ *# ' "$$nb" | sed -E 's/^ *# //'); \
	    echo "<li><a href=\"$$name.html\">$$title</a></li>"; \
	  done; \
	  echo '</ul></body></html>'; } > docs/index.html

test: ## Run the tests
	uv run pytest -q

lint: ## Lint with ruff
	uv run ruff check .

format: ## Format with ruff
	uv run ruff format .

check: lint test ## Lint and test, as CI does
	uv run ruff format --check .

clean: ## Remove generated data and caches
	rm -rf $(OUT) .pytest_cache .ruff_cache
