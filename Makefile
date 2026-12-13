.PHONY: install run check start test lint fmt types docker-up docker-down logs clean

install:
	python -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements-dev.txt

run:
	.venv/bin/python -m app.main

check:
	.venv/bin/python -m app.doctor

start:
	./start.sh

test:
	.venv/bin/python -m pytest -q

lint:
	.venv/bin/python -m ruff check app tests
	.venv/bin/python -m ruff format --check app tests

fmt:
	.venv/bin/python -m ruff format app tests
	.venv/bin/python -m ruff check --fix app tests

types:
	.venv/bin/python -m mypy app

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

logs:
	docker compose logs -f --tail=200

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache data/*.db logs/*.log
