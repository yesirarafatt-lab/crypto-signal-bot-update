.PHONY: install dev-install lint format type-check test test-unit test-integration coverage migrate run-api run-bot run-scheduler docker-up docker-up-prod docker-down docker-logs docker-build

install:
	pip install -e .

dev-install:
	pip install -e ".[dev]"
	pre-commit install

lint:
	ruff check src tests

format:
	ruff format src tests

type-check:
	mypy src

test:
	pytest

test-unit:
	pytest -m unit

test-integration:
	pytest -m integration

coverage:
	pytest --cov --cov-report=html --cov-report=term-missing

migrate:
	alembic upgrade head

# Local (non-Docker) runs. Requires PostgreSQL and Redis reachable at the
# host/port in your .env (e.g. `docker compose up -d postgres redis` first,
# since those still publish to localhost:5432 / localhost:6379).
run-api:
	uvicorn src.api.app:create_app --factory --reload --host 0.0.0.0 --port 8000

run-bot:
	python -m src.main --service bot

run-scheduler:
	python -m src.main --service scheduler

# Full stack via Docker — the one-command path. Builds images, starts
# PostgreSQL + Redis, waits for them to be healthy, runs Alembic
# migrations, then starts the API, bot, and scheduler containers.
docker-up:
	docker compose up -d --build

docker-up-prod:
	docker compose -f docker-compose.yml -f docker/docker-compose.prod.yml up -d --build

docker-down:
	docker compose down

docker-logs:
	docker compose logs -f

docker-build:
	docker compose build
