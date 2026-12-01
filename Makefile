.PHONY: dev test lint format typecheck check schema stats stats-check bench demo walkthrough site obs docker

dev: ## Install the package, the otel extra and dev tools into .venv
	uv sync --locked --all-extras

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

check: lint typecheck test

schema: ## Regenerate the published C1 JSON Schema
	uv run python -m trajassert.schema schema/trajectory.v1.schema.json

stats: ## Measure size, tests, dependencies and image size; rewrite the README table
	uv run python scripts/stats.py

stats-check: ## Fail if the README "By the numbers" table is out of date
	uv run python scripts/stats.py --check

bench: ## Run the benchmarks (warm-up, then 30 measured runs each) into bench/results.json
	uv run python bench/bench.py

demo: ## Render the README demo GIF from demo/demo.tape (needs vhs)
	vhs demo/demo.tape

walkthrough: ## Render docs/walkthrough.mp4 from demo/walkthrough (needs Playwright and ffmpeg)
	uv run python demo/walkthrough/build.py
	node demo/walkthrough/record.mjs

site: ## Build the static site for Cloudflare into site/dist
	uv run python scripts/build_site.py

obs: ## Run the sample suite with Grafana receiving evaluation events (http://localhost:3000)
	TRAIL_COMMIT=$$(git rev-parse HEAD) docker compose --profile obs up --build

docker: ## Build the demo image
	docker compose build trail
