import unittest

from app.models.asset import Asset
from app.models.vulnerability import Vulnerability
from app.routes.search import search

from tests.db_helpers import make_test_session


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.db = make_test_session()
        web = Asset(ip_address="192.168.1.10", hostname="web-server", os="Linux", vendor="Dell")
        printer = Asset(ip_address="192.168.1.20", hostname="printer", os="Embedded", vendor="HP")
        self.db.add_all([web, printer])
        self.db.flush()
        self.db.add_all(
            [
                Vulnerability(asset_id=web.id, cve_id="CVE-2021-44228", product="log4j", cvss_score=10.0),
                Vulnerability(asset_id=web.id, cve_id="CVE-2023-0001", product="nginx", cvss_score=5.0),
                Vulnerability(asset_id=web.id, cve_id="CVE-2023-0002", product="nginx", cvss_score=None),
                Vulnerability(asset_id=web.id, cve_id="CVE-2023-0003", product="nginx", cvss_score=7.5),
            ]
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_matches_assets_by_hostname_ip_vendor_and_os(self):
        for keyword in ("web-ser", "192.168.1.10", "dell", "LINUX"):
            result = search(q=keyword, limit=20, db=self.db)
            self.assertEqual([a.hostname for a in result["assets"]], ["web-server"], keyword)

    def test_matches_vulnerabilities_by_cve_and_product(self):
        result = search(q="cve-2021", limit=20, db=self.db)
        self.assertEqual([v.cve_id for v in result["vulnerabilities"]], ["CVE-2021-44228"])
        result = search(q="LOG4J", limit=20, db=self.db)
        self.assertEqual(len(result["vulnerabilities"]), 1)

    def test_no_matches_returns_empty_lists(self):
        result = search(q="does-not-exist", limit=20, db=self.db)
        self.assertEqual(result, {"assets": [], "vulnerabilities": []})

    def test_limit_caps_results_and_keeps_highest_cvss_first(self):
        result = search(q="nginx", limit=2, db=self.db)
        self.assertEqual(
            [v.cve_id for v in result["vulnerabilities"]],
            ["CVE-2023-0003", "CVE-2023-0001"],
        )

    def test_unscored_vulnerabilities_sort_last(self):
        result = search(q="nginx", limit=20, db=self.db)
        self.assertEqual(result["vulnerabilities"][-1].cve_id, "CVE-2023-0002")


if __name__ == "__main__":
    unittest.main()
