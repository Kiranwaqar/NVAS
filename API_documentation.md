# Scanvas (NVAS) API documentation

The backend is a FastAPI service. This page describes all 43 operations. The live server also serves interactive documentation, where every endpoint can be tried, at `/docs`.

| | Base URL |
|---|---|
| Production | https://nvas-1.onrender.com |
| Local | http://127.0.0.1:8000 |

The production server is on a free plan that sleeps when idle, so the first request after a while can take a minute.

## Contents

- [Authentication](#authentication)
- [Errors](#errors)
- [Scanning](#scanning)
- [Scheduled scans](#scheduled-scans)
- [Assets](#assets)
- [Vulnerabilities](#vulnerabilities)
- [Search](#search)
- [Dashboard](#dashboard)
- [AI risk](#ai-risk)
- [Reports](#reports)
- [Health check](#health-check)

---

## Authentication

Every endpoint except `/register`, `/login` and `/` needs a login token, sent as a header:

```
Authorization: Bearer <access_token>
```

There are two roles:

| Role | Can |
|---|---|
| `user` | View everything: assets, vulnerabilities, dashboards, scan history |
| `admin` | Also start scans, create and delete scheduled scans, delete assets and download reports |

Sign-up always creates a `user`. Admins are made on the server with `python -m app.create_admin <username>`.

### POST /register

Creates an account. The body is JSON.

| Field | Type | Rules |
|---|---|---|
| `username` | string | 3–64 characters: letters, digits, `.`, `_`, `-` |
| `email` | string | Required |
| `password` | string | 12–128 characters |
| `full_name` | string | Optional |

```json
{ "username": "alice", "email": "alice@example.com", "password": "correct-horse-battery", "full_name": "Alice A." }
```

Response:

```json
{ "message": "User created" }
```

Errors: `400` username or email already in use; `422` a field breaks the rules above (sending a `role` field is also refused).

### POST /login

Exchanges a username and password for a token. The body is a form (`application/x-www-form-urlencoded`), not JSON.

| Field | Type |
|---|---|
| `username` | string |
| `password` | string |

Response:

```json
{ "access_token": "eyJhbGciOiJIUzI1NiIs...", "token_type": "bearer" }
```

The token is valid for 2 hours. Errors: `401` wrong username or password.

### GET /me

The logged-in user's details.

```json
{ "username": "alice", "email": "alice@example.com", "full_name": "Alice A.", "role": "admin" }
```

---

## Errors

Errors return JSON with a `detail` field, usually a sentence:

```json
{ "detail": "Target address is not authorized for scanning" }
```

For invalid input (`422`), `detail` is a list saying which field failed and why. The rejected value is never sent back, so a refused password doesn't travel back in the response:

```json
{ "detail": [ { "type": "string_too_short", "loc": ["body", "password"], "msg": "String should have at least 12 characters", "ctx": { "min_length": 12 } } ] }
```

| Code | Meaning |
|---|---|
| `200` | Success |
| `400` | Bad request, e.g. invalid scan type or target format, duplicate account |
| `401` | Missing, invalid or expired token; wrong password at login |
| `403` | Not allowed: not an admin, or the target is outside the allowed networks |
| `404` | Not found |
| `422` | Invalid input |
| `429` | Too many scans: more than 5 in a minute |
| `503` | Scanning is disabled: `ALLOWED_SCAN_NETWORKS` isn't set on the server |

---

## Scanning

### POST /scan/{target}

**Admin only.** Starts a scan in the background and returns at once.

| Parameter | In | Notes |
|---|---|---|
| `target` | path | An IP address (`192.168.1.10`), a network (`192.168.1.0/24`) or a hostname |
| `scan_type` | query | `quick`, `standard` (default), `aggressive`, `stealth` or `udp` |

The target must fall entirely inside the networks listed in the server's `ALLOWED_SCAN_NETWORKS`. A network may cover at most `MAX_SCAN_HOSTS` addresses (256 by default). A hostname must resolve only to allowed addresses. Each user may start 5 scans a minute.

| Mode | Nmap options | Ports |
|---|---|---|
| `quick` | `-sV -T4` | Top 100 TCP ports + 20 high-value service ports |
| `standard` | `-sV -O --osscan-guess` | Top 1,000 TCP ports + the same extras |
| `aggressive` | `-sV -A -O --osscan-guess` | Top 1,000 + extras |
| `stealth` | `-sS -sV -T2` | Top 1,000 + extras |
| `udp` | `-sU -sV --top-ports 50` | Top 50 UDP ports |

The extra ports are services often found outside Nmap's top lists, such as Redis (6379), MongoDB (27017), Elasticsearch (9200), Memcached (11211) and the Docker (2375) and Kubernetes (6443) APIs.

Example: `POST /scan/192.168.1.0/24?scan_type=quick`

```json
{ "message": "Scan started", "scan_id": 12, "target": "192.168.1.0/24", "scan_type": "quick" }
```

Errors: `400` invalid target or scan type; `403` not an admin, or target not allowed; `429` rate limit; `503` scanning disabled.

### GET /scan-status/{scan_id}

The state of one scan. Poll this until `status` is no longer `pending` or `running`.

```json
{ "id": 12, "target": "192.168.1.0/24", "status": "completed (6 hosts)", "started_at": "2026-12-18T19:51:04", "completed_at": "2026-12-18T19:52:09" }
```

`status` is `pending`, `running`, `completed (N hosts)` or `failed`. A scan still running when the server restarts is marked `failed`. Times are UTC. Errors: `404` no such scan.

### GET /scan-history

Every scan, in the same format as `/scan-status`.

```json
[ { "id": 12, "target": "192.168.1.0/24", "status": "completed (6 hosts)", "started_at": "2026-12-18T19:51:04", "completed_at": "2026-12-18T19:52:09" } ]
```

---

## Scheduled scans

Recurring scans, run by the server every `interval_minutes`. Schedules are stored in the database and reloaded when the server starts. Each run follows the same rules as a manual scan.

### POST /scheduled-scans/

**Admin only.** Query parameters: `target` (required, same rules as a scan), `interval_minutes` (required, at least 1), `scan_type` (default `standard`).

Example: `POST /scheduled-scans/?target=192.168.1.0/24&interval_minutes=1440&scan_type=quick`

```json
{ "message": "Scheduled scan created", "id": 1 }
```

### GET /scheduled-scans/

```json
[ { "id": 1, "target": "192.168.1.0/24", "scan_type": "quick", "interval_minutes": 1440, "enabled": true, "last_run_at": null, "next_run_at": "2026-12-19T19:51:04+00:00" } ]
```

### DELETE /scheduled-scans/{scheduled_scan_id}

**Admin only.**

```json
{ "message": "Scheduled scan deleted" }
```

Errors: `404` no such schedule.

---

## Assets

An asset is one host found by a scan. Each IP address is stored once; scanning it again updates the same asset.

Asset fields, used by several endpoints below:

| Field | Example |
|---|---|
| `id` | `1` |
| `ip_address` | `"172.30.0.10"` |
| `hostname` | `"web-apache"` |
| `os` | `"Linux 4.15 - 5.19"` or `"Unknown"` |
| `host_status` | `"up"` |
| `mac_address`, `vendor` | from the network card, when Nmap can see it |
| `scan_type` | `"network-range"` |
| `last_seen` | UTC time of the latest scan |
| `risk_score` | `0`–`100` |
| `risk_level` | `"LOW"`, `"MEDIUM"`, `"HIGH"` or `"CRITICAL"` |

### GET /assets

All assets, as a list of asset objects. Optional filters, each matching part of the value: `status`, `os`, `vendor`, `ip`.

Example: `GET /assets?os=linux`

### GET /assets/search/{keyword}

Assets whose IP, hostname, vendor or OS contains the keyword. Same format as `/assets`.

### GET /assets/{asset_id}

One asset with everything about it. The same answer as `/assets/{asset_id}/details`.

```json
{
  "id": 2,
  "ip_address": "172.30.0.10",
  "hostname": "web-apache",
  "os": "Linux 4.15 - 5.19",
  "risk_score": 100.0,
  "risk_level": "CRITICAL",
  "summary": { "open_ports": 1, "vulnerabilities": 100, "critical": 21, "high": 51, "medium": 25, "low": 3 },
  "ports": [ { "id": 3, "port": 80, "service": "http", "state": "open" } ],
  "vulnerabilities": [ { "id": 7, "cve": "CVE-2021-41773", "product": "Apache httpd", "version": "2.4.49", "severity": "CRITICAL" } ]
}
```

(Shortened: the full answer also has every asset field above, and all vulnerabilities.) Errors: `404` no such asset.

### GET /assets/{asset_id}/details

Same as `GET /assets/{asset_id}`.

### GET /assets/{asset_id}/ports

The asset's ports from its latest scan.

```json
[ { "id": 3, "asset_id": 2, "port_number": 80, "service": "http", "state": "open" } ]
```

### DELETE /assets/{asset_id}

**Admin only.** Deletes the asset with its ports and vulnerabilities.

```json
{ "message": "Asset deleted" }
```

Errors: `404` no such asset.

### GET /assets-summary

```json
{ "total_assets": 6, "active_assets": 6 }
```

`active_assets` counts assets whose status is `up`.

### GET /network-summary

```json
{ "total_assets": 6, "active_hosts": 6, "total_ports": 5 }
```

---

## Vulnerabilities

A vulnerability is one known CVE affecting a service on an asset, from NVD, with an EPSS score from FIRST.org. There is one row per asset + port + CVE.

### GET /vulnerabilities/

A page of vulnerabilities. All query parameters are optional.

| Parameter | Meaning |
|---|---|
| `severity` | `CRITICAL`, `HIGH`, `MEDIUM` or `LOW` |
| `asset_id` | Only this asset's vulnerabilities |
| `cve` | CVE ID contains this text |
| `product`, `version` | Product or version contains this text |
| `min_cvss`, `max_cvss` | CVSS range |
| `sort` | `cvss`, `epss` or `date`: highest or newest first |
| `page` | Page number, default 1 |
| `limit` | Per page, 1–100, default 10 |

```json
{
  "page": 1, "limit": 10, "total": 139, "returned": 10,
  "data": [
    {
      "id": 7, "asset_id": 2, "port_id": 3,
      "cve_id": "CVE-2021-41773", "product": "Apache httpd", "version": "2.4.49",
      "cvss_score": 9.8, "severity": "CRITICAL",
      "epss_score": 0.99992, "epss_percentile": 1.0,
      "description": "A flaw was found in a change made to path normalization in Apache HTTP Server 2.4.49...",
      "published_date": "2021-10-05T09:15:07.593", "created_at": "2026-12-18T19:51:40"
    }
  ]
}
```

### GET /vulnerabilities/{vulnerability_id}

One vulnerability with the asset and port it affects.

```json
{
  "id": 7, "cve": "CVE-2021-41773", "severity": "CRITICAL", "cvss": 9.8,
  "epss": 0.99992, "epss_percentile": 1.0, "product": "Apache httpd", "version": "2.4.49",
  "published": "2021-10-05T09:15:07.593", "description": "...",
  "asset": { "id": 2, "hostname": "web-apache", "ip_address": "172.30.0.10", "risk_score": 100.0, "risk_level": "CRITICAL" },
  "port": { "id": 3, "port": 80, "service": "http", "state": "open" }
}
```

Errors: `404` no such vulnerability.

---

## Search

### GET /search

Searches assets (IP, hostname, vendor, OS) and vulnerabilities (CVE ID, product) at once. Query parameters: `q` (required), `limit` (per kind, 1–100, default 20). Vulnerabilities come most severe first.

Example: `GET /search?q=apache&limit=5`

```json
{
  "assets": [ { "id": 2, "ip_address": "172.30.0.10", "hostname": "web-apache", "...": "..." } ],
  "vulnerabilities": [ { "id": 7, "cve_id": "CVE-2021-41773", "product": "Apache httpd", "cvss_score": 9.8, "...": "..." } ]
}
```

---

## Dashboard

Aggregated numbers for the dashboard and analytics pages.

| Endpoint | Returns |
|---|---|
| `GET /dashboard/summary` | `total_assets`, `active_assets`, `total_ports`, `total_vulnerabilities` and `severity` counts (`critical`, `high`, `medium`, `low`) |
| `GET /dashboard/risk-distribution` | Assets per risk level: `{ "LOW": 2, "MEDIUM": 0, "HIGH": 0, "CRITICAL": 3 }` |
| `GET /dashboard/top-risky-assets` | Assets with the highest risk scores |
| `GET /dashboard/top-vulnerabilities` | Vulnerabilities with the highest CVSS |
| `GET /dashboard/vendors` | Assets per hardware vendor |
| `GET /dashboard/operating-systems` | Assets per detected OS |
| `GET /dashboard/vulnerability-statistics` | Counts and average CVSS and EPSS |
| `GET /dashboard/vulnerability-trends` | Vulnerabilities per month |
| `GET /dashboard/recent-activity` | Latest scans, asset updates and new vulnerabilities |
| `GET /dashboard/top-exploitable-vulnerabilities?limit=10` | Vulnerabilities with the highest EPSS |
| `GET /dashboard/vendor-risk-analytics` | Vulnerability count and average CVSS and EPSS per vendor |
| `GET /dashboard/most-vulnerable-assets?limit=10` | Assets with the most vulnerabilities |

---

## AI risk

Scores from a Random Forest model trained offline on about 10,000 real CVEs (`backend/app/ml/`). It scores each vulnerability from its CVSS, EPSS, EPSS percentile and severity, 0–100.

| Endpoint | Returns |
|---|---|
| `GET /ai/risk/summary` | `composite_risk` (the average AI score), `security_score` (100 minus it), `vulnerabilities_scored`, `assets_at_risk` (assets with at least one vulnerability) |
| `GET /ai/risk/vulnerabilities?limit=10` | Vulnerabilities ranked by AI score, each with `ai_risk_score` |
| `GET /ai/risk/assets?limit=10` | Assets ranked by their highest AI score, with `ai_risk_level` and `vulnerability_count` |
| `GET /ai/risk/model-info` | The model's algorithm, test metrics (MAE, R², accuracy, precision, recall, F1), feature importances, and its check against CISA's Known Exploited Vulnerabilities list |

---

## Reports

**Admin only.** Each endpoint downloads a file.

| Endpoint | File |
|---|---|
| `GET /reports/pdf` | Security assessment: scope and scan history, executive summary with key findings, severity and risk charts, highest-risk assets and vulnerabilities, asset inventory. Named `scanvas-assessment-YYYY-MM-DD.pdf` |
| `GET /reports/vulnerabilities/pdf` | The same summary plus a detail card for every vulnerability, most severe first. Named `scanvas-vulnerabilities-YYYY-MM-DD.pdf` |
| `GET /reports/csv` | Assets as CSV |
| `GET /reports/json` | Assets with their ports as JSON |
| `GET /reports/vulnerabilities/csv` | Every vulnerability with its asset and port, as CSV |
| `GET /reports/vulnerabilities/json` | The same, as JSON |

---

## Health check

### GET /

No login needed. Use it to check the server is up.

```json
{ "message": "Scanvas Running" }
```
