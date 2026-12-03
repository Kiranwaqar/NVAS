"""Scan pipeline (app/services/scanner.py) with Nmap replaced by a fake.

Nothing is actually scanned and Nmap does not need to be installed: the fake
returns the same data structure python-nmap builds from Nmap's XML output.
"""

import unittest
from unittest.mock import patch

from app.models.asset import Asset
from app.models.port import Port
from app.models.scan_log import ScanLog
from app.models.vulnerability import Vulnerability
from app.services import scanner as scanner_module
from app.services.scanner import SCAN_MODES, get_mac, get_os, get_vendor, scan_target

from tests.db_helpers import make_test_sessionmaker


class FakeHost(dict):
    """Mimics python-nmap's PortScannerHostDict."""

    def __init__(self, hostname="", state="up", tcp=None, osmatch=None, mac=None, vendor=None):
        super().__init__()
        self._hostname, self._state = hostname, state
        self["addresses"] = {"mac": mac} if mac else {}
        self["vendor"] = {mac: vendor} if mac and vendor else {}
        if osmatch:
            self["osmatch"] = [{"name": osmatch}]
        if tcp:
            self["tcp"] = tcp

    def hostname(self):
        return self._hostname

    def state(self):
        return self._state

    def all_protocols(self):
        return [p for p in ("tcp", "udp") if p in self]


class FakePortScanner:
    """Mimics nmap.PortScanner; records the arguments each scan was run with."""

    hosts = {}
    error = None
    scans = []

    def scan(self, hosts, arguments):
        FakePortScanner.scans.append((hosts, arguments))
        if FakePortScanner.error:
            raise FakePortScanner.error

    def all_hosts(self):
        return list(FakePortScanner.hosts)

    def __getitem__(self, host):
        return FakePortScanner.hosts[host]


def web_server_host():
    return FakeHost(
        hostname="web.local",
        osmatch="Linux 5.4",
        mac="AA:BB:CC:DD:EE:FF",
        vendor="Dell",
        tcp={
            22: {"name": "ssh", "state": "open", "product": "OpenSSH", "version": "8.2",
                 "cpe": "cpe:/a:openbsd:openssh:8.2"},
            80: {"name": "http", "state": "open", "product": "Apache httpd", "version": "2.4.49",
                 "cpe": "cpe:/a:apache:http_server:2.4.49"},
            8080: {"name": "http-proxy", "state": "open", "cpe": ""},
        },
    )


class HostFieldTests(unittest.TestCase):
    def test_reads_os_mac_and_vendor(self):
        scanner = {"h": web_server_host()}
        self.assertEqual(get_os(scanner, "h"), "Linux 5.4")
        self.assertEqual(get_mac(scanner, "h"), "AA:BB:CC:DD:EE:FF")
        self.assertEqual(get_vendor(scanner, "h"), "Dell")

    def test_missing_fields_are_reported_as_unknown(self):
        scanner = {"h": FakeHost()}
        self.assertEqual(get_os(scanner, "h"), "Unknown")
        self.assertEqual(get_mac(scanner, "h"), "Unknown")
        self.assertEqual(get_vendor(scanner, "h"), "Unknown")
        self.assertEqual(get_os({}, "missing-host"), "Unknown")


class ScanTargetTests(unittest.TestCase):
    def setUp(self):
        self.Session = make_test_sessionmaker()
        FakePortScanner.hosts = {"192.168.1.10": web_server_host()}
        FakePortScanner.error = None
        FakePortScanner.scans = []

        self.fetch_calls = []

        def fake_fetch_vulnerabilities(db, cpe, asset_id, port_id, product, version):
            self.fetch_calls.append((cpe, product, version))
            db.add(Vulnerability(asset_id=asset_id, port_id=port_id, cve_id=f"CVE-for-{product}",
                                 cvss_score=9.0, severity="CRITICAL"))
            db.commit()

        for patcher in (
            patch.object(scanner_module, "SessionLocal", self.Session),
            patch.object(scanner_module.nmap, "PortScanner", FakePortScanner),
            patch.object(scanner_module, "fetch_vulnerabilities", fake_fetch_vulnerabilities),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        self.db = self.Session()
        self.addCleanup(self.db.close)

    def _new_scan_log(self, target="192.168.1.10"):
        log = ScanLog(target=target, status="pending")
        self.db.add(log)
        self.db.commit()
        return log.id

    def _check(self):
        self.db.expire_all()
        return self.db

    def test_discovers_asset_ports_and_vulnerabilities(self):
        scan_id = self._new_scan_log()
        scan_target(scan_id, "192.168.1.10", "quick")

        db = self._check()
        asset = db.query(Asset).one()
        self.assertEqual(
            (asset.ip_address, asset.hostname, asset.os, asset.mac_address, asset.vendor, asset.host_status),
            ("192.168.1.10", "web.local", "Linux 5.4", "AA:BB:CC:DD:EE:FF", "Dell", "up"),
        )
        self.assertEqual(sorted(p.port_number for p in db.query(Port).all()), [22, 80, 8080])

        # Only ports that reported a CPE are looked up (8080 had none).
        self.assertEqual(
            sorted(self.fetch_calls),
            [("cpe:/a:apache:http_server:2.4.49", "Apache httpd", "2.4.49"),
             ("cpe:/a:openbsd:openssh:8.2", "OpenSSH", "8.2")],
        )
        self.assertEqual(asset.risk_level, "CRITICAL")

        log = db.get(ScanLog, scan_id)
        self.assertEqual(log.status, "completed (1 hosts)")
        self.assertIsNotNone(log.completed_at)

    def test_uses_the_nmap_arguments_for_the_scan_mode(self):
        scan_target(self._new_scan_log(), "192.168.1.10", "udp")
        scan_target(self._new_scan_log(), "192.168.1.10", "not-a-mode")
        self.assertEqual(
            [args for _, args in FakePortScanner.scans],
            [SCAN_MODES["udp"], SCAN_MODES["standard"]],
        )

    def test_rescanning_replaces_old_ports_and_vulnerabilities(self):
        scan_target(self._new_scan_log(), "192.168.1.10")

        FakePortScanner.hosts = {"192.168.1.10": FakeHost(
            hostname="web.local",
            tcp={443: {"name": "https", "state": "open", "product": "nginx", "version": "1.18",
                       "cpe": "cpe:/a:nginx:nginx:1.18"}},
        )}
        scan_target(self._new_scan_log(), "192.168.1.10")

        db = self._check()
        self.assertEqual(db.query(Asset).count(), 1, "same IP must not create a duplicate asset")
        self.assertEqual([p.port_number for p in db.query(Port).all()], [443])
        self.assertEqual([v.cve_id for v in db.query(Vulnerability).all()], ["CVE-for-nginx"])

    def test_host_with_no_open_ports_is_low_risk(self):
        FakePortScanner.hosts = {"192.168.1.20": FakeHost(hostname="printer")}
        scan_id = self._new_scan_log("192.168.1.20")
        scan_target(scan_id, "192.168.1.20")

        db = self._check()
        asset = db.query(Asset).one()
        self.assertEqual((asset.risk_score, asset.risk_level), (0.0, "LOW"))
        self.assertEqual(db.get(ScanLog, scan_id).status, "completed (1 hosts)")

    def test_nmap_failure_marks_the_scan_failed(self):
        FakePortScanner.error = RuntimeError("nmap: permission denied")
        scan_id = self._new_scan_log()
        scan_target(scan_id, "192.168.1.10")
        self.assertEqual(self._check().get(ScanLog, scan_id).status, "failed")

    def test_unknown_scan_id_does_not_scan(self):
        scan_target(9999, "192.168.1.10")
        self.assertEqual(FakePortScanner.scans, [])
        self.assertEqual(self._check().query(Asset).count(), 0)


if __name__ == "__main__":
    unittest.main()
