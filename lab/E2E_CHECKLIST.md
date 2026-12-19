# End-to-end test checklist

Run this against the [practice lab](README.md), logged in as the lab admin unless a step says otherwise. For each step, record **Pass** or **Fail** and notes on anything unexpected (screenshots help). A filled-in copy works as test evidence for the final submission.

Tester: Claude Code (automated run)  Date: 2026-12-06  Commit: `c9b61a1` plus the fixes for issues 4 and 8–11 (uncommitted at the time of the run; committed afterwards as `b093210`)

**How this was run:** every step was checked twice. First through the API with scripts, then in the real frontend (Vite dev server, `VITE_API_URL=http://localhost:8000`) driven by headless Chromium via Playwright, which logged in through the forms, clicked through every page, took screenshots, and recorded every console error and failed request. The browser run found four bugs (issues 8–11), all fixed and re-tested before the final run recorded here. A later browser check found a fifth (issue 12, fixed and re-tested), and showed that A3 had been passed by mistake the first time.

> **Re-run on 2026-12-19 after the switch to standard measures** (uncommitted working tree on top of `972e1fa`). Every step below was run again through the API on a fresh lab database, and every page was opened in headless Chromium. All steps pass, with no console errors and no failed requests. Steps C1, C4, C5 and D5 changed meaning, and their rows now record the new behaviour. Other differences from the first run: 139 vulnerabilities instead of 140 (NVD now lists 33 Redis 5.0.7 CVEs, not 34). New checks were added: C7b (KEV filter), D5b (the old `/dashboard/risk-distribution` and `/ai/risk/*` paths now return 404) and F3b (the CSV exports have the new columns). The run found three small issues (13–15), all fixed and re-tested.

## A. Accounts and access

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| A1 | Register a second account (`labviewer`) on the sign-up page | Account created; can log in | Pass | API: `labviewer` created with role `user`. Browser: a new account registered on the sign-up page is logged straight in, and can log in again after logging out |
| A2 | Log in as `labviewer` and try to start a scan of `172.30.0.10` | Refused: administrator required | Pass | API: 403. Browser: the Live Scan console shows "Admin access required" in red |
| A3 | As `labviewer`, try to download a report | Refused: administrator required | Pass after fix | API: 403 for all four report types tried. Browser: at first clicking Download showed nothing at all (issue 12; the first browser run wrongly passed this by matching "administrator" in the page subtitle). After the fix it shows an "Admin access required" message, and an admin sees "Security assessment (PDF) downloaded" |
| A4 | Log out, then open http://localhost:8080/app/dashboard directly | Redirected to login, or no data shown | Pass after fix | Failed at first: Logout did not clear the login token, so the dashboard was still reachable (issue 9). After the fix, Logout clears the session and `/app/dashboard`, `/app/assets/1` and `/app/vulnerabilities` all redirect to the login page with no data shown. An invalid token also redirects to login |
| A5 | Log in as `labadmin` | Dashboard loads | Pass after fix | Dashboard loads with the lab data. At first it stayed at zero because the AI endpoints took ~27 s each (issue 8) |

## B. Scanning

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| B1 | Live Scan: `quick` scan of `172.30.0.10` | Scan starts, then completes with 1 host | Pass | Completed in 10 s: "completed (1 hosts)" |
| B2 | Live Scan: `standard` scan of `172.30.0.0/24` | Completes in about 1–2 minutes with 6 hosts: the 4 targets, the backend (172.30.0.5) and Docker's gateway (172.30.0.1) | Pass | Completed in 62 s with 6 hosts, as expected |
| B3 | Scan `8.8.8.8` | Refused: outside the authorized networks | Pass | 403 "Target address is not authorized for scanning" |
| B4 | Scan `172.30.0.0/16` | Refused: range too large / not authorized | Pass | 403 "Network too large (max 256 addresses)". Also checked: `example.com` refused (resolves outside the range); bad `scan_type` gives 400 |
| B5 | Start 6 scans within one minute | The 6th is refused (rate limit, 5 per minute) | Pass | Scans 1–5 started; 6th got 429 "Rate limit exceeded (5 scans/min)" |
| B6 | Re-run the `172.30.0.0/24` scan | No duplicate assets; last-seen times update | Pass | Still 6 assets, no duplicate IPs; every last-seen time updated |
| B7 | Scan history shows every scan with its status | Completed / failed / refused scans are listed correctly | Pass | All 8 scans listed with status and start/finish times. Refused scans are not recorded in history (they are rejected before a scan record is created) |

## C. Assets and vulnerabilities

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| C1 | Assets page lists the discovered hosts | IPs, hostnames, open ports and most severe rating shown | Pass | Each asset has `highest_cvss`, `highest_severity` and `known_exploited_count`, and no `risk_score` or `risk_level`. The page shows a Severity column and KEV badges |
| C2 | Open `172.30.0.10` (Apache) | Port 80 open, service `http`, product Apache httpd 2.4.49 | Pass | Port 80 open, service `http`; "Apache httpd · 2.4.49" shown on every vulnerability row (not in the ports table; see issue 6). OS showed "Unknown" after a quick rescan (issue 11, fixed) |
| C3 | Apache's vulnerabilities | About 100 CVEs, including CVE-2021-41773 and CVE-2021-42013 with CVSS 9.8 | Pass | 100 CVEs, matching NVD's own count for 2.4.49 exactly; CVE-2021-41773 and CVE-2021-42013 both CVSS 9.8 |
| C4 | Apache's summary | Most severe CRITICAL, highest CVSS 9.8, KEV-listed CVEs listed first | Pass | CRITICAL, 9.8, 4 KEV-listed CVEs. CVE-2021-41773 is in KEV since 2021-11-03, with vector `CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H` and CWE-22. `sort=priority` lists all 4 KEV CVEs first |
| C4b | nginx (172.30.0.11) | About 6 CVEs, including CVE-2021-23017 | Pass | 6 CVEs including CVE-2021-23017 (CVSS 7.7) |
| C5 | `quiet-host` (172.30.0.13) | No open ports, severity NONE | Pass | No open ports, 0 CVEs; NONE, no CVSS, 0 KEV |
| C6 | Vulnerabilities page: filter by severity CRITICAL | Only critical items shown | Pass | 22 results, all CRITICAL |
| C7 | Vulnerabilities page: search `2021-41773` | Matching CVE shown | Pass | Exactly CVE-2021-41773 |
| C7b | Vulnerabilities page: "Known exploited (KEV)" filter | Only KEV-listed CVEs shown | Pass | 5 CVEs (4 Apache, 1 nginx), all KEV. The browser shows "Showing 5 of 5" |
| C8 | Redis (172.30.0.12) | Port 6379 open, service Redis 5.0.7 (this was missed before the extra-ports fix) | Pass after fix | Port 6379 open, service `redis`, Redis 5.0.7. Only 6 of 34 CVEs found at first; see issue 4 |

## D. Search, dashboard, AI risk, analytics

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| D1 | Top search bar: type `apache` | Dropdown shows the Apache asset and its CVEs | Pass | Dropdown shows the Apache asset, then CVE-2021-41773, CVE-2021-42013 and three more Apache CVEs |
| D2 | Pick a CVE from the dropdown | Vulnerabilities page opens filtered to that CVE | Pass | Opens `/app/vulnerabilities?q=CVE-2021-41773`; the table shows exactly that one CVE |
| D3 | Pick an asset from the dropdown | That asset's detail page opens | Pass | Opens `/app/assets/1` with the Apache host's details |
| D4 | Dashboard numbers | Match the Assets and Vulnerabilities pages | Pass | Re-run: 6 assets, 139 vulnerabilities, 5 known exploited, matching the lists; severity chart NONE 3, HIGH 1, CRITICAL 2; Priority Assets list Apache (4 KEV), nginx (1 KEV), then Redis (CVSS 9.9, no KEV). First run: API: 6 assets, 5 ports, 140 vulns (22/75/36/7), matching the lists. Browser (after G1): 5 assets, 5 ports, 22 critical, 3 assets at risk |
| D5 | AI Exploit Prediction page | Probabilities shown; out-of-scope CVEs have none; the KEV-listed Apache CVEs rank at or near the top | Pass | 127 of 139 CVEs have a prediction (12 are out of scope: published before 2016 or without a CVSS v3 vector). The top two are CVE-2021-41773 and CVE-2021-42013 (both KEV), at 2.4% each, about 5× the 0.49% base rate. Mean prediction is 1.4% for KEV CVEs and 0.4% for the rest. Apache ranks first among assets. The page shows the evaluation table (model 0.81, CVSS alone 0.74, EPSS 0.96) and the method |
| D5b | Old paths | `/ai/risk/summary` and `/dashboard/risk-distribution` are gone | Pass | Both return 404 |
| D6 | Analytics page | Charts render with the lab data, no errors | Pass | All 4 charts draw with lab data (vendor, OS, vulnerabilities over time, top CVEs); no console errors |

## E. Scheduled scans

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| E1 | Schedule a `quick` scan of `172.30.0.10` every 1 minute | Appears in the schedule list with a next-run time | Pass | Listed with `next_run_at` |
| E2 | Wait about 2 minutes | New scans appear in history, started by the schedule | Pass | Ran at 09:48:00 and 09:49:00, both completed; `last_run_at` updated |
| E3 | Delete the schedule | It disappears and no further scans start | Pass | Deleted; no scans started in the next 90 s. A `user` account is refused when creating a schedule (403) |
| E4 | Schedule a scan of `8.8.8.8` | Refused: outside the authorized networks | Pass | 403 "Target address is not authorized for scanning" |

## F. Reports

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| F1 | Download the security assessment PDF | Opens; summary numbers match the dashboard; charts and tables filled in | Pass | 3 pages; summary (6 assets, 5 ports, 140 vulns, 22 critical, 75 high) matches the dashboard; charts and tables filled in |
| F2 | Download the vulnerability report PDF | One card per vulnerability, most severe first | Pass | 31 pages, all 140 CVEs, most severe first (CVE-2025-49844, CVSS 9.9) |
| F3 | Download CSV and JSON | Files open and list the lab assets | Pass | Asset CSV/JSON list 6 assets; vulnerability CSV/JSON list 140 |
| F3b | Export columns (re-run) | CSVs show the standard measures | Pass | Asset CSV: Highest CVSS, Highest Severity, Known Exploited (CISA KEV). Vulnerability CSV adds KEV status and date, CVSS vector and CWE |
| F4 | Filenames | PDFs are named with today's date | Pass | `scanvas-assessment-2026-12-06.pdf`, `scanvas-vulnerabilities-2026-12-06.pdf`. CSV/JSON files have no date (`assets_report.csv`); see issue 7 |

## G. Housekeeping

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| G1 | Delete the `quiet-host` asset | Removed from Assets and the dashboard counts | Pass | Assets 6 → 5, dashboard total 5. A `user` account is refused when deleting (403) |
| G2 | Restart the lab backend (`docker compose restart backend`) and reload | Data is still there; scheduled scans resume | Pass | After restart: same 5 assets, 140 vulns; a schedule created before the restart fired after it |
| G3 | Browser console during the whole test | No errors (open with F12) | Pass | No console errors on any of the 11 pages or during search. The only errors logged were the expected 401/403 responses from the deliberate refusal tests (A2, A3, A4) |

## Issues found

The first three rows come from the dry run on 2026-12-03, before this checklist was handed over.

| # | Step | What happened | Severity | Fixed in commit |
|---|---|---|---|---|
| 1 | C3 | Apache 2.4.49 got 5 CVEs from 2007–2011 and none of its critical 2021 CVEs: NVD was asked for only 5 results, and returns the oldest first | High | Fixed (fetch all results, with paging) |
| 2 | C4b | nginx got 0 CVEs: Nmap reports vendor `igor_sysoev`, which NVD renamed to `f5` | High | Fixed (vendor alias) |
| 3 | C8 | Redis on port 6379 isn't detected by any scan mode (outside Nmap's top 1,000 ports) | Medium | Fixed (17 extra service ports added to TCP scans); confirm in the lab |
| 4 | C8 | Redis 5.0.7 got 6 CVEs; NVD has 34. Nmap reports vendor `redislabs`; NVD moved Redis to `redis` but left 6 older CVEs under `redislabs`, with no overlap between the two lists | High | Fixed (look up both vendor names and merge); confirmed in the lab: 34 CVEs, risk 72 → 100 |
| 5 | B2 | The backend's own uvicorn service has no version, so NVAS asks NVD for `cpe:2.3:a:encode:uvicorn:*:...`; NVD answers 404 to wildcard names. Harmless (logged as a warning, no CVEs) | Low | Not fixed |
| 6 | C2 | Ports don't store product/version; it appears only on each vulnerability row. A service with no CVEs shows no version anywhere | Low | Not fixed |
| 7 | F4 | CSV/JSON downloads have fixed names without a date (`assets_report.csv`), unlike the PDFs | Low | Not fixed |
| 8 | A5, D5 | Every `/ai/risk/*` request took 26–29 s with 140 vulnerabilities, so the dashboard, AI Risk, Vulnerabilities and asset pages sat on "Loading…" or showed zeros. The model was called once per vulnerability, and it was saved with `n_jobs=-1`, which starts a thread pool on every call (~0.25 s each) | High | Fixed (score all rows in one call; serve the model single-threaded): 27 s → 0.1 s, same scores |
| 9 | A4 | Logout was only a link to `/login`: the token stayed in the browser, so anyone at the same browser could reopen the app still logged in. The `/app` pages also had no login check | High (security) | Fixed (Logout clears the session; `/app` redirects to login without a token; a 401 from the API ends the session) |
| 10 | B7 | Scan history on the Live Scan page showed the current time for every scan (it read fields the API doesn't send), and all dates were off by the browser's UTC offset (the API sends UTC without a timezone) | Medium | Fixed (read `started_at`; treat API times as UTC) |
| 11 | C2 | A quick rescan (no OS detection) reset a known OS to "Unknown"; seen after the E1 schedule rescanned Apache | Medium | Fixed (a rescan only overwrites OS, MAC, vendor and hostname with values it actually found) |
| 12 | A3 | The Reports page reports success and failure with pop-up (toast) messages, but the component that displays them was never added to the app, so a refused download, and a successful one, showed nothing | Medium | Fixed (toast display added to the app root, following the dark/light theme); re-tested in the browser |
| 13 | D5 | The first AI request after a backend restart took about 8 s while the model loaded | Low | Fixed (model loaded at startup; first request 0.5 s) |
| 14 | C4, F1 | EPSS 0.99992 was shown as "100%" (app) and "100.0%" (PDF), which reads as a certainty | Low | Fixed (shown as ">99%" / ">99.9%") |
| 15 | D5 | The AI page's method card said the random sample was "drawn evenly across publication dates"; each period is sampled in proportion to its size | Low | Fixed (wording) |
| 16 | — | Found while reviewing the frontend after the re-run, not by the lab, which uses SQLite: sorts on CVSS, EPSS, publication date and highest CVSS put empty values first on PostgreSQL (production), so a CVE with no score would have been listed above the 9.8s, and an asset with no findings above Apache | Medium | Fixed (`nulls_last` on every such sort; a test checks the SQL generated for PostgreSQL) |
| 17 | — | The Vulnerabilities page's Export button did nothing, and the vulnerability CSV and JSON exports could not be downloaded from the app | Low | Fixed (the button downloads the vulnerability CSV; the Reports page offers both files, in priority order) |
| | | | | |
