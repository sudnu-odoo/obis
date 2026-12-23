# One entry point for everything. `make check` must pass before a change is done.
.PHONY: install dev run test lint fmt check deb

PY := .venv/bin

install:            ## Python and UI dependencies
	python3 -m venv .venv
	$(PY)/pip install -e '.[dev]'
	npm --prefix ui ci

dev:                ## Backend on :1421 and the UI with hot reload on :1420 (open http://localhost:1420/?token=dev)
	$(PY)/odoo-ai-desktop --server-only --port 1421 & npm --prefix ui run dev

run:                ## The desktop app with the built UI
	npm --prefix ui run -s build
	$(PY)/odoo-ai-desktop

test:               ## Python and UI tests (live tests excluded)
	$(PY)/pytest -q
	npm --prefix ui run -s test

lint:               ## Static checks (no changes)
	$(PY)/ruff check src tests
	$(PY)/ruff format --check src tests
	npm --prefix ui run -s lint
	npm --prefix ui run -s typecheck
	npm --prefix ui run -s format:check

fmt:                ## Auto-format
	$(PY)/ruff format src tests
	$(PY)/ruff check --fix src tests
	npm --prefix ui run -s format

check: lint test    ## Everything CI runs

deb:                ## The .deb installer in dist/
	packaging/build-deb.sh
