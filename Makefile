.DEFAULT_GOAL := help
.PHONY: help setup data day nb test lint format check clean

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
