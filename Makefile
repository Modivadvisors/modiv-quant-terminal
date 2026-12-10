# MODIV QUANT TERMINAL: local equivalents of the GitHub Actions workflows.
# Targets are filled in as each milestone lands (see SPEC.md §14).
.PHONY: dev test research research-dry trade-dry kill-dry lint

dev:        ## One dry-run trade cycle on real data + dashboard on seeded data
	@echo "make dev: not implemented yet (milestone 8)"

test:       ## Run the engine test suite
	cd engine && python -m pytest -q

lint:
	cd engine && python -m ruff check .

research:   ## Local equivalent of research.yml (real data; writes to Supabase if SUPABASE_* are set)
	cd engine && python -m jobs.research_run

research-dry: ## Research run into an in-memory DB (nothing is stored)
	cd engine && python -m jobs.research_run --dry --budget 40 --optuna-trials 4

trade-dry:  ## One trade cycle on real data: in-memory DB and a simulated Alpaca, no orders reach a broker
	cd engine && python -m jobs.trade_run --dry

kill-dry:   ## Kill switch against the in-memory DB and a simulated Alpaca
	cd engine && python -m jobs.kill --dry
