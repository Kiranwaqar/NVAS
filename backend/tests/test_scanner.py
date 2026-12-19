"""Scan pipeline (app/services/scanner.py) with Nmap replaced by a fake.

Nothing is actually scanned and Nmap does not need to be installed: the fake
returns the same data structure python-nmap builds from Nmap's XML output.
"""

import os
import unittest
from unittest.mock import patch

from app.models.asset import Asset
from app.models.port import Port
from app.models.scan_log import ScanLog
from app.models.vulnerability import Vulnerability
from app.services import scanner as scanner_module
from app.services.scanner import (
    EXTRA_TCP_PORTS,
    SCAN_MODES,
    _port_spec,
    build_nmap_arguments,
    fail_interrupted_scans,
    get_mac,
    get_os,
    get_vendor,
    scan_target,
    top_tcp_ports,
)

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


FAKE_NMAP_SERVICES = """\
# Fake nmap-services: name, port/proto, open frequency, comment
http\t80/tcp\t0.484143\t# World Wide Web HTTP
telnet\t23/tcp\t0.221265
https\t443/tcp\t0.208669
ftp\t21/tcp\t0.197667
ssh\t22/tcp\t0.182286
domain\t53/udp\t0.213496\t# UDP is ignored for TCP top ports
smtp\t25/tcp\t0.131314
redis\t6379/tcp\t0.000400
broken\tnot-a-port/tcp\t0.5
nofreq\t1234/tcp
"""


class PortSelectionTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        handle = tempfile.NamedTemporaryFile("w", suffix="-nmap-services", delete=False)
        handle.write(FAKE_NMAP_SERVICES)
        handle.close()
        self.path = handle.name
        self.addCleanup(lambda: os.remove(self.path))
        top_tcp_ports.cache_clear()
        self.addCleanup(top_tcp_ports.cache_clear)

    def test_ranks_tcp_ports_by_open_frequency_like_nmap(self):
        self.assertEqual(top_tcp_ports(3, self.path), (23, 80, 443))   # top 3, returned in port order
        self.assertEqual(top_tcp_ports(5, self.path), (21, 22, 23, 80, 443))
        self.assertEqual(len(top_tcp_ports(100, self.path)), 7)      # bad and UDP lines skipped

    def test_missing_services_file(self):
        self.assertIsNone(top_tcp_ports(1000, os.path.join(os.path.dirname(self.path), "missing")))

    def test_port_spec_compacts_runs(self):
        self.assertEqual(_port_spec([80, 1, 2, 3, 7, 9, 10, 2]), "1-3,7,9-10,80")
        self.assertEqual(_port_spec([443]), "443")

    def test_tcp_modes_scan_top_ports_plus_extra_service_ports(self):
        with patch.object(scanner_module, "top_tcp_ports", lambda count: top_tcp_ports(2, self.path)):
            args = build_nmap_arguments("standard")
        self.assertTrue(args.startswith(SCAN_MODES["standard"]["flags"] + " -p "))
        ports = set()
        for part in args.split(" -p ")[1].split(","):
            low, _, high = part.partition("-")
            ports.update(range(int(low), int(high or low) + 1))
        self.assertEqual(ports, {80, 23} | set(EXTRA_TCP_PORTS))
        self.assertIn(6379, ports)  # Redis: missed before, found by the practice lab

    def test_udp_mode_keeps_its_own_port_choice(self):
        self.assertEqual(build_nmap_arguments("udp"), "-sU -sV --top-ports 50")

    def test_unknown_mode_falls_back_to_standard(self):
        self.assertEqual(build_nmap_arguments("nonsense"), build_nmap_arguments("standard"))

    def test_without_nmap_services_falls_back_to_top_ports(self):
        with patch.object(scanner_module, "top_tcp_ports", lambda count: None):
            self.assertEqual(build_nmap_arguments("quick"), "-sV -T4 --top-ports 100")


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
        self.assertEqual(asset.highest_severity, "CRITICAL")

        log = db.get(ScanLog, scan_id)
        self.assertEqual(log.status, "completed (1 hosts)")
        self.assertIsNotNone(log.completed_at)

    def test_uses_the_nmap_arguments_for_the_scan_mode(self):
        scan_target(self._new_scan_log(), "192.168.1.10", "udp")
        scan_target(self._new_scan_log(), "192.168.1.10", "not-a-mode")
        self.assertEqual(
            [args for _, args in FakePortScanner.scans],
            [build_nmap_arguments("udp"), build_nmap_arguments("standard")],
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

    def test_lighter_rescan_keeps_details_it_did_not_detect(self):
        # Regression (lab): a scheduled quick scan, which has no OS detection,
        # reset Apache's OS from "Linux 4.15 - 5.19" to "Unknown".
        scan_target(self._new_scan_log(), "192.168.1.10", "standard")

        FakePortScanner.hosts = {"192.168.1.10": FakeHost(hostname="", tcp={})}
        scan_target(self._new_scan_log(), "192.168.1.10", "quick")

        asset = self._check().query(Asset).one()
        self.assertEqual(
            (asset.hostname, asset.os, asset.mac_address, asset.vendor),
            ("web.local", "Linux 5.4", "AA:BB:CC:DD:EE:FF", "Dell"),
        )

    def test_rescan_updates_details_that_changed(self):
        scan_target(self._new_scan_log(), "192.168.1.10")
        FakePortScanner.hosts = {"192.168.1.10": FakeHost(
            hostname="web2.local", osmatch="Linux 6.1", mac="11:22:33:44:55:66", vendor="HP")}
        scan_target(self._new_scan_log(), "192.168.1.10")

        asset = self._check().query(Asset).one()
        self.assertEqual(
            (asset.hostname, asset.os, asset.mac_address, asset.vendor),
            ("web2.local", "Linux 6.1", "11:22:33:44:55:66", "HP"),
        )

    def test_host_with_no_open_ports_has_no_findings(self):
        FakePortScanner.hosts = {"192.168.1.20": FakeHost(hostname="printer")}
        scan_id = self._new_scan_log("192.168.1.20")
        scan_target(scan_id, "192.168.1.20")

        db = self._check()
        asset = db.query(Asset).one()
        self.assertEqual(
            (asset.highest_cvss, asset.highest_severity, asset.known_exploited_count),
            (None, "NONE", 0),
        )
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


class InterruptedScanTests(unittest.TestCase):
    """A restart kills in-progress scans; startup must not leave them "running" forever."""

    def setUp(self):
        self.db = make_test_sessionmaker()()
        self.addCleanup(self.db.close)

    def _statuses(self):
        self.db.expire_all()
        return {log.target: log.status for log in self.db.query(ScanLog).all()}

    def test_unfinished_scans_are_marked_failed_and_finished_ones_kept(self):
        for target, status in [
            ("10.0.0.1", "running"),
            ("10.0.0.2", "pending"),
            ("10.0.0.3", "completed (2 hosts)"),
            ("10.0.0.4", "failed"),
            ("10.0.0.5", "running"),
        ]:
            self.db.add(ScanLog(target=target, status=status))
        self.db.commit()

        self.assertEqual(fail_interrupted_scans(self.db), 3)
        self.assertEqual(self._statuses(), {
            "10.0.0.1": "failed",
            "10.0.0.2": "failed",
            "10.0.0.3": "completed (2 hosts)",
            "10.0.0.4": "failed",
            "10.0.0.5": "failed",
        })

    def test_nothing_to_do(self):
        self.db.add(ScanLog(target="10.0.0.3", status="completed (1 hosts)"))
        self.db.commit()
        self.assertEqual(fail_interrupted_scans(self.db), 0)
        self.assertEqual(self._statuses(), {"10.0.0.3": "completed (1 hosts)"})


if __name__ == "__main__":
    unittest.main()
