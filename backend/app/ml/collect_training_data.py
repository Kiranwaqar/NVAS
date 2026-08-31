"""
Collects real vulnerability data to train the AI risk model on.

cvss_score, severity, epss_score and epss_percentile below are all real,
live values pulled from the same official sources this app already uses
in `app/services/vulnerability_service.py` (NVD for CVSS/severity, FIRST.org
for EPSS) -- nothing in this file is fabricated. There is no publicly
available "true risk score" dataset for any vulnerability (that concept
doesn't exist anywhere), so the *target* label used in train_model.py is
necessarily formula-derived from these real features. That's documented
in train_model.py, not here.

Run with:
    python -m app.ml.collect_training_data
"""

import csv
import gzip
import io
import time
from pathlib import Path

import requests

NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
EPSS_BULK_URL = "https://epss.empiricalsecurity.com/epss_scores-current.csv.gz"

RESULTS_PER_PAGE = 2000
PAGES = 5
REQUEST_DELAY_SECONDS = 7  # stay under NVD's unauthenticated ~5-req/30s limit

OUTPUT_PATH = Path(__file__).resolve().parent / "data" / "training_data.csv"


def extract_cvss(cve):
    """Same v3.1 > v3.0 > v2 priority as vulnerability_service.extract_cvss."""
    metrics = cve.get("metrics", {})
    for source in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        metric_list = metrics.get(source, [])
        if not metric_list:
            continue
        try:
            metric = metric_list[0]
            cvss_data = metric.get("cvssData", {})
            cvss_score = float(cvss_data.get("baseScore", 0.0))
            severity = (
                cvss_data.get("baseSeverity")
                or metric.get("baseSeverity")
                or "UNKNOWN"
            )
            return cvss_score, severity.upper()
        except (TypeError, ValueError, AttributeError):
            continue
    return 0.0, "UNKNOWN"


def fetch_nvd_cves():
    """Page through NVD's public CVE API, collecting real CVSS/severity per CVE."""
    records = {}

    for page in range(PAGES):
        start_index = page * RESULTS_PER_PAGE
        print(f"[NVD] Fetching page {page + 1}/{PAGES} (startIndex={start_index})...")

        try:
            response = requests.get(
                NVD_URL,
                params={"resultsPerPage": RESULTS_PER_PAGE, "startIndex": start_index},
                timeout=30,
            )
            response.raise_for_status()
        except requests.exceptions.RequestException as exc:
            print(f"[NVD] Request failed on page {page + 1}: {exc}")
            break

        vulnerabilities = response.json().get("vulnerabilities", [])
        if not vulnerabilities:
            print("[NVD] No more results.")
            break

        for item in vulnerabilities:
            cve = item.get("cve", {})
            cve_id = cve.get("id")
            if not cve_id:
                continue

            cvss_score, severity = extract_cvss(cve)
            if cvss_score <= 0 or severity == "UNKNOWN":
                continue

            records[cve_id] = {
                "cve_id": cve_id,
                "cvss_score": cvss_score,
                "severity": severity,
            }

        print(f"[NVD] Collected {len(records)} usable CVEs so far.")

        if page < PAGES - 1:
            time.sleep(REQUEST_DELAY_SECONDS)

    return records


def fetch_epss_bulk():
    """Download FIRST.org's official EPSS bulk CSV, indexed by CVE ID."""
    print("[EPSS] Downloading bulk EPSS scores from FIRST.org...")

    response = requests.get(EPSS_BULK_URL, timeout=60)
    response.raise_for_status()

    epss_by_cve = {}

    with gzip.open(io.BytesIO(response.content), mode="rt") as f:
        next(f, None)  # skip the "#model_version:...,score_date:..." comment line
        reader = csv.DictReader(f)
        for row in reader:
            try:
                epss_by_cve[row["cve"]] = {
                    "epss_score": float(row["epss"]),
                    "epss_percentile": float(row["percentile"]),
                }
            except (KeyError, ValueError):
                continue

    print(f"[EPSS] Indexed {len(epss_by_cve)} CVEs.")
    return epss_by_cve


def main():
    nvd_records = fetch_nvd_cves()
    epss_by_cve = fetch_epss_bulk()

    joined = []
    for cve_id, record in nvd_records.items():
        epss = epss_by_cve.get(cve_id)
        if not epss:
            continue
        joined.append({**record, **epss})

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["cve_id", "cvss_score", "severity", "epss_score", "epss_percentile"],
        )
        writer.writeheader()
        writer.writerows(joined)

    print(f"\n[DONE] Wrote {len(joined)} real, joined CVE records to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
