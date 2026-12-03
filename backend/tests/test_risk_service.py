"""Rule-based per-asset risk score (app/services/risk_service.py).

Formula: highest CVSS (0-10) -> 0-60 points, average EPSS (0-1) -> 0-25 points,
plus 8/5/2/0.5 points per CRITICAL/HIGH/MEDIUM/LOW finding, capped at 100.
"""

import unittest

from app.models.asset import Asset
from app.models.vulnerability import Vulnerability
from app.services.risk_service import calculate_asset_risk, determine_risk_level

from tests.db_helpers import make_test_session


class RiskLevelTests(unittest.TestCase):
    def test_thresholds(self):
        cases = [
            (0, "LOW"), (19.99, "LOW"),
            (20, "MEDIUM"), (39.99, "MEDIUM"),
            (40, "HIGH"), (69.99, "HIGH"),
            (70, "CRITICAL"), (100, "CRITICAL"),
        ]
        for score, level in cases:
            self.assertEqual(determine_risk_level(score), level, score)


class AssetRiskTests(unittest.TestCase):
    def setUp(self):
        self.db = make_test_session()
        self.asset = Asset(ip_address="10.0.0.5", hostname="host", risk_score=55.0, risk_level="HIGH")
        self.db.add(self.asset)
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def _add(self, **fields):
        self.db.add(Vulnerability(asset_id=self.asset.id, **fields))
        self.db.commit()

    def _risk(self):
        calculate_asset_risk(self.asset.id, self.db)
        self.db.refresh(self.asset)
        return self.asset.risk_score, self.asset.risk_level

    def test_asset_without_vulnerabilities_is_reset_to_zero(self):
        self.assertEqual(self._risk(), (0.0, "LOW"))

    def test_single_critical_vulnerability(self):
        # 9.8/10*60 = 58.8, 0.5*25 = 12.5, 1 critical = 8  ->  79.3
        self._add(cve_id="CVE-1", cvss_score=9.8, epss_score=0.5, severity="CRITICAL")
        self.assertEqual(self._risk(), (79.3, "CRITICAL"))

    def test_uses_highest_cvss_and_average_epss(self):
        # max CVSS 6.0 -> 36, avg EPSS (0.2+0.0)/2 = 0.1 -> 2.5, medium 2 + low 0.5  ->  41.0
        self._add(cve_id="CVE-1", cvss_score=6.0, epss_score=0.2, severity="MEDIUM")
        self._add(cve_id="CVE-2", cvss_score=2.0, epss_score=0.0, severity="low")
        self.assertEqual(self._risk(), (41.0, "HIGH"))

    def test_score_is_capped_at_100(self):
        for i in range(10):
            self._add(cve_id=f"CVE-{i}", cvss_score=10.0, epss_score=1.0, severity="CRITICAL")
        self.assertEqual(self._risk(), (100.0, "CRITICAL"))

    def test_out_of_range_inputs_are_clamped(self):
        # CVSS 15 -> treated as 10 (60), EPSS 3 -> treated as 1 (25), unknown severity adds 0
        self._add(cve_id="CVE-1", cvss_score=15.0, epss_score=3.0, severity="UNKNOWN")
        self.assertEqual(self._risk(), (85.0, "CRITICAL"))

    def test_missing_scores_count_as_zero(self):
        self._add(cve_id="CVE-1", cvss_score=None, epss_score=None, severity=None)
        self.assertEqual(self._risk(), (0.0, "LOW"))

    def test_only_this_assets_vulnerabilities_count(self):
        other = Asset(ip_address="10.0.0.6")
        self.db.add(other)
        self.db.commit()
        self.db.add(Vulnerability(asset_id=other.id, cve_id="CVE-X", cvss_score=10.0, severity="CRITICAL"))
        self.db.commit()
        self.assertEqual(self._risk(), (0.0, "LOW"))

    def test_unknown_asset_is_ignored(self):
        self.assertIsNone(calculate_asset_risk(9999, self.db))


if __name__ == "__main__":
    unittest.main()
