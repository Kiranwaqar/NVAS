# Network Vulnerability Assessment System (NVAS / Scanvas)

NVAS (product name **Scanvas**) is a full-stack application for discovering authorized network assets, identifying exposed services, enriching them with vulnerability intelligence, scoring risk with a trained AI model, and exporting assessment reports.

> NVAS must only be used against systems and networks that you own or are explicitly authorized to assess. Scanning is disabled by default until authorized network ranges are configured.

## Live deployment

- **Frontend**: https://nvas.vercel.app
- **Backend API**: https://nvas-1.onrender.com (interactive docs at [/docs](https://nvas-1.onrender.com/docs))

## What it does

- Authenticates users with JWT access tokens and bcrypt password hashing.
- Scans approved hosts and CIDR ranges with Nmap, in one of five modes (quick / standard / aggressive / stealth / udp). TCP modes check Nmap's most common ports plus a short list of high-value service ports outside them, such as Redis, MongoDB, Elasticsearch, and the Docker and Kubernetes APIs.
- Stores discovered assets, ports, services, operating-system hints, vendor information, and scan history.
- Supports recurring **scheduled scans** on a configurable interval, run automatically by an in-process scheduler.
- Looks up vulnerabilities using CPE information, NVD CVEs, CVSS, and EPSS data — with NVD/EPSS responses cached so repeat scans don't refetch data already known.
- Scores each vulnerability with an **AI model** (Random Forest, trained on ~10,000 real NVD/EPSS records) alongside the existing rule-based per-asset risk score, and validates the model against CISA's real Known Exploited Vulnerabilities catalog.
- Supports asset and vulnerability filtering, search, sorting, pagination, and detail views, plus a combined `/search` endpoint across assets and vulnerabilities that powers the search bar at the top of every page.
- Exports asset and vulnerability data as JSON and CSV, plus two PDF reports. The **security assessment** has scope and scan history, an executive summary with automatically written key findings, severity and risk-level charts, the highest-risk assets and vulnerabilities, and the full asset inventory. The **vulnerability report** adds a detail card for every vulnerability. Both have a generation timestamp and page numbers on every page.
- Provides a React/TanStack Start frontend for login, assets, scans, AI risk, analytics, dashboards, reports, and vulnerability views — all backed by real data (no mock/placeholder data remains anywhere in the app).

## Architecture

```text
React + TanStack Start frontend
            |
            | HTTPS / JWT
            v
FastAPI API
  |- Authentication and role checks
  |- Scan authorization and rate limiting
  |- Nmap scanner background task + recurring scheduler (APScheduler)
  |- Vulnerability intelligence (NVD/EPSS, cached) and risk services
  |- AI risk model (scikit-learn, trained offline, served live)
  |- Dashboard, search, and report services
            |
            v
PostgreSQL (production) or SQLite (local development)
  |- Schema managed by Alembic migrations
```

## Repository layout

```text
NVAS/
|- backend/                 FastAPI service, database models, scanner, reports, tests
|  |- app/routes/           HTTP API endpoints
|  |- app/services/         Scanning, authentication, risk, scheduling, and intelligence logic
|  |- app/models/           SQLAlchemy database models
|  |- app/schemas/          Pydantic request/response contracts
|  |- app/ml/               AI risk model: data collection, training script, and trained artifacts
|  |- alembic/               Database migrations
|  `- tests/                Focused backend tests
|- lab/                     Docker practice network of vulnerable servers for end-to-end testing
|- frontend/                React/TanStack Start application
|  `- src/routes/           Application pages
|- API_documentation.md     Endpoint reference
`- README.md                This guide
```

## Prerequisites

- Python 3.11 or newer (the production Docker image uses 3.12)
- Node.js 20 or newer
- Nmap installed and available on `PATH` — OS detection (`standard`/`aggressive` scan modes) works best with elevated/administrator privileges; without them, Nmap gracefully falls back and OS is reported as `Unknown`
- PostgreSQL for production (SQLite works for a local proof of concept)

## Configuration

Copy the environment template before starting the backend:

```powershell
Copy-Item backend/.env.example backend/.env
```

Configure the following values in `backend/.env`:

| Variable | Required | Purpose |
|---|---:|---|
| `DATABASE_URL` | Yes | PostgreSQL connection URL in production; SQLite URL for local development. |
| `SECRET_KEY` | Yes | Long random secret used to sign JWTs. Never commit it. |
| `CORS_ORIGINS` | Yes | Comma-separated frontend origins allowed to call the API. |
| `ALLOWED_SCAN_NETWORKS` | Yes for scanning | Comma-separated CIDR ranges that your organization owns or is authorized to assess. |
| `MAX_SCAN_HOSTS` | No | Maximum addresses allowed in a single CIDR scan. Defaults to `256`. |

Example local configuration (the frontend dev server runs on port **8080**, not Vite's usual 5173 — see [frontend/vite.config.ts](frontend/vite.config.ts)):

```env
DATABASE_URL=sqlite:///./test.db
SECRET_KEY=generate-a-long-random-value-here
CORS_ORIGINS=http://localhost:8080
ALLOWED_SCAN_NETWORKS=192.168.1.0/24
MAX_SCAN_HOSTS=256
```

Do not use a public deployment to scan arbitrary Internet targets. The API accepts only IPs, CIDRs, and hostnames that resolve wholly inside `ALLOWED_SCAN_NETWORKS`.

## Run locally

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Open the interactive API documentation at `http://127.0.0.1:8000/docs`.

The trained AI risk model (`backend/app/ml/risk_model.pkl`) is already committed, so no training step is required to run the app. To regenerate it against fresh NVD/EPSS/CISA KEV data:

```powershell
cd backend
python -m app.ml.collect_training_data
python -m app.ml.train_model
```

### Frontend

In another terminal:

```powershell
cd frontend
npm install
$env:VITE_API_URL = "http://127.0.0.1:8000"
npm run dev
```

Open the URL printed by Vite — this project runs on `http://localhost:8080`, not the Vite default of 5173.

> Use `npm install`, not `npm ci` — this project's lockfile currently hits a known npm bug with cross-platform optional dependencies (`EBADPLATFORM` on `@esbuild/aix-ppc64`) when `npm ci` is used.

## Roles and access

Public registration always creates the unprivileged `user` role. A user cannot choose their own role through the registration API.

- `user`: can view authenticated application data.
- `admin`: can start authorized scans, create/delete scheduled scans, delete assets, and export reports.

Set up the first administrator with the admin script. Run it from the `backend` folder; it uses the database in `DATABASE_URL`. In production, run it from the Render service's **Shell** tab.

```powershell
cd backend
# Promote someone who already registered through the website
python -m app.create_admin youruser

# Or create a new admin account directly (the password is prompted and never echoed)
python -m app.create_admin youruser --email you@example.com --full-name "Your Name"

# Remove admin rights again
python -m app.create_admin youruser --demote
```

New accounts follow the same rules as public registration (passwords of at least 12 characters). For non-interactive use, provide the password in the `NVAS_ADMIN_PASSWORD` environment variable.

Do not expose an unauthenticated role-management endpoint.

## Main API areas

| Area | Examples |
|---|---|
| Authentication | `POST /register`, `POST /login`, `GET /me` |
| Scanning | `POST /scan/{target}?scan_type=...`, `GET /scan-history`, `GET /scan-status/{scan_id}` |
| Scheduled scans | `POST /scheduled-scans/`, `GET /scheduled-scans/`, `DELETE /scheduled-scans/{id}` |
| Assets | `GET /assets`, `GET /assets/{asset_id}`, `GET /assets/{asset_id}/ports` |
| Vulnerabilities | `GET /vulnerabilities/`, `GET /vulnerabilities/{vulnerability_id}` |
| AI risk | `GET /ai/risk/summary`, `/ai/risk/vulnerabilities`, `/ai/risk/assets`, `/ai/risk/model-info` |
| Search | `GET /search?q=...` — combined asset + vulnerability search |
| Dashboard | `GET /dashboard/summary`, risk, vendor, OS, trend, and activity endpoints |
| Reports | `GET /reports/json`, `/reports/csv`, `/reports/pdf` and vulnerability equivalents |

See [API_documentation.md](API_documentation.md) and the FastAPI `/docs` page for the full endpoint contract.

## The AI risk model

`backend/app/ml/` contains the full, honest pipeline:

1. `collect_training_data.py` pulls ~10,000 real CVEs from NVD, joins real EPSS scores from FIRST.org, and pulls a sample of confirmed-exploited CVEs from CISA's Known Exploited Vulnerabilities (KEV) catalog — all real, official sources, no fabricated data.
2. `train_model.py` trains a `RandomForestRegressor` on CVSS/EPSS/severity. Since no public dataset of "the correct risk score" exists, the training *target* is formula-derived (documented in the script) — but `is_kev` is deliberately excluded from training, so the script can validate afterward, non-circularly, whether the model's predictions independently agree with real confirmed-exploitation data it was never shown.
3. `app/services/ai_risk_service.py` serves live predictions via `/ai/risk/*`.

Current evaluation (see `GET /ai/risk/model-info` for live numbers): R² ≈ 0.94, risk-level accuracy ≈ 85%, and confirmed-KEV vulnerabilities in the test set score ~36 points higher on average than non-KEV ones.

## Security controls

- JWT authentication for protected endpoints.
- Bcrypt password hashing.
- Role checks for scan, scheduled-scan, deletion, and report operations.
- Configured CORS allowlist; wildcard origins are not used.
- Explicit scan-network allowlist and CIDR-size limit.
- Hostname resolution checks to prevent targets from escaping the allowlist.
- Per-user scan rate limiting (in-memory — resets on restart, does not coordinate across multiple processes; fine for a single-worker deployment, not yet production-hardened for horizontal scaling).
- Dedicated database session for each background scan task.

## Testing

Backend tests are under `backend/tests`.

```powershell
cd backend
python -m pytest -q
```

For end-to-end testing without scanning a real network, [lab/](lab/README.md) has a Docker practice network of deliberately outdated servers, and a checklist covering every feature.

The unit test suite (127 tests) runs in under a minute with no network, database server or Nmap needed: it uses in-memory SQLite, a fake Nmap, and canned NVD/EPSS responses. It covers:

- **Scanner:** asset/port discovery, scan modes, re-scans replacing old ports and vulnerabilities, failed scans
- **Risk scoring:** the rule-based formula, its thresholds and limits
- **AI model:** the committed model loads, scores stay in range and rank sensibly, and per-asset aggregation
- **Vulnerability intelligence:** CPE parsing, vendor-name aliases, CVSS/EPSS extraction, NVD and EPSS caching (including stale and corrupt cache entries), API failures
- **Scheduled scans:** job registration, startup loading, disabled schedules
- **Security:** admin-only scan/schedule endpoints, scan allowlist and size limits, hostname resolution checks, rate limiting, registration policy
- **Reports:** the numbers in the PDF reports, PDF generation (including CVE descriptions that contain HTML-like text, and empty or very large databases), and admin-only downloads
- **Other:** global search and the admin setup script

GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs these tests, plus the frontend type-check and build, on every push to `main` and on every pull request.

## Deployment notes

**Frontend and backend deploy separately** — the backend (Python, Nmap, background tasks, the recurring scan scheduler) cannot run on a serverless platform like Vercel; it needs a host that runs a persistent process (e.g. Render, which the interactive API docs reference as the existing production URL).

- **Frontend on Vercel**: `frontend/vite.config.ts` explicitly sets `nitro: { preset: "vercel" }`. Without this, the shared build config defaults to targeting **Cloudflare Workers** instead, which does not produce output Vercel can deploy — confirmed by testing both build outputs directly. Set `VITE_API_URL` as a Vercel environment variable pointing at the deployed backend URL.
- **Backend**: set all production environment variables in the hosting platform, never in Git. Install Nmap in the backend container — the included `Dockerfile` does this and installs everything in `requirements.txt`.
- Once the frontend has a real deployed URL, update the backend's `CORS_ORIGINS` to include it, or the deployed frontend won't be able to call the API.
- Use PostgreSQL and managed backups in production.
- Run schema migrations as part of deployment: `cd backend && alembic upgrade head`. (The current production database was adopted into Alembic via `alembic stamp head` against its existing schema — no data was altered.)
- Configure `ALLOWED_SCAN_NETWORKS` to only the organization-approved ranges.
- Use a real task queue/worker for long-running production scans rather than relying on a single web-process worker.

## Current project status

### Completed

- FastAPI backend, SQLAlchemy models with relationships, Pydantic response models, PostgreSQL/SQLite configuration, Alembic migrations, and a Docker-based Nmap environment.
- JWT login, bcrypt password hashing, user registration, and role-based access checks.
- Network asset discovery across five scan modes, OS detection, port/service collection, scan history, duplicate-asset handling, background scan execution, and recurring scheduled scans.
- Vulnerability intelligence using CPE data, NVD CVEs, CVSS, EPSS, cached NVD/EPSS lookups, vulnerability storage, and per-asset rule-based risk calculation.
- A trained, evaluated AI risk model (real data, validated against CISA's real Known Exploited Vulnerabilities catalog) served via `/ai/risk/*`.
- Asset, vulnerability, dashboard, analytics, search, and report APIs, including filtering, pagination, risk summaries, and JSON/CSV/PDF exports.
- A frontend wired entirely to real backend data — dashboard, AI risk, asset views, analytics, scan page (with scan-mode selection and scheduling UI), reports, and vulnerability views. Pages and widgets with no backing API (network topology, notifications, remediation, most of settings) were removed rather than left showing fake data.
- Security hardening: administrator-only scans/scheduling/deletion/reports, authenticated data access, CORS configuration, scan-network allowlisting, scan-size limits, and focused security tests.
- Verified the frontend builds cleanly for both local development and Vercel deployment (`nitro: { preset: "vercel" }`), with zero TypeScript errors.
- Security-assessment and vulnerability PDF reports with an executive summary, automatically written key findings, severity and risk charts, ranked tables, timestamps and page numbers.
- 127 automated backend tests, run by GitHub Actions on every push together with the frontend type-check and build.
- End-to-end testing (2026-12-06): every step of the [checklist](lab/E2E_CHECKLIST.md) passes in the [practice lab](lab/README.md), checked through the API and in a real browser. The runs found 12 issues; 9 are fixed, including only the 5 oldest CVEs being fetched, nginx and Redis CVEs missed because of vendor renames, Redis's port not being scanned, AI risk pages taking ~27 s to load, Logout not actually logging out, wrong scan times, quick rescans erasing a known OS, and the Reports page's messages never appearing.

### Known limitations

- **Not built:** network topology, notifications, remediation advice and most settings. These were removed from the frontend rather than left showing fake data.
- **Three low-severity issues** from end-to-end testing are open and documented in the [checklist](lab/E2E_CHECKLIST.md): services without a version get no CVE lookup, a port's product and version aren't stored on the port itself, and CSV/JSON downloads have no date in their names.
- **Scaling:** the scan rate limit is kept in memory (it resets on restart and isn't shared between processes), and scans run inside the web process. Heavy use would need a task queue and a shared rate limiter.
- **Code style:** `npx eslint .` in `frontend/` reports 20 errors, all uses of the TypeScript `any` type, so lint isn't part of CI yet.
- **Backups:** use your database provider's automatic backups; no backup tooling is included.

## License

No license has been selected yet. Add an explicit license before distributing the project.
