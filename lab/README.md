# NVAS practice lab

A self-contained network for end-to-end testing NVAS without scanning any real network. Docker creates a private virtual network (`172.30.0.0/24`) on your own machine with a few deliberately outdated servers, and runs the NVAS backend inside the same network. Nothing outside your machine can reach the lab, and the lab backend may only scan the lab range.

| Host | IP | What it runs | Expected result |
|---|---|---|---|
| `web-apache` | 172.30.0.10 | Apache httpd 2.4.49 | ~100 CVEs, most severe CRITICAL, including CVE-2021-41773 and CVE-2021-42013 (both in CISA KEV) |
| `web-nginx` | 172.30.0.11 | nginx 1.18.0 | ~6 CVEs (e.g. CVE-2021-23017) |
| `cache-redis` | 172.30.0.12 | Redis 5.0.7 | Port 6379 open; ~34 CVEs (NVD lists them under two vendor names, both looked up) |
| `quiet-host` | 172.30.0.13 | Nothing listening | Discovered, no open ports, no findings (severity NONE) |
| `backend` | 172.30.0.5 | The NVAS API | Also shows up in network scans, since it's on the network too |
| (gateway) | 172.30.0.1 | Docker's virtual router | Also shows up in network scans; this is normal |

A full `standard` scan of `172.30.0.0/24` takes about a minute for Nmap, plus up to a minute for the CVE lookups.

**Found with this lab:** Nmap's top 1,000 ports don't include Redis's 6379, so the first dry run missed Redis entirely. Every TCP scan mode now also checks a short list of well-known service ports outside the top 1,000 (databases, caches, message brokers, Docker and Kubernetes APIs). That's 17 extra ports per host. Step C8 of the checklist confirms it.

## Requirements

- Docker Desktop, running
- Node.js 20+ (for the frontend)
- About 3 GB of free disk space and an internet connection the first time (to download images and look up CVEs from NVD)

## 1. Start the lab

```powershell
cd lab
docker compose up -d --build
```

The first run takes several minutes. Check that everything is up:

```powershell
docker compose ps
```

## 2. Create an admin account in the lab

The lab has its own empty database. Admins are needed to start scans:

```powershell
docker compose exec backend python -m app.create_admin labadmin --email labadmin@example.com
```

Enter a password of at least 12 characters when prompted.

## 3. Start the frontend against the lab

In another terminal:

```powershell
cd frontend
$env:VITE_API_URL = "http://localhost:8000"
npm run dev
```

Open http://localhost:8080 and log in as `labadmin`.

## 4. Run the end-to-end test

Work through [E2E_CHECKLIST.md](E2E_CHECKLIST.md) and note anything that doesn't behave as expected.

## 5. Stop or reset

```powershell
docker compose down      # stop; keeps the lab database
docker compose down -v   # stop and delete the lab database too
```

## Notes

- **These targets really are vulnerable.** They are only reachable inside Docker's private network, and the backend's port is bound to `127.0.0.1`, so other machines can't reach it. Don't publish the target containers' ports.
- **Vulnerability lookups use the public NVD and FIRST.org APIs.** Without an NVD API key, NVD allows about 5 requests per 30 seconds, so scans with many services can take a while to fill in CVEs.
- **To rebuild after backend code changes**, run `docker compose up -d --build backend`.
