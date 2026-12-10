# Demo mode

Look at Quantfolio without any bank, broker or API key. The demo is a throwaway SQLite database with one invented book (five positions and a cash balance; every amount is made up). Nothing is read from or written to a real account.

```bash
cd backend
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
export DATABASE_URL="sqlite:////tmp/quantfolio-demo.db"
.venv/bin/alembic upgrade head
DEMO_PASSWORD="choose-a-password-12" .venv/bin/python scripts/seed_demo_db.py
APP_ENV=local FRONTEND_ORIGIN=http://localhost:5173 .venv/bin/uvicorn app.main:app   # http://localhost:8000

cd ../frontend && npm install && npm run dev                                          # http://localhost:5173
```

Log in as `demo` with the password you chose. Run the seed again to reset the book.

What works offline: Portfolio, the X-ray, Learn, the tax estimates and the Control Center. Prices and Discover need market data (yfinance works without a key); the LLM pages need an OpenAI-compatible endpoint. Each degrades on its own when missing.

`seed_demo_db.py` refuses any database that is not a SQLite file, so it cannot run against a real deployment.
