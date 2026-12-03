# End-to-end test checklist

Run this against the [practice lab](README.md), logged in as the lab admin unless a step says otherwise. For each step, record **Pass** or **Fail** and notes on anything unexpected (screenshots help). A filled-in copy works as test evidence for the final submission.

Tester: ____________  Date: ____________  Commit: ____________

## A. Accounts and access

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| A1 | Register a second account (`labviewer`) on the sign-up page | Account created; can log in | | |
| A2 | Log in as `labviewer` and try to start a scan of `172.30.0.10` | Refused: administrator required | | |
| A3 | As `labviewer`, try to download a report | Refused: administrator required | | |
| A4 | Log out, then open http://localhost:8080/app/dashboard directly | Redirected to login, or no data shown | | |
| A5 | Log in as `labadmin` | Dashboard loads | | |

## B. Scanning

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| B1 | Live Scan: `quick` scan of `172.30.0.10` | Scan starts, then completes with 1 host | | |
| B2 | Live Scan: `standard` scan of `172.30.0.0/24` | Completes in about 1–2 minutes with 6 hosts: the 4 targets, the backend (172.30.0.5) and Docker's gateway (172.30.0.1) | | |
| B3 | Scan `8.8.8.8` | Refused: outside the authorized networks | | |
| B4 | Scan `172.30.0.0/16` | Refused: range too large / not authorized | | |
| B5 | Start 6 scans within one minute | The 6th is refused (rate limit, 5 per minute) | | |
| B6 | Re-run the `172.30.0.0/24` scan | No duplicate assets; last-seen times update | | |
| B7 | Scan history shows every scan with its status | Completed / failed / refused scans are listed correctly | | |

## C. Assets and vulnerabilities

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| C1 | Assets page lists the discovered hosts | IPs, hostnames, open ports and risk levels shown | | |
| C2 | Open `172.30.0.10` (Apache) | Port 80 open, service `http`, product Apache httpd 2.4.49 | | |
| C3 | Apache's vulnerabilities | About 100 CVEs, including CVE-2021-41773 and CVE-2021-42013 with CVSS 9.8 | | |
| C4 | Apache's risk level | CRITICAL | | |
| C4b | nginx (172.30.0.11) | About 6 CVEs, including CVE-2021-23017 | | |
| C5 | `quiet-host` (172.30.0.13) | No open ports, LOW risk | | |
| C6 | Vulnerabilities page: filter by severity CRITICAL | Only critical items shown | | |
| C7 | Vulnerabilities page: search `2021-41773` | Matching CVE shown | | |
| C8 | Redis (172.30.0.12) | Port 6379 open, service Redis 5.0.7 (this was missed before the extra-ports fix) | | |

## D. Search, dashboard, AI risk, analytics

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| D1 | Top search bar: type `apache` | Dropdown shows the Apache asset and its CVEs | | |
| D2 | Pick a CVE from the dropdown | Vulnerabilities page opens filtered to that CVE | | |
| D3 | Pick an asset from the dropdown | That asset's detail page opens | | |
| D4 | Dashboard numbers | Match the Assets and Vulnerabilities pages | | |
| D5 | AI Risk page | Scores shown; Apache ranks at or near the top | | |
| D6 | Analytics page | Charts render with the lab data, no errors | | |

## E. Scheduled scans

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| E1 | Schedule a `quick` scan of `172.30.0.10` every 1 minute | Appears in the schedule list with a next-run time | | |
| E2 | Wait about 2 minutes | New scans appear in history, started by the schedule | | |
| E3 | Delete the schedule | It disappears and no further scans start | | |
| E4 | Schedule a scan of `8.8.8.8` | Refused: outside the authorized networks | | |

## F. Reports

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| F1 | Download the security assessment PDF | Opens; summary numbers match the dashboard; charts and tables filled in | | |
| F2 | Download the vulnerability report PDF | One card per vulnerability, most severe first | | |
| F3 | Download CSV and JSON | Files open and list the lab assets | | |
| F4 | Filenames | PDFs are named with today's date | | |

## G. Housekeeping

| # | Step | Expected | Result | Notes |
|---|---|---|---|---|
| G1 | Delete the `quiet-host` asset | Removed from Assets and the dashboard counts | | |
| G2 | Restart the lab backend (`docker compose restart backend`) and reload | Data is still there; scheduled scans resume | | |
| G3 | Browser console during the whole test | No errors (open with F12) | | |

## Issues found

The first three rows come from the dry run on 2026-12-03, before this checklist was handed over.

| # | Step | What happened | Severity | Fixed in commit |
|---|---|---|---|---|
| 1 | C3 | Apache 2.4.49 got 5 CVEs from 2007–2011 and none of its critical 2021 CVEs: NVD was asked for only 5 results, and returns the oldest first | High | Fixed (fetch all results, with paging) |
| 2 | C4b | nginx got 0 CVEs: Nmap reports vendor `igor_sysoev`, which NVD renamed to `f5` | High | Fixed (vendor alias) |
| 3 | C8 | Redis on port 6379 isn't detected by any scan mode (outside Nmap's top 1,000 ports) | Medium | Fixed (17 extra service ports added to TCP scans); confirm in the lab |
| | | | | |
