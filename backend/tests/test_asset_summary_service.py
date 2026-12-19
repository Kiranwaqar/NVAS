"""Per-asset vulnerability summary (app/services/asset_summary_service.py).

No formula: the asset records its highest CVSS base score, its most severe
CVSS qualitative rating, and how many of its vulnerabilities are in CISA KEV.
"""

import unittest

from app.models.asset import Asset
from app.models.vulnerability import Vulnerability
from app.services.asset_summary_service import (
    SEVERITY_ORDER,
    severity_rank,
    update_asset_summary,
)

from tests.db_helpers import make_test_session


class SeverityRankTests(unittest.TestCase):
    def test_follows_the_cvss_rating_scale(self):
        self.assertEqual(SEVERITY_ORDER, ["NONE", "LOW", "MEDIUM", "HIGH", "CRITICAL"])
        self.assertLess(severity_rank("LOW"), severity_rank("MEDIUM"))
        self.assertLess(severity_rank("HIGH"), severity_rank("CRITICAL"))

    def test_is_case_insensitive_and_unknown_ranks_as_none(self):
        self.assertEqual(severity_rank("critical"), severity_rank("CRITICAL"))
        self.assertEqual(severity_rank("UNKNOWN"), 0)
        self.assertEqual(severity_rank(None), 0)


class AssetSummaryTests(unittest.TestCase):
    def setUp(self):
        self.db = make_test_session()
        self.asset = Asset(ip_address="10.0.0.5", hostname="host",
                           highest_cvss=5.0, highest_severity="MEDIUM", known_exploited_count=3)
        self.db.add(self.asset)
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def _add(self, **fields):
        self.db.add(Vulnerability(asset_id=self.asset.id, **fields))
        self.db.commit()

    def _summary(self):
        update_asset_summary(self.asset.id, self.db)
        self.db.refresh(self.asset)
        return (self.asset.highest_cvss, self.asset.highest_severity,
                self.asset.known_exploited_count)

    def test_asset_without_vulnerabilities_is_reset(self):
        self.assertEqual(self._summary(), (None, "NONE", 0))

    def test_reports_the_highest_cvss_and_most_severe_rating(self):
        self._add(cve_id="CVE-1", cvss_score=6.1, severity="MEDIUM")
        self._add(cve_id="CVE-2", cvss_score=9.8, severity="CRITICAL")
        self._add(cve_id="CVE-3", cvss_score=2.0, severity="low")
        self.assertEqual(self._summary(), (9.8, "CRITICAL", 0))

    def test_nothing_is_added_up(self):
        # Many HIGH findings stay HIGH: there is no count-based score to push it up.
        for i in range(20):
            self._add(cve_id=f"CVE-{i}", cvss_score=7.5, severity="HIGH")
        self.assertEqual(self._summary(), (7.5, "HIGH", 0))

    def test_v2_only_cve_keeps_nvds_rating(self):
        # CVSS v2 has no CRITICAL rating; NVD rates a v2 10.0 as HIGH.
        self._add(cve_id="CVE-2011-2523", cvss_score=10.0, severity="HIGH")
        self.assertEqual(self._summary(), (10.0, "HIGH", 0))

    def test_counts_known_exploited_vulnerabilities(self):
        self._add(cve_id="CVE-1", cvss_score=9.8, severity="CRITICAL", kev_date_added="2022-03-25")
        self._add(cve_id="CVE-2", cvss_score=5.3, severity="MEDIUM", kev_date_added="2023-01-10")
        self._add(cve_id="CVE-3", cvss_score=7.5, severity="HIGH")
        self.assertEqual(self._summary(), (9.8, "CRITICAL", 2))

    def test_missing_scores_and_severities(self):
        self._add(cve_id="CVE-1", cvss_score=None, severity=None)
        self.assertEqual(self._summary(), (None, "NONE", 0))

    def test_only_this_assets_vulnerabilities_count(self):
        other = Asset(ip_address="10.0.0.6")
        self.db.add(other)
        self.db.commit()
        self.db.add(Vulnerability(asset_id=other.id, cve_id="CVE-X", cvss_score=10.0,
                                  severity="CRITICAL", kev_date_added="2022-01-01"))
        self.db.commit()
        self.assertEqual(self._summary(), (None, "NONE", 0))

    def test_unknown_asset_is_ignored(self):
        self.assertIsNone(update_asset_summary(9999, self.db))


if __name__ == "__main__":
    unittest.main()
