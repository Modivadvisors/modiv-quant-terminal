# MODIV QUANT TERMINAL: local equivalents of the GitHub Actions workflows.
# Targets are filled in as each milestone lands (see SPEC.md §14).
.PHONY: dev mock test research research-dry trade-dry kill-dry lint

dev:        ## Dashboard on seeded mock data at http://localhost:3000 (password: dev unless DASHBOARD_PASSWORD is set)
	@test -f web/lib/mock-data.json || $(MAKE) mock
	cd web && NEXT_TELEMETRY_DISABLED=1 MOCK_DATA=1 DASHBOARD_PASSWORD=$${DASHBOARD_PASSWORD:-dev} \
	  SESSION_SECRET=$${SESSION_SECRET:-local-dev-session-secret-0123456789} npm run dev

mock:       ## Rebuild web/lib/mock-data.json by running the real engine offline (~6 min)
	cd engine && python scripts/seed_mock.py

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
