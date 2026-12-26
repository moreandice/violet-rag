PYTHON ?= python
PNPM ?= pnpm
BASE_URL ?= http://127.0.0.1:8000

.PHONY: install test typecheck build eval eval-full check up up-middleware down logs

install:
	$(PYTHON) -m pip install -e "./backend[dev]"
	cd frontend && $(PNPM) install

test:
	$(PYTHON) -m pytest -c backend/pyproject.toml -q backend/tests

typecheck:
	cd frontend && $(PNPM) typecheck

build:
	cd frontend && $(PNPM) build

eval:
	$(PYTHON) -m eval.harness --dry-run

eval-full:
	$(PYTHON) -m eval.harness --base-url $(BASE_URL)

check: test typecheck build eval

up:
	docker compose up -d --build

up-middleware:
	docker compose up -d db redis

down:
	docker compose down

logs:
	docker compose logs -f --tail=100 app web

