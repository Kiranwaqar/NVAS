"""
Model inputs for the exploitation-prediction model, shared by training
(train_model.py) and live predictions (services/exploit_prediction_service.py)
so both always build exactly the same features.

Scope: CVEs published from 2016-01-01 that have a CVSS v3 vector. NVD began
scoring new CVEs with CVSS v3 in December 2015 and later added v3 scores to
some older CVEs, mostly ones that had been exploited, so for older CVEs the
mere presence of a v3 score would give the answer away. CVEs outside the
scope get no prediction.

Inputs, all from the CVE's official NVD record:
- The eight CVSS v3.x base metrics, read from the vector string (FIRST,
  "CVSS v3.1 Specification Document", section 2): attack vector, attack
  complexity, privileges required, user interaction, scope, and
  confidentiality / integrity / availability impact.
- The CWE weakness type NVD assigned (MITRE Common Weakness Enumeration).

Deliberately NOT used:
- The base score: it is a fixed function of the metrics above.
- Publication date / age: the training sample is drawn in date windows, and
  a fine-grained date could let the model learn the sampling, not exploitation.
- NVD's cisaExploitAdd / cisaActionDue fields: they *are* the KEV label.
- NVD references: NVD links the CISA KEV entry once a CVE is listed.
- EPSS: it is itself a model of exploitation, kept as the benchmark instead.
"""

import math
from datetime import datetime, timezone

SCOPE_START = "2016-01-01"

# Metric values ordered from least to most favourable to an attacker, as the
# specification defines them. Missing metrics become NaN.
CVSS3_METRICS = {
    "AV": {"P": 0, "L": 1, "A": 2, "N": 3},
    "AC": {"H": 0, "L": 1},
    "PR": {"H": 0, "L": 1, "N": 2},
    "UI": {"R": 0, "N": 1},
    "S": {"U": 0, "C": 1},
    "C": {"N": 0, "L": 1, "H": 2},
    "I": {"N": 0, "L": 1, "H": 2},
    "A": {"N": 0, "L": 1, "H": 2},
}

FEATURE_NAMES = [f"cvss3_{m}" for m in CVSS3_METRICS] + ["cwe"]
CWE_FEATURE_INDEX = FEATURE_NAMES.index("cwe")

# NVD's placeholders for "no specific CWE" are treated as missing.
CWE_PLACEHOLDERS = {"NVD-CWE-Other", "NVD-CWE-noinfo"}

NAN = float("nan")
_SCOPE_START = datetime.fromisoformat(SCOPE_START).replace(tzinfo=timezone.utc)


def cvss3_features(vector):
    """CVSS v3.x vector string -> one number per base metric (NaN when absent)."""

    values = {}
    if vector and vector.startswith("CVSS:3"):
        for part in vector.split("/")[1:]:
            key, _, value = part.partition(":")
            values[key] = value

    return [
        float(scale[values[name]]) if values.get(name) in scale else NAN
        for name, scale in CVSS3_METRICS.items()
    ]


def _parse_date(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def in_scope(cvss3_vector, published):
    """True if the model can predict this CVE: v3 vector and published from 2016."""

    if any(math.isnan(v) for v in cvss3_features(cvss3_vector)):
        return False
    published_at = _parse_date(published)
    return published_at is not None and published_at >= _SCOPE_START


def build_features(cvss3_vector, cwe_id, cwe_codes):
    """
    One row of model input.

    cwe_codes maps the CWE IDs the model knows to integer codes (saved with
    the model). Placeholders and missing CWEs become NaN; any other CWE gets
    the shared "other" code.
    """

    if not cwe_id or cwe_id in CWE_PLACEHOLDERS:
        cwe = NAN
    else:
        cwe = float(cwe_codes.get(cwe_id, cwe_codes["__other__"]))

    return cvss3_features(cvss3_vector) + [cwe]


# ---------------------------------------------------------------------------
# Reading fields out of an NVD CVE record (NVD CVE API 2.0 format)
# ---------------------------------------------------------------------------

def _first_vector(metrics, sources):
    for source in sources:
        for metric in metrics.get(source, []) or []:
            vector = (metric.get("cvssData") or {}).get("vectorString")
            if vector:
                return vector
    return None


def nvd_cvss3_vector(cve):
    return _first_vector(cve.get("metrics", {}) or {}, ("cvssMetricV31", "cvssMetricV30"))


def nvd_cvss2_vector(cve):
    """Stored for display; not a model input."""
    return _first_vector(cve.get("metrics", {}) or {}, ("cvssMetricV2",))


def nvd_cwe(cve):
    """NVD's own (Primary) CWE if it gave one, else the first one listed."""

    weaknesses = cve.get("weaknesses", []) or []
    ordered = sorted(weaknesses, key=lambda w: w.get("type") != "Primary")
    for weakness in ordered:
        for description in weakness.get("description", []) or []:
            value = description.get("value")
            if value and value not in CWE_PLACEHOLDERS:
                return value
    return None


def nvd_kev_date_added(cve):
    """Date CISA added the CVE to the KEV catalog, as NVD reports it, or None."""

    return cve.get("cisaExploitAdd") or None
