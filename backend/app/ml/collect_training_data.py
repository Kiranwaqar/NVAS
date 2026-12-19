"""
Collects the training data for the exploitation-prediction model.

What the model learns: whether a CVE has been exploited in the real world.
The answer for every CVE comes from CISA's Known Exploited Vulnerabilities
(KEV) catalog, which lists vulnerabilities with confirmed, real-world
exploitation. NVD copies KEV status into each CVE record (the cisaExploitAdd
field), so the label and the model's inputs come from the same NVD record.
Nothing in the label is calculated or chosen by us.

Which CVEs: those published from 2016-01-01 that have a CVSS v3 vector.
NVD began scoring new CVEs with CVSS v3 in December 2015; it later added v3
scores to some older CVEs, mostly because they had been exploited. For an
older CVE, merely having a v3 score therefore gives away the answer, so the
model is limited to the period in which every CVE gets one routinely.

Sampling (a stratified case-control design): only about 0.5% of CVEs are in
KEV, so a plain random sample would contain very few exploited examples. We
take every KEV-listed CVE in scope, plus a random sample of all CVEs for the
non-exploited examples. That sample is spread over time: publication dates
are split into 120-day windows (the longest range NVD allows per query) and
each window is sampled in proportion to its number of CVEs, so every period
is represented as it is in NVD and the model cannot tell exploited from
non-exploited CVEs merely by when they were published. train_model.py
corrects the model's probabilities for the over-sampling of exploited CVEs,
using the KEV share of the in-scope population measured here.

Sources:
- NVD CVE API 2.0 (https://nvd.nist.gov/developers/vulnerabilities):
  CVE records, CVSS vectors, CWE, publication dates and KEV status.
- CISA KEV catalog (https://www.cisa.gov/known-exploited-vulnerabilities-catalog),
  via NVD's cisaExploitAdd field.
- FIRST EPSS (https://www.first.org/epss/): stored only to benchmark the
  model against; never used as a model input.

Set NVD_API_KEY to use NVD's higher rate limit (optional).

Run with:
    python -m app.ml.collect_training_data
"""

import csv
import gzip
import io
import json
import os
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from app.ml.features import SCOPE_START, in_scope, nvd_cvss3_vector, nvd_cwe

NVD_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
EPSS_BULK_URL = "https://epss.empiricalsecurity.com/epss_scores-current.csv.gz"

RANDOM_SEED = 42
TARGET_SAMPLE = 15000       # non-exploited examples to aim for, across all windows
SAMPLE_PAGE_SIZE = 200      # records per random page within a window
WINDOW_DAYS = 120           # NVD's maximum publication-date range per query
KEV_PAGE_SIZE = 2000

API_KEY = os.getenv("NVD_API_KEY")
# NVD allows 5 requests / 30 s without a key and 50 / 30 s with one.
REQUEST_DELAY_SECONDS = 1 if API_KEY else 6.5

DATA_DIR = Path(__file__).resolve().parent / "data"
OUTPUT_PATH = DATA_DIR / "training_data.csv"
METADATA_PATH = DATA_DIR / "training_data_metadata.json"

FIELDS = [
    "cve_id", "published", "cvss3_vector", "cwe",
    "cvss_score", "epss_score", "epss_percentile", "is_kev", "source",
]


def nvd_get(params):
    headers = {"apiKey": API_KEY} if API_KEY else {}
    for attempt in range(5):
        try:
            response = requests.get(NVD_URL, params=params, headers=headers, timeout=120)
            response.raise_for_status()
            time.sleep(REQUEST_DELAY_SECONDS)
            return response.json()
        except (requests.exceptions.RequestException, ValueError) as exc:
            wait = REQUEST_DELAY_SECONDS * (attempt + 2)
            print(f"[NVD] Request failed ({exc}); retrying in {wait:.0f}s...")
            time.sleep(wait)
    raise RuntimeError(f"NVD request kept failing: {params}")


def cvss3_base_score(cve):
    """CVSS v3.x base score (used only for the CVSS benchmark)."""

    metrics = cve.get("metrics", {}) or {}
    for source in ("cvssMetricV31", "cvssMetricV30"):
        for metric in metrics.get(source, []) or []:
            score = (metric.get("cvssData") or {}).get("baseScore")
            if score is not None:
                return float(score)
    return None


def to_row(cve, source):
    """A training row, or None if the CVE is outside the model's scope."""

    cvss3 = nvd_cvss3_vector(cve)
    published = cve.get("published", "")
    if not in_scope(cvss3, published):
        return None
    return {
        "cve_id": cve["id"],
        "published": published,
        "cvss3_vector": cvss3,
        "cwe": nvd_cwe(cve) or "",
        "cvss_score": cvss3_base_score(cve),
        "is_kev": int(bool(cve.get("cisaExploitAdd"))),
        "source": source,
    }


def fetch_kev_cves():
    """Every CVE NVD marks as being in CISA's KEV catalog (in scope only)."""

    rows, start, total = {}, 0, None
    while total is None or start < total:
        page = nvd_get({"hasKev": "", "resultsPerPage": KEV_PAGE_SIZE, "startIndex": start})
        total = page.get("totalResults", 0)
        items = page.get("vulnerabilities", [])
        for item in items:
            row = to_row(item.get("cve", {}), "kev")
            if row:
                rows[row["cve_id"]] = row
        print(f"[NVD] KEV: {start + len(items)}/{total} read, {len(rows)} in scope")
        if not items:
            break
        start += len(items)
    return rows, total


def publication_windows(end):
    start = datetime.fromisoformat(SCOPE_START).replace(tzinfo=timezone.utc)
    windows = []
    while start < end:
        stop = min(start + timedelta(days=WINDOW_DAYS), end)
        windows.append((start, stop))
        start = stop
    return windows


def _window_params(start, stop):
    fmt = "%Y-%m-%dT%H:%M:%S.000"
    return {"noRejected": "", "pubStartDate": start.strftime(fmt), "pubEndDate": stop.strftime(fmt)}


def fetch_stratified_sample(rng, end):
    """
    Random CVEs from every 120-day publication window, in proportion to the
    number of CVEs NVD has in each window.
    """

    windows = publication_windows(end)
    counts = []
    for i, (start, stop) in enumerate(windows, 1):
        total = nvd_get({**_window_params(start, stop), "resultsPerPage": 1})["totalResults"]
        counts.append(total)
        print(f"[NVD] Window {i}/{len(windows)} {start:%Y-%m-%d}: {total} CVEs")

    population = sum(counts)
    rows, read, in_scope_read = {}, 0, 0
    for (start, stop), total in zip(windows, counts):
        if not total:
            continue
        wanted = max(1, round(TARGET_SAMPLE * total / population))
        pages = max(1, round(wanted / SAMPLE_PAGE_SIZE))
        size = min(SAMPLE_PAGE_SIZE, total)
        offsets = sorted({rng.randrange(0, max(1, total - size + 1)) for _ in range(pages)})
        for offset in offsets:
            page = nvd_get({**_window_params(start, stop), "resultsPerPage": size,
                            "startIndex": offset})
            for item in page.get("vulnerabilities", []):
                read += 1
                row = to_row(item.get("cve", {}), "random")
                if row:
                    in_scope_read += 1
                    rows[row["cve_id"]] = row
        print(f"[NVD] Sampled {start:%Y-%m-%d}: {len(rows)} in-scope CVEs so far")

    return rows, {
        "windows": len(windows),
        "population_cves": population,
        "sample_records_read": read,
        "sample_records_in_scope": in_scope_read,
    }


def fetch_epss_bulk():
    print("[EPSS] Downloading the daily EPSS scores from FIRST...")
    response = requests.get(EPSS_BULK_URL, timeout=120)
    response.raise_for_status()

    scores = {}
    with gzip.open(io.BytesIO(response.content), mode="rt") as f:
        header = next(f, "")  # "#model_version:...,score_date:..."
        for row in csv.DictReader(f):
            try:
                scores[row["cve"]] = (float(row["epss"]), float(row["percentile"]))
            except (KeyError, ValueError):
                continue
    print(f"[EPSS] {len(scores)} CVEs scored ({header.strip().lstrip('#')})")
    return scores, header.strip().lstrip("#")


def main():
    rng = random.Random(RANDOM_SEED)
    collected_at = datetime.now(timezone.utc).replace(microsecond=0)

    kev_rows, kev_total = fetch_kev_cves()
    sample_rows, sample_info = fetch_stratified_sample(rng, collected_at)
    epss, epss_version = fetch_epss_bulk()

    # Every in-scope KEV CVE is an exploited example; the stratified sample
    # supplies the non-exploited ones (a KEV CVE drawn at random stays exploited).
    rows = dict(sample_rows)
    rows.update(kev_rows)

    for row in rows.values():
        score = epss.get(row["cve_id"])
        row["epss_score"], row["epss_percentile"] = score if score else ("", "")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(sorted(rows.values(), key=lambda r: r["cve_id"]))

    share_in_scope = sample_info["sample_records_in_scope"] / sample_info["sample_records_read"]
    metadata = {
        "collected_at": collected_at.isoformat(),
        "random_seed": RANDOM_SEED,
        "scope": f"CVEs published from {SCOPE_START} with a CVSS v3 vector",
        "nvd_kev_cves": kev_total,
        "kev_cves_in_scope": len(kev_rows),
        "publication_windows": sample_info["windows"],
        "nvd_cves_published_in_scope_period": sample_info["population_cves"],
        "sample_records_read": sample_info["sample_records_read"],
        "sample_records_in_scope": sample_info["sample_records_in_scope"],
        "sample_kev": sum(r["is_kev"] for r in sample_rows.values()),
        # Share of the period's CVEs that have a CVSS v3 vector, from the sample.
        "share_in_scope": round(share_in_scope, 6),
        "epss_model": epss_version,
        "sources": {
            "cves_cvss_cwe_kev": "NVD CVE API 2.0",
            "kev": "CISA Known Exploited Vulnerabilities catalog (via NVD cisaExploitAdd)",
            "epss_benchmark": "FIRST EPSS daily scores",
        },
    }
    with open(METADATA_PATH, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    exploited = sum(r["is_kev"] for r in rows.values())
    print(f"\n[DONE] {len(rows)} CVEs written to {OUTPUT_PATH} ({exploited} exploited)")
    print(f"[DONE] Collection details written to {METADATA_PATH}")


if __name__ == "__main__":
    main()
