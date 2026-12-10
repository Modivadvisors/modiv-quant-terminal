# MODIV QUANT TERMINAL: local equivalents of the GitHub Actions workflows.
# Targets are filled in as each milestone lands (see SPEC.md §14).
.PHONY: dev test research trade-dry lint

dev:        ## One dry-run trade cycle on real data + dashboard on seeded data
	@echo "make dev: not implemented yet (milestone 8)"

test:       ## Run the engine test suite
	cd engine && python -m pytest -q

lint:
	cd engine && python -m ruff check .

research:   ## Local equivalent of research.yml
	@echo "make research: not implemented yet (milestone 5)"

trade-dry:  ## One trade cycle, no orders submitted
	@echo "make trade-dry: not implemented yet (milestone 6)"
