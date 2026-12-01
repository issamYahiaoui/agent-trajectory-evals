.PHONY: dev test lint format typecheck schema check

dev: ## Install the package and dev tools into .venv
	uv sync --locked

test: ## Run the test suite with coverage (coverage starts before pytest loads the plugin)
	uv run coverage run -m pytest
	uv run coverage report

lint: ## Lint and check formatting
	uv run ruff check .
	uv run ruff format --check .

format: ## Apply formatting and safe lint fixes
	uv run ruff check --fix .
	uv run ruff format .

typecheck: ## Type-check with pyright in strict mode
	uv run pyright

schema: ## Regenerate the published C1 JSON Schema
	uv run python -m trajassert.schema schema/trajectory.v1.schema.json

check: lint typecheck test
