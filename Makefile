# Convenience targets. Everything runs from the repository root; see AGENTS.md for the full gate.
# Run inside backend/: its virtualenv when there is one, else python3 on the PATH.
PY ?= $(if $(wildcard backend/.venv/bin/python),.venv/bin/python,python3)
DEMO_DB ?= /tmp/quantfolio-demo.db
DEMO_PASSWORD ?= demo-password-12

.PHONY: demo demo-seed test lint check

# A throwaway database with an invented book (docs/demo.md): API on :8000, UI on :5173, log in as "demo".
demo-seed:
	cd backend && DATABASE_URL="sqlite:///$(DEMO_DB)" $(PY) -m alembic upgrade head
	cd backend && DATABASE_URL="sqlite:///$(DEMO_DB)" DEMO_PASSWORD="$(DEMO_PASSWORD)" $(PY) scripts/seed_demo_db.py

demo: demo-seed
	@echo "Log in as demo / $(DEMO_PASSWORD) at http://localhost:5173 (Ctrl-C stops both)"
	cd backend && DATABASE_URL="sqlite:///$(DEMO_DB)" APP_ENV=local FRONTEND_ORIGIN=http://localhost:5173 \
	  $(PY) -m uvicorn app.main:app --port 8000 & \
	cd frontend && npm install --silent && npm run dev; kill %1 2>/dev/null || true

lint:
	cd backend && $(PY) -m ruff check app/ && $(if $(wildcard backend/.venv/bin/lint-imports),.venv/bin/lint-imports,lint-imports)

test:
	cd backend && $(PY) -m pytest -n 6
	cd frontend && npm run build && npx vitest run

check: lint test
