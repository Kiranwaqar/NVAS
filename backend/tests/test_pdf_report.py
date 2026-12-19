"""PDF reports: the numbers behind them, PDF generation, and the endpoints."""

import os
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import HTTPException

from app.models.asset import Asset
from app.models.port import Port
from app.models.scan_log import ScanLog
from app.models.vulnerability import Vulnerability
from app.routes import reports
from app.services.pdf_report import (
    build_assessment_pdf,
    build_vulnerability_pdf,
    collect_report_data,
)

from tests.db_helpers import make_test_session

NOW = datetime(2026, 12, 3, 15, 30, tzinfo=timezone.utc)
ADMIN = SimpleNamespace(id=1, username="admin", full_name="Ada Admin", role="admin")

# Real CVE descriptions for XSS bugs contain markup like this; ReportLab used
# to treat it as formatting and crash the whole report.
HOSTILE_TEXT = 'via a <script>alert(1)</script> tag, <img src=x onerror=alert(1)> & the <b parameter'


def seed(db):
    web = Asset(ip_address="192.168.1.10", hostname="web-01", os="Linux",
                highest_cvss=9.8, highest_severity="CRITICAL", known_exploited_count=1)
    db_host = Asset(ip_address="192.168.1.9", hostname="db-01",
                    highest_cvss=7.5, highest_severity="HIGH", known_exploited_count=0)
    printer = Asset(ip_address="192.168.1.100", hostname=None,
                    highest_cvss=None, highest_severity=None, known_exploited_count=None)
    db.add_all([web, db_host, printer])
    db.flush()

    http = Port(asset_id=web.id, port_number=80, service="http", state="open")
    ssh = Port(asset_id=web.id, port_number=22, service="ssh", state="open")
    closed = Port(asset_id=web.id, port_number=23, service="telnet", state="closed")
    mysql = Port(asset_id=db_host.id, port_number=3306, service="mysql", state="open")
    db.add_all([http, ssh, closed, mysql])
    db.flush()

    db.add_all([
        Vulnerability(asset_id=web.id, port_id=http.id, cve_id="CVE-2021-41773", product="Apache httpd",
                      version="2.4.49", cvss_score=9.8, severity="CRITICAL", epss_score=0.97,
                      epss_percentile=0.999, description=HOSTILE_TEXT, published_date="2021-10-05T19:15:07"),
        Vulnerability(asset_id=web.id, port_id=http.id, cve_id="CVE-2021-42013", product="Apache httpd",
                      version="2.4.49", cvss_score=9.8, severity="critical", epss_score=0.2,
                      kev_date_added="2021-11-03", cvss3_vector="CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H",
                      cwe_id="CWE-22"),
        Vulnerability(asset_id=web.id, port_id=ssh.id, cve_id="CVE-2020-15778", product="OpenSSH",
                      version="8.2", cvss_score=7.8, severity="HIGH", epss_score=None),
        Vulnerability(asset_id=db_host.id, port_id=mysql.id, cve_id="CVE-2020-14812", product="MySQL",
                      version="5.7", cvss_score=None, severity="weird-value", epss_score=0.6),
        Vulnerability(asset_id=None, port_id=None, cve_id=None, product=None, severity="LOW", cvss_score=2.0),
    ])
    db.add_all([
        ScanLog(target="192.168.1.0/24", status="completed (3 hosts)",
                started_at=datetime(2026, 11, 1, 9), completed_at=datetime(2026, 11, 1, 9, 5)),
        ScanLog(target="192.168.1.0/24", status="failed", started_at=datetime(2026, 11, 15, 9)),
        ScanLog(target="192.168.1.10", status="running", started_at=datetime(2026, 12, 1, 9)),
    ])
    db.commit()


class ReportDataTests(unittest.TestCase):
    def setUp(self):
        saved = os.environ.copy()
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        os.environ["ALLOWED_SCAN_NETWORKS"] = "192.168.1.0/24, 10.0.0.0/28"

        self.db = make_test_session()
        self.addCleanup(self.db.close)
        seed(self.db)
        self.data = collect_report_data(self.db, "Ada Admin", now=NOW)

    def test_metadata(self):
        d = self.data
        self.assertEqual((d.generated_at, d.generated_by), (NOW, "Ada Admin"))
        self.assertEqual(d.scope, ["192.168.1.0/24", "10.0.0.0/28"])
        self.assertEqual((d.total_scans, d.completed_scans, d.failed_scans, d.in_progress_scans), (3, 1, 1, 1))
        self.assertEqual(d.first_scan_at, datetime(2026, 11, 1, 9))
        self.assertEqual(d.last_scan.target, "192.168.1.10")

    def test_assets_are_in_numeric_ip_order_with_port_and_vuln_counts(self):
        self.assertEqual([a.ip_address for a in self.data.assets],
                         ["192.168.1.9", "192.168.1.10", "192.168.1.100"])
        web = self.data.assets[1]
        self.assertEqual((web.open_ports, web.vulnerability_count), (2, 3))  # closed telnet not counted
        self.assertEqual(self.data.open_ports, 3)
        printer = self.data.assets[2]
        self.assertEqual((printer.hostname, printer.highest_severity, printer.highest_cvss,
                          printer.known_exploited), ("", "NONE", None, 0))

    def test_severity_and_kev_summaries(self):
        d = self.data
        self.assertEqual(d.severity_counts,
                         {"CRITICAL": 2, "HIGH": 1, "MEDIUM": 0, "LOW": 1, "UNKNOWN": 1})
        self.assertEqual(d.asset_severity_counts,
                         {"CRITICAL": 1, "HIGH": 1, "MEDIUM": 0, "LOW": 0, "NONE": 1})
        self.assertEqual(d.assets_with_critical_or_high, 2)
        self.assertEqual(d.average_cvss, round((9.8 + 9.8 + 7.8 + 2.0) / 4, 1))  # unscored CVE skipped
        self.assertEqual(d.known_exploited, 1)
        self.assertEqual(d.assets_with_known_exploited, 1)
        self.assertEqual(d.top_products[0], ("Apache httpd 2.4.49", 2))

    def test_rankings_put_known_exploited_first(self):
        self.assertEqual([a.ip_address for a in self.data.top_assets],
                         ["192.168.1.10", "192.168.1.9", "192.168.1.100"])
        top = self.data.top_vulnerabilities
        # CVE-2021-42013 is KEV-listed, so it comes first despite a lower EPSS.
        self.assertEqual([v.cve_id for v in top[:2]], ["CVE-2021-42013", "CVE-2021-41773"])
        self.assertEqual(top[-1].severity, "UNKNOWN")

    def test_vulnerability_rows_carry_kev_vector_and_cwe(self):
        by_cve = {v.cve_id: v for v in self.data.vulnerabilities}
        kev = by_cve["CVE-2021-42013"]
        self.assertEqual((kev.kev_date_added, kev.cwe_id), ("2021-11-03", "CWE-22"))
        self.assertTrue(kev.cvss_vector.startswith("CVSS:3.1/"))
        self.assertEqual(by_cve["CVE-2020-15778"].kev_date_added, "")

    def test_labels_for_vulnerabilities(self):
        by_cve = {v.cve_id: v for v in self.data.vulnerabilities}
        apache = by_cve["CVE-2021-41773"]
        self.assertEqual((apache.asset_label, apache.port_label, apache.published),
                         ("web-01 (192.168.1.10)", "80/http", "2021-10-05"))
        orphan = by_cve["Unknown CVE"]
        self.assertEqual((orphan.asset_label, orphan.port_label), ("Unknown asset", "-"))

    def test_key_findings(self):
        findings = " ".join(self.data.key_findings())
        self.assertIn("2 critical and 1 high-severity vulnerabilities affect 1 asset", findings)
        self.assertIn("1 vulnerability is in CISA's Known Exploited Vulnerabilities catalog", findings)
        self.assertIn("BOD 22-01", findings)
        self.assertIn("The highest EPSS score is 97.0% (CVE-2021-41773 on web-01 (192.168.1.10))",
                      findings)
        self.assertIn("top-priority asset is web-01 (192.168.1.10): highest CVSS 9.8 (CRITICAL)",
                      findings)
        self.assertIn("2 of 3 assets have at least one HIGH or CRITICAL vulnerability", findings)
        self.assertNotIn("risk score", findings)
        self.assertIn("Apache httpd 2.4.49 (2 vulnerabilities)", findings)

    def test_empty_database(self):
        empty = collect_report_data(make_test_session(), "Ada Admin", now=NOW)
        self.assertEqual((empty.total_scans, len(empty.assets), empty.average_cvss), (0, 0, 0.0))
        self.assertIsNone(empty.last_scan)
        self.assertEqual(empty.key_findings(),
                         ["No assets have been discovered yet. Run a scan to populate this report."])


class PdfBuildTests(unittest.TestCase):
    def setUp(self):
        self.db = make_test_session()
        self.addCleanup(self.db.close)

    def assert_pdf(self, content: bytes):
        self.assertTrue(content.startswith(b"%PDF-"))
        self.assertTrue(content.rstrip().endswith(b"%%EOF"))

    def test_reports_build_with_hostile_text_in_descriptions(self):
        seed(self.db)
        data = collect_report_data(self.db, "Ada <Admin> & co", now=NOW)
        self.assert_pdf(build_assessment_pdf(data))
        self.assert_pdf(build_vulnerability_pdf(data))

    def test_reports_build_on_an_empty_database(self):
        data = collect_report_data(self.db, "Ada Admin", now=NOW)
        self.assert_pdf(build_assessment_pdf(data))
        self.assert_pdf(build_vulnerability_pdf(data))

    def test_long_reports_span_pages(self):
        for i in range(120):
            asset = Asset(ip_address=f"10.0.{i // 250}.{i % 250}", hostname=f"host-{i}",
                          highest_cvss=7.5, highest_severity="HIGH")
            self.db.add(asset)
            self.db.flush()
            self.db.add(Vulnerability(asset_id=asset.id, cve_id=f"CVE-2024-{i:05d}", severity="HIGH",
                                      cvss_score=7.5, description="x " * 600))
        self.db.commit()
        data = collect_report_data(self.db, "Ada Admin", now=NOW)
        self.assertGreater(build_assessment_pdf(data).count(b"/Type /Page\n"), 2)
        self.assertGreater(build_vulnerability_pdf(data).count(b"/Type /Page\n"), 10)


class ReportRouteTests(unittest.TestCase):
    def setUp(self):
        self.db = make_test_session()
        self.addCleanup(self.db.close)
        seed(self.db)

    def test_assessment_pdf_download(self):
        response = reports.export_pdf(db=self.db, current_user=ADMIN)
        self.assertEqual(response.media_type, "application/pdf")
        self.assertRegex(response.headers["content-disposition"],
                         r'attachment; filename="scanvas-assessment-\d{4}-\d{2}-\d{2}\.pdf"')
        self.assertTrue(response.body.startswith(b"%PDF-"))

    def test_vulnerability_pdf_download(self):
        response = reports.export_vulnerabilities_pdf(db=self.db, current_user=ADMIN)
        self.assertIn("scanvas-vulnerabilities-", response.headers["content-disposition"])
        self.assertTrue(response.body.startswith(b"%PDF-"))

    def test_vulnerability_exports_are_in_priority_order(self):
        order = [v.cve_id for v in reports._vulnerabilities_by_priority(self.db)]
        # KEV first, then by CVSS, and a CVE with no CVSS score last.
        self.assertEqual(order, ["CVE-2021-42013", "CVE-2021-41773", "CVE-2020-15778", None, "CVE-2020-14812"])

    def test_priority_order_keeps_missing_scores_last_on_postgresql(self):
        # SQLite sorts NULL last in descending order anyway; production PostgreSQL does not.
        from sqlalchemy.dialects import postgresql
        compiled = [str(c.compile(dialect=postgresql.dialect())) for c in reports.VULNERABILITY_PRIORITY_ORDER]
        self.assertIn("NULLS LAST", compiled[1])

    def test_only_admins_can_export(self):
        viewer = SimpleNamespace(id=2, username="viewer", full_name=None, role="user")
        for export in (reports.export_pdf, reports.export_vulnerabilities_pdf):
            with self.assertRaises(HTTPException) as error:
                export(db=self.db, current_user=viewer)
            self.assertEqual(error.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
