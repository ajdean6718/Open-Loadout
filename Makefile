# OVERWATCH shortcuts. Run "make" to see them.
PY := .venv/bin/python
.DEFAULT_GOAL := help
.PHONY: help run dev build test ingest pair-hue check clean

help:
	@echo "make run        Set up if needed and start (same as ./start.sh)"
	@echo "make dev        Developer mode: server and screen both reload on save"
	@echo "make build      Build the screen into frontend/dist"
	@echo "make test       Run every automated check"
	@echo "make ingest FILES=\"path [path ...]\"   Import map markers and wiki notes"
	@echo "make pair-hue   Pair with a Philips Hue bridge (add ARGS=--test to flash the scenes)"
	@echo "make check      Set up and report what is ready, without starting"
	@echo "make clean      Remove the build, the Python environment and caches (keeps data/)"

.venv/bin/python:
	./start.sh --check

run:
	./start.sh

check:
	./start.sh --check

# Server on :8000 with auto reload, screen on :5173 with hot reload. Open http://localhost:5173
dev: .venv/bin/python
	@cd frontend && { [ -d node_modules ] || npm ci --no-audit --no-fund; }
	@trap 'kill 0' INT TERM EXIT; \
	$(PY) -m uvicorn backend.main:create_app --factory --reload --reload-dir backend --host 0.0.0.0 --port 8000 & \
	(cd frontend && npm run dev -- --host) & \
	wait

build:
	cd frontend && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && npm run build

test: .venv/bin/python
	@$(PY) -c "import pytest" 2>/dev/null || $(PY) -m pip install --quiet -r requirements-dev.txt
	$(PY) -m pytest
	cd frontend && { [ -d node_modules ] || npm ci --no-audit --no-fund; } && npm run build

ingest: .venv/bin/python
	$(PY) scripts/ingest_kb.py $(if $(FILES),$(FILES),--stats) $(ARGS)

pair-hue: .venv/bin/python
	$(PY) scripts/pair_hue.py $(ARGS)

clean:
	rm -rf frontend/dist frontend/node_modules .venv .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
