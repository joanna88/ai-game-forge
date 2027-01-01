.DEFAULT_GOAL := help
.PHONY: help install run dev dev-backend dev-frontend format bench bench-model test-model install-transformers bench-learning bench-endurance audit examples kaggle-package docker docker-clean check check-docs check-backend check-frontend

help: ## Show available commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "%-16s %s\n", $$1, $$2}'

install: ## Install dependencies inside the project
	cd backend && uv sync --locked
	cd frontend && npm ci

install-transformers: ## Add optional Transformers and PyTorch
	cd backend && uv sync --locked --extra transformers

run: ## Build the web page and start the application
	cd frontend && npm run build
	cd backend && uv run --locked aigameforge

docker: ## Build and start the application in Docker (Ctrl+C stops it)
	docker compose up --build

docker-clean: ## Remove the container; the data volume stays
	docker compose down

examples: ## Add the sample experiments to the application
	cd backend && uv run --locked aigameforge import ../examples/*.json

kaggle-package: ## Pack the program for the Kaggle notebook
	mkdir -p data && rm -f data/ai-game-forge-kaggle.zip
	cd backend && zip -qr ../data/ai-game-forge-kaggle.zip pyproject.toml uv.lock src -x '*__pycache__*' '*.DS_Store'
	@echo "Created data/ai-game-forge-kaggle.zip. Next steps: docs/KAGGLE.md"

dev: ## Development mode with live page reload
	$(MAKE) -j2 dev-backend dev-frontend

dev-backend:
	cd backend && AIGAMEFORGE_FRONTEND_DEV_URL=http://127.0.0.1:5173 uv run --locked aigameforge

dev-frontend:
	cd frontend && npm run dev

format: ## Format Python code
	cd backend && uv run --locked ruff format . ../scripts && uv run --locked ruff check --fix . ../scripts

bench: ## Measure game speed
	cd backend && uv run --locked python benchmarks/games.py

test-model: ## Test with a real model in Ollama
	cd backend && uv run --locked pytest -m local_model --no-cov

MODEL ?= qwen3:1.7b
bench-model: ## Measure a model in Ollama, e.g. MODEL=qwen3:1.7b
	cd backend && uv run --locked python benchmarks/llm.py --model $(MODEL)

MINUTES ?= 10
bench-endurance: ## Run the server for a long time and watch its memory, e.g. MINUTES=20
	cd backend && uv run --locked python benchmarks/endurance.py --minutes $(MINUTES)

audit: ## Check libraries for known vulnerabilities (needs the internet)
	cd backend && uv audit --locked
	cd frontend && npm audit

GAME ?= snake
bench-learning: ## Check whether the value agent learns, e.g. GAME=tic_tac_toe
	cd backend && uv run --locked aigameforge run --kind learning --agent learning_value --game $(GAME) --rounds 10 --train 300 --validation 200 --test 300

check: check-docs check-backend check-frontend ## Run the full quality gate

check-docs:
	python3 scripts/check_docs.py

check-backend:
	cd backend && uv run --locked ruff format --check . ../scripts && uv run --locked ruff check . ../scripts && uv run --locked mypy && uv run --locked pytest
	cd backend && uv run --locked coverage report --include='*/games/*,*/agents/*,*/learning/*,*/metrics/*,*/experiments/*' --fail-under=95

check-frontend:
	cd frontend && npm run lint && npm run typecheck && npm test && npm run build
