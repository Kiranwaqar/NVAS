# NVAS Backend

FastAPI service for the Network Vulnerability Assessment System (NVAS / Scanvas). It runs authorized Nmap scans, stores the assets and open ports it finds, looks up their known vulnerabilities (NVD CVEs, CVSS, EPSS), scores risk with a rule-based model and a trained AI model, and exports reports.

This file covers working on the backend. For the whole project (architecture, frontend, deployment, project status), see the [main README](../README.md). For every endpoint, see [API_documentation.md](../API_documentation.md) or the live `/docs` page.

- **Production API:** https://nvas-1.onrender.com (interactive docs at `/docs`)
- **Hosting:** Render, as a Docker web service built from this folder's `Dockerfile`, which installs Nmap

> The free Render instance sleeps after about 15 minutes without traffic. The first request after that can take 1–2 minutes while it starts.

## Tech stack

- FastAPI and Uvicorn
- SQLAlchemy, with Alembic migrations: PostgreSQL in production, SQLite for local development
- Nmap through `python-nmap`
- JWT authentication (`python-jose`) and bcrypt password hashing (`passlib`)
- APScheduler for recurring scheduled scans
- scikit-learn for the AI exploit prediction model, which is trained offline and loaded at runtime
- ReportLab for PDF reports

## Project structure

```text
backend/
├── app/
│   ├── main.py             App setup: CORS, routers, table creation, scheduler start
│   ├── create_admin.py     CLI for creating or promoting administrators
│   ├── database/           Engine, session and declarative base
│   ├── models/             SQLAlchemy models: user, asset, port, vulnerability,
│   │                       scan_log, scheduled_scan, cpe_cache
│   ├── schemas/            Pydantic request/response models
│   ├── routes/             API endpoints: auth, scan, assets, asset_details,
│   │                       vulnerabilities, exploit_prediction, dashboard, search,
│   │                       reports,
│   │                       scan_logs, scheduled_scans
│   ├── services/           Business logic: scanner, validator (scan allowlist),
│   │                       vulnerability service, asset summary (highest CVSS,
│   │                       severity, CISA KEV count), exploit prediction, scheduler,
│   │                       pdf_report (PDF report builder), rate limiting, auth
│   └── ml/                 AI model: features, data collection, training script,
│                           exploit_model.pkl, model_metrics.json, data/
├── alembic/                Database migrations
├── tests/                  Unit tests (pytest)
├── Dockerfile              Production image (Python 3.12 + Nmap)
├── pytest.ini
└── requirements.txt
```

## Running locally

Requires Python 3.11+ and Nmap on your `PATH`.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
Copy-Item .env.example .env           # then edit .env
uvicorn app.main:app --reload --port 8000
```

Open http://127.0.0.1:8000/docs.

### Environment variables (`.env`)

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | e.g. `sqlite:///./scanvas.db` locally, or a PostgreSQL URL |
| `SECRET_KEY` | Long random string used to sign login tokens. Never commit it. |
| `CORS_ORIGINS` | Comma-separated frontend URLs allowed to call the API, e.g. `http://localhost:8080` |
| `ALLOWED_SCAN_NETWORKS` | Comma-separated CIDR ranges you are authorized to scan. Scanning is refused outside these. |
| `MAX_SCAN_HOSTS` | Largest number of addresses allowed in one scan (default `256`) |

Tables are created automatically on startup. To apply migrations to an existing database, run `alembic upgrade head`.

## First administrator

Public registration always creates a normal `user`. Only admins can start scans, manage scheduled scans, delete assets and export reports. To set up an admin:

```powershell
python -m app.create_admin alice                              # promote an existing user
python -m app.create_admin alice --email alice@example.com    # create a new admin (password prompted)
python -m app.create_admin alice --demote                     # remove admin rights
```

In production, run these commands from the Render service's **Shell** tab.

## Tests

```powershell
cd backend
pytest -q
```

The tests use an in-memory SQLite database, a fake Nmap and canned NVD/EPSS responses, so they need no network access or Nmap install. They cover the scanner, the asset summary, the AI model (features, sampling correction, serving and the committed evaluation), vulnerability lookups and caching, scheduled scans, the scan endpoints' security checks, search and the admin script. GitHub Actions runs them on every push.

Shared test setup lives in `tests/db_helpers.py`. Code that opens its own database session (the scanner and the scheduler) is tested by patching `SessionLocal` with `make_test_sessionmaker()`.

## Team

- **Kiran Waqar:** backend core, scanning engine, authentication, deployment
- **Sana Amin:** vulnerability intelligence, risk scoring, analytics and report APIs
- **Maryam Sheraz:** frontend pages and backend integration
- **Shamaiem:** AI risk model, scanner improvements, frontend integration

GitHub: https://github.com/Kiranwaqar
