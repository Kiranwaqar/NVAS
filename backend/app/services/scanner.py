import nmap
import logging
import os
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from app.models.asset import Asset
from app.models.port import Port
from app.models.scan_log import ScanLog
from app.models.vulnerability import Vulnerability
from app.services.vulnerability_service import fetch_vulnerabilities
from app.services.asset_summary_service import update_asset_summary
from app.database.db import SessionLocal

logger = logging.getLogger(__name__)

# Each mode: Nmap flags, and how many of Nmap's most common TCP ports to scan
# (None = the flags already choose the ports, e.g. the UDP mode).
SCAN_MODES = {
    "quick": {"flags": "-sV -T4", "top_tcp_ports": 100},
    "standard": {"flags": "-sV -O --osscan-guess", "top_tcp_ports": 1000},
    "aggressive": {"flags": "-sV -A -O --osscan-guess", "top_tcp_ports": 1000},
    "stealth": {"flags": "-sS -sV -T2", "top_tcp_ports": 1000},
    "udp": {"flags": "-sU -sV --top-ports 50", "top_tcp_ports": None},
}

# Well-known service ports that fall outside Nmap's top 1,000 but are prime
# targets: databases, caches, message brokers and container/cluster APIs,
# which are often exposed without authentication. Found by the practice lab,
# where Redis on 6379 went undetected. Added to every TCP scan mode.
EXTRA_TCP_PORTS = [
    2375,   # Docker API
    2376,   # Docker API (TLS)
    2379,   # etcd
    5601,   # Kibana
    5672,   # RabbitMQ (AMQP)
    5984,   # CouchDB
    6379,   # Redis
    6443,   # Kubernetes API
    7474,   # Neo4j
    8086,   # InfluxDB
    8500,   # Consul
    9042,   # Cassandra
    9092,   # Kafka
    9200,   # Elasticsearch
    9300,   # Elasticsearch transport
    10250,  # Kubernetes kubelet
    11211,  # Memcached
    15672,  # RabbitMQ management
    27017,  # MongoDB
    28017,  # MongoDB HTTP interface
]

NMAP_SERVICES_CANDIDATES = [
    "/usr/share/nmap/nmap-services",          # Debian/Ubuntu (production Docker image)
    "/usr/local/share/nmap/nmap-services",    # built from source / Homebrew
    "/opt/homebrew/share/nmap/nmap-services",
    "C:/Program Files (x86)/Nmap/nmap-services",
    "C:/Program Files/Nmap/nmap-services",
]


def _nmap_services_path() -> Path | None:
    candidates = list(NMAP_SERVICES_CANDIDATES)
    if os.getenv("NMAPDIR"):
        candidates.insert(0, os.path.join(os.environ["NMAPDIR"], "nmap-services"))
    for candidate in candidates:
        path = Path(candidate)
        if path.is_file():
            return path
    return None


@lru_cache(maxsize=None)
def top_tcp_ports(count: int, services_path: str | None = None) -> tuple[int, ...] | None:
    """The `count` most common TCP ports, ranked the way `nmap --top-ports` does
    (by the open-frequency column of Nmap's nmap-services file).

    Returns None if the file can't be found or read.
    """
    path = Path(services_path) if services_path else _nmap_services_path()
    if path is None:
        return None

    frequencies = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as services:
            for line in services:
                fields = line.split("#", 1)[0].split()
                if len(fields) < 3 or not fields[1].endswith("/tcp"):
                    continue
                try:
                    port = int(fields[1].split("/")[0])
                    frequency = float(fields[2])
                except ValueError:
                    continue
                frequencies[port] = max(frequency, frequencies.get(port, 0.0))
    except OSError as error:
        logger.warning("Could not read %s: %s", path, error)
        return None

    if not frequencies:
        return None
    ranked = sorted(frequencies, key=lambda port: (-frequencies[port], port))
    return tuple(sorted(ranked[:count]))


def _port_spec(ports) -> str:
    """Compact Nmap port list: [1, 2, 3, 7, 9, 10] -> "1-3,7,9-10"."""
    ranges = []
    for port in sorted(set(ports)):
        if ranges and port == ranges[-1][1] + 1:
            ranges[-1][1] = port          # extends the current run
        else:
            ranges.append([port, port])   # starts a new run
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in ranges)


def build_nmap_arguments(scan_type: str) -> str:
    """Nmap arguments for a scan mode: its flags plus the TCP ports to scan
    (the mode's top-N common ports and EXTRA_TCP_PORTS)."""
    mode = SCAN_MODES.get(scan_type, SCAN_MODES["standard"])
    count = mode["top_tcp_ports"]
    if count is None:
        return mode["flags"]

    top = top_tcp_ports(count)
    if top is None:
        logger.warning(
            "nmap-services not found; scanning Nmap's top %d ports without the extra service ports",
            count,
        )
        return f"{mode['flags']} --top-ports {count}"

    return f"{mode['flags']} -p {_port_spec(set(top) | set(EXTRA_TCP_PORTS))}"


UNFINISHED_STATUSES = ("pending", "running")


def fail_interrupted_scans(db) -> int:
    """Mark scans left "pending" or "running" by a previous process as failed.

    Scans run as background tasks inside the API process, so a restart (a
    deploy, a crash, or a free host putting the server to sleep) kills any
    scan in progress before it can record its result. Without this, those
    scans would show as running forever. Call once at startup, before any
    new scan can begin. Returns how many scans were marked.
    """
    count = (
        db.query(ScanLog)
        .filter(ScanLog.status.in_(UNFINISHED_STATUSES))
        .update({ScanLog.status: "failed"}, synchronize_session=False)
    )
    db.commit()
    if count:
        logger.warning("Marked %d scan(s) interrupted by a restart as failed", count)
    return count


def get_os(scanner, host):
    try:
        if "osmatch" in scanner[host]:
            return scanner[host]["osmatch"][0]["name"]
    except:
        pass
    return "Unknown"


def get_mac(scanner, host):
    try:
        if "addresses" in scanner[host]:
            return scanner[host]["addresses"].get("mac", "Unknown")
    except:
        pass
    return "Unknown"


def get_vendor(scanner, host):
    try:
        if "vendor" in scanner[host]:
            vendors = scanner[host]["vendor"]
            if vendors:
                return list(vendors.values())[0]
    except:
        pass
    return "Unknown"


def scan_target(scan_id, target, scan_type="standard"):
    """Run a scan with a dedicated database session owned by this task."""
    db = SessionLocal()
    scan_log = None

    try:
        scanner = nmap.PortScanner()
        arguments = build_nmap_arguments(scan_type)
        logger.info(
            "Starting %s scan %s for authorized target %s", scan_type, scan_id, target
        )
        scan_log = db.query(ScanLog).filter(
            ScanLog.id == scan_id
        ).first()
        if not scan_log:
            logger.error("Scan log %s was not found", scan_id)
            return

        scan_log.status = "running"
        db.commit()

        scanner.scan(hosts=target, arguments=arguments)

        logger.info("Scan %s completed nmap discovery", scan_id)

        total_hosts = 0

        for host in scanner.all_hosts():

            total_hosts += 1

            # ----------------------------
            # Asset
            # ----------------------------

            existing_asset = db.query(Asset).filter(
                Asset.ip_address == host
            ).first()

            if existing_asset:

                # A lighter scan mode may not detect everything an earlier
                # scan did (quick mode has no OS detection), so only replace
                # what this scan actually found instead of erasing it.
                found = {
                    "hostname": scanner[host].hostname(),
                    "os": get_os(scanner, host),
                    "mac_address": get_mac(scanner, host),
                    "vendor": get_vendor(scanner, host),
                }
                for field, value in found.items():
                    if value and value != "Unknown":
                        setattr(existing_asset, field, value)
                existing_asset.host_status = scanner[host].state()
                existing_asset.scan_type = "network-range"
                existing_asset.last_seen = datetime.utcnow()

                asset = existing_asset

                # ----------------------------
                # Delete old vulnerabilities
                # ----------------------------

                old_ports = db.query(Port).filter(
                    Port.asset_id == asset.id
                ).all()

                for port in old_ports:
                    db.query(Vulnerability).filter(
                        Vulnerability.port_id == port.id
                    ).delete()

                # ----------------------------
                # Delete old ports
                # ----------------------------

                db.query(Port).filter(
                    Port.asset_id == asset.id
                ).delete()

                db.commit()

            else:

                asset = Asset(
                    ip_address=host,
                    hostname=scanner[host].hostname(),
                    os=get_os(scanner, host),
                    host_status=scanner[host].state(),
                    mac_address=get_mac(scanner, host),
                    vendor=get_vendor(scanner, host),
                    scan_type="network-range",
                    last_seen=datetime.utcnow()
                )

                db.add(asset)
                db.commit()
                db.refresh(asset)

            # ----------------------------
            # Ports
            # ----------------------------

            for proto in scanner[host].all_protocols():

                for port in scanner[host][proto].keys():

                    service_info = scanner[host][proto][port]

                    port_entry = Port(
                        asset_id=asset.id,
                        port_number=int(port),
                        service=service_info.get("name", ""),
                        state=service_info.get("state", "")
                    )

                    db.add(port_entry)

                    # Generate port ID immediately
                    db.flush()

                    # python-nmap stores this as a single string, not a list
                    raw_cpe = service_info.get("cpe") or ""
                    cpe_list = [raw_cpe] if raw_cpe else []
                    product = service_info.get("product", "")
                    version = service_info.get("version", "")

                    for cpe in cpe_list:

                        fetch_vulnerabilities(
                            db=db,
                            cpe=cpe,
                            asset_id=asset.id,
                            port_id=port_entry.id,
                            product=product,
                            version=version
                        )

            db.commit()

            # ----------------------------
            # Update THIS asset's vulnerability summary
            # ----------------------------

            update_asset_summary(asset.id, db)

        scan_log.status = f"completed ({total_hosts} hosts)"
        scan_log.completed_at = datetime.utcnow()
        db.commit()

    except Exception:
        if scan_log:
            scan_log.status = "failed"
            db.commit()
        logger.exception("Scan %s failed", scan_id)
    finally:
        db.close()
