"""
Collects real vulnerability data to train the AI risk model on.

cvss_score, severity, epss_score and epss_percentile below are all real,
live values pulled from the same official sources this app already uses
in `app/services/vulnerability_service.py` (NVD for CVSS/severity, FIRST.org
for EPSS). is_kev is also real: whether the CVE appears in CISA's Known
Exploited Vulnerabilities catalog -- a government-maintained list of CVEs
with *confirmed* real-world exploitation, not an estimate. There's still no
public dataset of "the correct risk score, 0-100" for a CVE (that number is
inherently context-dependent -- which asset, how exposed, etc. -- so it
can't be a fixed universal value), which is why train_model.py still builds
its training *target* from a documented formula. But the features feeding
that model, is_kev included, are all real. That distinction is documented
in train_model.py.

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
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"

RESULTS_PER_PAGE = 2000
PAGES = 5
REQUEST_DELAY_SECONDS = 7  # stay under NVD's unauthenticated ~5-req/30s limit

DATA_DIR = Path(__file__).resolve().parent / "data"
OUTPUT_PATH = DATA_DIR / "training_data.csv"
KEV_OUTPUT_PATH = DATA_DIR / "kev_catalog.csv"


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

        response = None
        for attempt in range(2):
            try:
                response = requests.get(
                    NVD_URL,
                    params={"resultsPerPage": RESULTS_PER_PAGE, "startIndex": start_index},
                    timeout=30,
                )
                response.raise_for_status()
                break
            except requests.exceptions.RequestException as exc:
                print(f"[NVD] Request failed on page {page + 1} (attempt {attempt + 1}): {exc}")
                if attempt == 0:
                    time.sleep(REQUEST_DELAY_SECONDS)

        if response is None:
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


def fetch_nvd_details_for_kev_sample(kev_ids, sample_size=100):
    """
    Looks up NVD's real CVSS/severity for a sample of confirmed KEV CVEs
    directly, by ID. The general sweep above starts from NVD's oldest CVEs
    and rarely overlaps with the actively-exploited KEV list, so without
    this, the training set would end up with ~zero real KEV-confirmed
    examples -- making any KEV-based validation meaningless. Rate-limited
    the same way as the general sweep (one CVE per request, no batch
    lookup exists in NVD's API).
    """
    sample = sorted(kev_ids)[:sample_size]
    print(f"[NVD] Fetching {len(sample)} confirmed-KEV CVEs directly by ID...")

    records = {}
    for i, cve_id in enumerate(sample):
        try:
            response = requests.get(NVD_URL, params={"cveId": cve_id}, timeout=20)
            response.raise_for_status()
            vulnerabilities = response.json().get("vulnerabilities", [])
            if vulnerabilities:
                cve = vulnerabilities[0].get("cve", {})
                cvss_score, severity = extract_cvss(cve)
                if cvss_score > 0 and severity != "UNKNOWN":
                    records[cve_id] = {
                        "cve_id": cve_id,
                        "cvss_score": cvss_score,
                        "severity": severity,
                    }
        except requests.exceptions.RequestException as exc:
            print(f"[NVD] KEV lookup failed for {cve_id}: {exc}")

        if (i + 1) % 10 == 0:
            print(f"[NVD] ...{i + 1}/{len(sample)} KEV CVEs looked up ({len(records)} usable)")

        if i < len(sample) - 1:
            time.sleep(REQUEST_DELAY_SECONDS)

    print(f"[NVD] Got real CVSS/severity for {len(records)} confirmed-KEV CVEs.")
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


def fetch_kev_catalog():
    """
    Downloads CISA's Known Exploited Vulnerabilities catalog: CVEs with
    *confirmed* real-world exploitation, not an estimate. Real ground truth,
    government-maintained.
    """
    print("[KEV] Downloading CISA Known Exploited Vulnerabilities catalog...")

    response = requests.get(KEV_URL, timeout=30)
    response.raise_for_status()

    data = response.json()
    kev_ids = {
        item["cveID"]
        for item in data.get("vulnerabilities", [])
        if item.get("cveID")
    }

    print(f"[KEV] {len(kev_ids)} confirmed-exploited CVEs in the catalog.")
    return kev_ids


def main():
    kev_ids = fetch_kev_catalog()
    nvd_records = fetch_nvd_cves()

    kev_nvd_records = fetch_nvd_details_for_kev_sample(kev_ids, sample_size=100)
    nvd_records.update(kev_nvd_records)  # guarantee real KEV coverage in the dataset

    epss_by_cve = fetch_epss_bulk()

    joined = []
    for cve_id, record in nvd_records.items():
        epss = epss_by_cve.get(cve_id)
        if not epss:
            continue
        joined.append({**record, **epss, "is_kev": int(cve_id in kev_ids)})

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with open(OUTPUT_PATH, "w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "cve_id", "cvss_score", "severity", "epss_score", "epss_percentile", "is_kev",
            ],
        )
        writer.writeheader()
        writer.writerows(joined)

    kev_in_training = sum(row["is_kev"] for row in joined)
    print(
        f"\n[DONE] Wrote {len(joined)} real, joined CVE records to {OUTPUT_PATH} "
        f"({kev_in_training} confirmed-exploited)"
    )

    # Save the KEV catalog separately too, so the serving layer can check
    # is_kev for newly-scanned CVEs that weren't in this training run.
    with open(KEV_OUTPUT_PATH, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["cve_id"])
        for cve_id in sorted(kev_ids):
            writer.writerow([cve_id])

    print(f"[DONE] Wrote {len(kev_ids)} KEV CVE IDs to {KEV_OUTPUT_PATH}")


if __name__ == "__main__":
    main()
