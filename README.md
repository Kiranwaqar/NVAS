# Network Vulnerability Assessment System (NVAS / Scanvas)

NVAS (product name **Scanvas**) is a full-stack application for discovering authorized network assets, identifying exposed services, enriching them with standard vulnerability intelligence (CVSS, EPSS and CISA KEV), predicting which vulnerabilities are likely to be exploited with a trained AI model, and exporting assessment reports.

> NVAS must only be used against systems and networks that you own or are explicitly authorized to assess. Scanning is disabled by default until authorized network ranges are configured.

## Live deployment

- **Frontend**: https://nvas.vercel.app
- **Backend API**: https://nvas-1.onrender.com (interactive docs at [/docs](https://nvas-1.onrender.com/docs))

## What it does

- Authenticates users with JWT access tokens and bcrypt password hashing.
- Scans approved hosts and CIDR ranges with Nmap, in one of five modes (quick / standard / aggressive / stealth / udp). TCP modes check Nmap's most common ports plus a short list of high-value service ports outside them, such as Redis, MongoDB, Elasticsearch, and the Docker and Kubernetes APIs.
- Stores discovered assets, ports, services, operating-system hints, vendor information, and scan history.
- Supports recurring **scheduled scans** on a configurable interval, run automatically by an in-process scheduler.
- Looks up vulnerabilities using CPE information and NVD, recording each CVE's CVSS score, severity, vector and CWE, its FIRST EPSS score, and whether it is in CISA's Known Exploited Vulnerabilities (KEV) catalog — with NVD/EPSS responses cached so repeat scans don't refetch data already known.
- Uses only standard, published measures, with no invented risk formula: each asset shows its highest CVSS score, its most severe rating and how many of its vulnerabilities are known exploited, and lists put KEV-listed vulnerabilities first (see [Scoring and sources](#scoring-and-sources)).
- Predicts the **probability that each CVE is exploited in the wild** with an AI model trained on CISA's KEV catalog, evaluated on held-out CVEs against CVSS and EPSS (see [The AI exploit prediction model](#the-ai-exploit-prediction-model)).
- Supports asset and vulnerability filtering, search, sorting, pagination, and detail views, plus a combined `/search` endpoint across assets and vulnerabilities that powers the search bar at the top of every page.
- Exports asset and vulnerability data as JSON and CSV, plus two PDF reports. The **security assessment** has scope and scan history, an executive summary with automatically written key findings, severity charts, the priority assets and vulnerabilities, and the full asset inventory. The **vulnerability report** adds a detail card for every vulnerability. Both have a generation timestamp and page numbers on every page.
- Provides a React/TanStack Start frontend for login, assets, scans, AI exploit prediction, analytics, dashboards, reports, and vulnerability views — all backed by real data (no mock/placeholder data remains anywhere in the app).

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
  |- Vulnerability intelligence (NVD, EPSS, CISA KEV; cached) and asset summaries
  |- AI exploit prediction model (scikit-learn, trained offline, served live)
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
|  |- app/services/         Scanning, authentication, vulnerability intelligence, asset summaries, scheduling
|  |- app/models/           SQLAlchemy database models
|  |- app/schemas/          Pydantic request/response contracts
|  |- app/ml/               AI exploit prediction model: features, data collection, training, trained artifacts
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
DATABASE_URL=sqlite:///./scanvas.db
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

The trained AI model (`backend/app/ml/exploit_model.pkl`) and the data it was trained on (`backend/app/ml/data/`) are committed, so no training step is required to run the app. To regenerate them against fresh NVD, CISA KEV and EPSS data (the collection takes about 20 minutes without an NVD API key; set `NVD_API_KEY` to speed it up):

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
| AI exploit prediction | `GET /ai/exploit-prediction/summary`, `/vulnerabilities`, `/assets`, `/model-info` |
| Search | `GET /search?q=...` — combined asset + vulnerability search |
| Dashboard | `GET /dashboard/summary`, asset severity, priority assets, vendor, OS, trend, and activity endpoints |
| Reports | `GET /reports/json`, `/reports/csv`, `/reports/pdf` and vulnerability equivalents |

See [API_documentation.md](API_documentation.md) and the FastAPI `/docs` page for the full endpoint contract.

## Scoring and sources

Scanvas reports only standard, published measures. It does not calculate its own combined "risk score": no inputs are weighted, averaged or added together.

| Measure | What it means | Source |
|---|---|---|
| CVSS base score and severity | How severe a vulnerability is if exploited (0–10). Ratings: Low 0.1–3.9, Medium 4.0–6.9, High 7.0–8.9, Critical 9.0–10.0. CVEs scored only with CVSS v2 keep NVD's v2 rating (Low, Medium or High) | FIRST, *CVSS v3.1 Specification Document*, section 5; scores as published by NVD |
| EPSS | Estimated probability of exploitation activity in the next 30 days | FIRST, *Exploit Prediction Scoring System* |
| Known exploited (KEV) | The CVE is in CISA's Known Exploited Vulnerabilities catalog: exploitation in the wild is confirmed | CISA KEV catalog, as reported in each CVE's NVD record (`cisaExploitAdd`) |
| Weakness type | The CWE category of the flaw | MITRE Common Weakness Enumeration, as assigned by NVD |

**Assets** are summarized, not scored: each shows its highest CVSS score, its most severe rating (`NONE` when it has no vulnerabilities) and how many of its vulnerabilities are in KEV ([asset_summary_service.py](backend/app/services/asset_summary_service.py)).

**Priority order.** Wherever vulnerabilities or assets are listed for remediation (dashboard, asset pages, PDF reports, `sort=priority`), KEV-listed vulnerabilities come first, then the rest by severity and CVSS score.

- *KEV first* is CISA's position. Binding Operational Directive 22-01 requires US federal agencies to fix KEV-listed vulnerabilities by set deadlines, and CISA recommends that all other organizations also make them a priority. Scanvas applies this as a recommendation, not a legal requirement.
- *Then by severity and CVSS* is a common convention, not something any standard requires. CVSS measures severity, not risk (FIRST, *CVSS v3.1 User Guide*, section 2.1), which is why EPSS is shown beside it.

References:

- FIRST. *Common Vulnerability Scoring System v3.1: Specification Document*. https://www.first.org/cvss/v3.1/specification-document
- FIRST. *Common Vulnerability Scoring System v3.1: User Guide*. https://www.first.org/cvss/v3.1/user-guide
- FIRST. *A Complete Guide to the Common Vulnerability Scoring System Version 2.0*. https://www.first.org/cvss/v2/guide
- FIRST. *Exploit Prediction Scoring System (EPSS)*. https://www.first.org/epss/
- CISA. *Known Exploited Vulnerabilities Catalog*. https://www.cisa.gov/known-exploited-vulnerabilities-catalog
- CISA. *Binding Operational Directive 22-01: Reducing the Significant Risk of Known Exploited Vulnerabilities*. https://www.cisa.gov/news-events/directives/bod-22-01-reducing-significant-risk-known-exploited-vulnerabilities
- NIST. *National Vulnerability Database, CVE API 2.0*. https://nvd.nist.gov/developers/vulnerabilities
- MITRE. *Common Weakness Enumeration*. https://cwe.mitre.org/

## The AI exploit prediction model

The **AI Exploit Prediction** page and the "AI Prediction" column give, for each stored vulnerability, the model's estimated probability that its CVE is exploited in the wild. "Exploited" has a fixed, external definition: the CVE is listed in CISA's Known Exploited Vulnerabilities catalog. The model is a **supervised classifier trained against that real-world label**, not a hand-built formula. It is extra information beside the standard measures above. It never changes them and never sets the priority order.

**Task and label.** Binary classification. Label = 1 if NVD reports the CVE as added to CISA KEV (`cisaExploitAdd`), else 0.

**Inputs** ([features.py](backend/app/ml/features.py)). Each input is a property of the vulnerability itself, known when the CVE is published:

- the eight CVSS v3 base metrics, read from the CVSS vector (Attack Vector, Attack Complexity, Privileges Required, User Interaction, Scope, and Confidentiality, Integrity and Availability impact), coded in their specification order;
- the CWE weakness type (the 40 most common in the training data; others are grouped as "other", and NVD's placeholder values are treated as missing).

Inputs left out on purpose:

- **KEV status:** it is the label.
- **Publication date or age:** see "Leakage" below.
- **The CVSS base score:** it is a fixed function of the metrics, so it would add nothing.
- **Reference links and EPSS:** both are updated after exploitation is reported, so they would leak the answer.

**Scope.** CVEs published from 1 January 2016 that have a CVSS v3 vector. Vulnerabilities outside the scope (older CVEs, or ones NVD scored only with CVSS v2) get **no prediction** rather than a guess, and the interface says so.

**Data** ([collect_training_data.py](backend/app/ml/collect_training_data.py)). Everything comes from the NVD CVE API 2.0 (collected 2026-12-19).

- **Positives:** all 1,665 in-scope KEV CVEs.
- **Negatives:** a random sample of 14,296 in-scope CVEs, drawn from 34 publication-date windows of 120 days each, with each window sampled in proportion to its size (case-control sampling).
- **Training set:** 15,852 CVEs.
- **Benchmark only:** FIRST EPSS scores, never used as an input.

**Algorithm** ([train_model.py](backend/app/ml/train_model.py)). Gradient-boosted decision trees (Friedman, 2001), using scikit-learn's `HistGradientBoostingClassifier` (Pedregosa et al., 2011), with CWE as a categorical feature and early stopping. The training set has far more exploited CVEs (10.5%) than reality (0.49% of in-scope CVEs, from NVD's own totals). So served probabilities are corrected to the real share with the prior-shift adjustment of Saerens, Latinne & Decaestecker (2002).

**Evaluation.** The data was split 80/20, stratified by label, and the scores below are measured on the held-out 20% (full output in [model_metrics.json](backend/app/ml/model_metrics.json)). ROC AUC is 0.5 for random guessing and 1.0 for perfect ranking.

| | ROC AUC | Average precision |
|---|---|---|
| This model (CVSS metrics + CWE) | 0.8077 | 0.3175 |
| CVSS base score alone | 0.7364 | 0.224 |
| EPSS (FIRST), same CVEs | 0.9612 | 0.7995 |
| Time-based check: trained on CVEs before 2023, tested on 2023 onward | 0.7733 (CVSS alone: 0.7496) | 0.2345 |

How to read these results:

- The model ranks exploited CVEs better than the CVSS score alone, including on later CVEs it was not trained on. So the CVSS metrics plus the weakness type carry real signal beyond the single score.
- It is clearly weaker than EPSS. EPSS draws on far more data, including live exploitation activity and the same public reports that lead to KEV listing, so it is a strong reference rather than an independent one.
- The model is a severity-and-weakness-based estimate. Use EPSS and KEV for decisions; the model is a cross-check, especially for new CVEs before EPSS or KEV data builds up.
- Permutation importance (Breiman, 2001) ranks the CWE type first, then confidentiality impact and privileges required.

**Leakage, and why the scope and inputs are as they are.** An earlier version of this model scored ROC AUC 0.97, and its most important input was the CVE's age. Investigation showed two artefacts, not real signal:

1. NVD added CVSS v3 scores to many pre-2016 CVEs mainly because they had been listed in KEV. So "old CVE with a v3 score" largely meant "exploited".
2. The negative sample, read from consecutive NVD pages, clumped by publication year.

The fix was to:

- limit the scope to 2016 onward, where every CVE has a v3 score;
- drop age as an input;
- sample negatives across all publication windows.

A test checks that KEV status cannot affect a prediction.

**Limitations.**

- KEV lists confirmed exploitation reported to CISA. A label of 0 means "not known to be exploited", not "safe".
- Predictions inherit any errors in NVD's CVSS and CWE assignments.
- The model is fixed at its training date. Retrain it periodically with `python -m app.ml.collect_training_data` followed by `python -m app.ml.train_model`.

References:

- Saerens, M., Latinne, P. & Decaestecker, C. (2002). Adjusting the outputs of a classifier to new a priori probabilities: a simple procedure. *Neural Computation*, 14(1), 21–41.
- Friedman, J. H. (2001). Greedy function approximation: a gradient boosting machine. *Annals of Statistics*, 29(5), 1189–1232.
- Pedregosa, F. et al. (2011). Scikit-learn: Machine learning in Python. *Journal of Machine Learning Research*, 12, 2825–2830.
- Breiman, L. (2001). Random forests. *Machine Learning*, 45(1), 5–32.
- Jacobs, J., Romanosky, S., Suciu, O., Edwards, B. & Sarabi, A. (2023). Enhancing vulnerability prioritization: data-driven exploit predictions with community-driven insights. *IEEE European Symposium on Security and Privacy Workshops*.
- CISA. *Known Exploited Vulnerabilities Catalog*; NIST. *NVD CVE API 2.0* (as above).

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

The unit test suite (145 tests) runs in under a minute with no network, database server or Nmap needed: it uses in-memory SQLite, a fake Nmap, and canned NVD/EPSS responses. It covers:

- **Scanner:** asset/port discovery, scan modes, re-scans replacing old ports and vulnerabilities, failed scans
- **Asset summary:** highest CVSS, most severe rating (CVSS scale, v2-only CVEs), KEV count, and that nothing is added up
- **AI model:** feature extraction from CVSS vectors and NVD records, the model's scope, the sampling correction, that KEV status never reaches the model, the committed model loading and ranking sensibly, and a guard that the committed evaluation beats CVSS alone
- **Vulnerability intelligence:** CPE parsing, vendor-name aliases, CVSS/EPSS extraction, CVSS vectors, CWE and KEV dates from NVD records, NVD and EPSS caching (including stale and corrupt cache entries), API failures
- **Scheduled scans:** job registration, startup loading, disabled schedules
- **Security:** admin-only scan/schedule endpoints, scan allowlist and size limits, hostname resolution checks, rate limiting, registration policy
- **Reports:** the numbers in the PDF reports (including KEV-first ordering, also in the CSV and JSON exports, and that CVEs without a score sort last on PostgreSQL too), PDF generation (including CVE descriptions that contain HTML-like text, and empty or very large databases), and admin-only downloads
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
- Vulnerability intelligence using CPE data, NVD CVEs, CVSS scores and vectors, CWE, EPSS and CISA KEV status, with cached NVD/EPSS lookups and vulnerability storage.
- Standard measures only (2026-12-19): the team-made weighted asset risk formula was replaced by each asset's highest CVSS, most severe rating and KEV count, with KEV-first priority ordering (following CISA BOD 22-01) and CVSS as the tiebreak. See [Scoring and sources](#scoring-and-sources).
- An AI model that predicts the probability a CVE is exploited in the wild, trained on CISA's KEV catalog with leakage-checked inputs and a time-stratified sample, evaluated on held-out CVEs against CVSS and EPSS, served via `/ai/exploit-prediction/*`. It replaced an earlier model that had been trained to imitate a team-made formula.
- Asset, vulnerability, dashboard, analytics, search, and report APIs, including filtering, pagination, severity and KEV summaries, and JSON/CSV/PDF exports.
- A frontend wired entirely to real backend data — dashboard, AI exploit prediction, asset views, analytics, scan page (with scan-mode selection and scheduling UI), reports, and vulnerability views. Pages and widgets with no backing API (network topology, notifications, remediation, most of settings) were removed rather than left showing fake data.
- Security hardening: administrator-only scans/scheduling/deletion/reports, authenticated data access, CORS configuration, scan-network allowlisting, scan-size limits, and focused security tests.
- Verified the frontend builds cleanly for both local development and Vercel deployment (`nitro: { preset: "vercel" }`), with zero TypeScript errors.
- Security-assessment and vulnerability PDF reports with an executive summary, automatically written key findings, severity charts, KEV-first ranked tables, a methodology and sources section, timestamps and page numbers.
- 145 automated backend tests, run by GitHub Actions on every push together with the frontend type-check and build.
- End-to-end testing (2026-12-06): every step of the [checklist](lab/E2E_CHECKLIST.md) passes in the [practice lab](lab/README.md), checked through the API and in a real browser. The runs found 12 issues; 9 are fixed, including only the 5 oldest CVEs being fetched, nginx and Redis CVEs missed because of vendor renames, Redis's port not being scanned, AI risk pages taking ~27 s to load, Logout not actually logging out, wrong scan times, quick rescans erasing a known OS, and the Reports page's messages never appearing. Re-run on 2026-12-19 after the switch to standard measures: every step passes again, through the API and in the browser. The re-run found three small display and wording issues, all fixed.

### Known limitations

- **Not built:** network topology, notifications, remediation advice and most settings. These were removed from the frontend rather than left showing fake data.
- **Three low-severity issues** from end-to-end testing are open and documented in the [checklist](lab/E2E_CHECKLIST.md): services without a version get no CVE lookup, a port's product and version aren't stored on the port itself, and CSV/JSON downloads have no date in their names.
- **Scaling:** the scan rate limit is kept in memory (it resets on restart and isn't shared between processes), and scans run inside the web process. Heavy use would need a task queue and a shared rate limiter.
- **Code style:** `npx eslint .` in `frontend/` reports 20 errors, all uses of the TypeScript `any` type, so lint isn't part of CI yet.
- **Backups:** use your database provider's automatic backups; no backup tooling is included.
- **AI model scope:** it predicts only for CVEs published from 2016 with a CVSS v3 vector; older CVEs (common on outdated servers) still show their CVSS, EPSS and KEV status, but no prediction.
- **Existing data:** vulnerabilities stored before 2026-12-19 have no CVSS vector, CWE or KEV date, so their assets show 0 known exploited and get no AI prediction until they are scanned again. Run `alembic upgrade head` on deployment, then rescan.
