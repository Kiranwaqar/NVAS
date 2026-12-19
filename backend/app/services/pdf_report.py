"""PDF security assessment reports.

Two reports share one layout:

* the **assessment report** (GET /reports/pdf): scope and scan history, an
  executive summary with key findings, severity charts, the priority assets
  and vulnerabilities, and the full asset inventory;
* the **vulnerability report** (GET /reports/vulnerabilities/pdf): the same
  summary followed by a detail card for every vulnerability.

`collect_report_data` gathers every number from the database (and is what the
tests check); `build_*_pdf` only lays that data out and returns PDF bytes.

Only standard measures are reported, with no combined risk score: CVSS
severity (FIRST CVSS v3.1), EPSS (FIRST) and CISA KEV status. Priority order
puts KEV-listed vulnerabilities first (CISA BOD 22-01), then CVSS. Each
report ends with a methodology section naming these sources.
All text that comes from scans or NVD is escaped before it reaches ReportLab,
whose paragraph markup would otherwise choke on CVE descriptions such as
"... via a <script> tag".
"""

import io
import ipaddress
import os
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy.orm import Session

from app.models.asset import Asset
from app.models.port import Port
from app.models.scan_log import ScanLog
from app.models.vulnerability import Vulnerability

# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]
# An asset's most severe finding; NONE when it has no vulnerabilities.
ASSET_SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "NONE"]
TOP_N = 10


def _severity(value) -> str:
    value = (value or "").upper()
    return value if value in SEVERITIES else "UNKNOWN"


def _asset_severity(value) -> str:
    value = (value or "").upper()
    return value if value in ASSET_SEVERITIES else "NONE"


@dataclass
class AssetRow:
    id: int
    ip_address: str
    hostname: str
    os: str
    vendor: str
    status: str
    last_seen: datetime | None
    open_ports: int
    vulnerability_count: int
    highest_cvss: float | None
    highest_severity: str
    known_exploited: int


@dataclass
class VulnerabilityRow:
    id: int
    cve_id: str
    severity: str
    cvss: float | None
    epss: float | None
    epss_percentile: float | None
    kev_date_added: str
    cvss_vector: str
    cwe_id: str
    product: str
    version: str
    published: str
    description: str
    asset_label: str
    port_label: str


@dataclass
class ReportData:
    generated_at: datetime
    generated_by: str
    scope: list[str]
    # Scan history
    total_scans: int
    completed_scans: int
    failed_scans: int
    in_progress_scans: int
    first_scan_at: datetime | None
    last_scan: ScanLog | None
    # Inventory
    assets: list[AssetRow]
    vulnerabilities: list[VulnerabilityRow]
    open_ports: int
    # Derived summaries
    severity_counts: dict[str, int] = field(default_factory=dict)
    asset_severity_counts: dict[str, int] = field(default_factory=dict)
    average_cvss: float = 0.0
    known_exploited: int = 0
    top_products: list[tuple[str, int]] = field(default_factory=list)

    @property
    def assets_with_critical_or_high(self) -> int:
        return (self.asset_severity_counts.get("CRITICAL", 0)
                + self.asset_severity_counts.get("HIGH", 0))

    @property
    def assets_with_known_exploited(self) -> int:
        return sum(1 for a in self.assets if a.known_exploited)

    @property
    def top_assets(self) -> list[AssetRow]:
        """Priority order: assets with CISA KEV findings first, then highest CVSS."""
        return sorted(
            self.assets,
            key=lambda a: (-a.known_exploited, -(a.highest_cvss if a.highest_cvss is not None else -1),
                           _ip_sort_key(a.ip_address)),
        )[:TOP_N]

    @property
    def top_vulnerabilities(self) -> list[VulnerabilityRow]:
        return _rank_vulnerabilities(self.vulnerabilities)[:TOP_N]

    def key_findings(self) -> list[str]:
        """Plain-English bullet points for the executive summary."""
        if not self.assets:
            return ["No assets have been discovered yet. Run a scan to populate this report."]

        findings = []

        if self.known_exploited:
            n = self.known_exploited
            hosts = self.assets_with_known_exploited
            findings.append(
                f"{n} {_noun(n, 'vulnerability is', 'vulnerabilities are')} in CISA's Known "
                f"Exploited Vulnerabilities catalog (confirmed exploitation in the wild), on "
                f"{hosts} {_noun(hosts, 'asset', 'assets')}. CISA BOD 22-01 requires US "
                f"federal agencies to remediate these by set deadlines, and CISA recommends "
                f"that all organizations prioritize them."
            )
        elif self.vulnerabilities:
            findings.append(
                "None of the vulnerabilities found is in CISA's Known Exploited "
                "Vulnerabilities catalog."
            )

        crit = self.severity_counts.get("CRITICAL", 0)
        high = self.severity_counts.get("HIGH", 0)
        if crit or high:
            affected = len({v.asset_label for v in self.vulnerabilities
                            if v.severity in ("CRITICAL", "HIGH")})
            findings.append(
                f"{crit} critical and {high} high-severity "
                f"{_noun(crit + high, 'vulnerability', 'vulnerabilities')} "
                f"{'affects' if crit + high == 1 else 'affect'} "
                f"{affected} {_noun(affected, 'asset', 'assets')}."
            )
        elif self.vulnerabilities:
            findings.append("No critical or high-severity vulnerabilities were found.")
        else:
            findings.append("No known vulnerabilities were matched to the discovered services.")

        with_epss = [v for v in self.vulnerabilities if v.epss is not None]
        if with_epss:
            top = max(with_epss, key=lambda v: v.epss)
            if top.epss > 0:
                findings.append(
                    f"The highest EPSS score is {_fmt_pct(top.epss)} ({top.cve_id} on {top.asset_label}): "
                    f"FIRST's estimated probability of exploitation activity in the next 30 days."
                )

        worst = self.top_assets[0]
        if worst.highest_cvss is not None:
            findings.append(
                f"The top-priority asset is {worst.hostname or worst.ip_address} "
                f"({worst.ip_address}): highest CVSS {worst.highest_cvss:.1f} "
                f"({worst.highest_severity}), {worst.known_exploited} known-exploited "
                f"{_noun(worst.known_exploited, 'vulnerability', 'vulnerabilities')}."
            )

        n = self.assets_with_critical_or_high
        findings.append(
            f"{n} of {len(self.assets)} {_noun(len(self.assets), 'asset', 'assets')} "
            f"{'has' if n == 1 else 'have'} at least one HIGH or CRITICAL vulnerability, with "
            f"{self.open_ports} open {_noun(self.open_ports, 'port', 'ports')} in total."
        )

        if self.top_products:
            product, count = self.top_products[0]
            findings.append(
                f"The most frequently affected product is {product} "
                f"({count} {_noun(count, 'vulnerability', 'vulnerabilities')})."
            )
        return findings


def _noun(count: int, singular: str, plural: str) -> str:
    return singular if count == 1 else plural


def _rank_vulnerabilities(rows: list[VulnerabilityRow]) -> list[VulnerabilityRow]:
    """Priority order: CISA KEV first (BOD 22-01), then severity, CVSS and EPSS."""
    order = {s: i for i, s in enumerate(SEVERITIES)}
    return sorted(
        rows,
        key=lambda v: (not v.kev_date_added, order[v.severity], -(v.cvss or 0.0),
                       -(v.epss or 0.0), v.cve_id),
    )


def _ip_sort_key(ip: str):
    """Numeric IP order (10.0.0.9 before 10.0.0.10); non-IP values sort last."""
    try:
        address = ipaddress.ip_address(ip)
        return (address.version, int(address), "")
    except ValueError:
        return (99, 0, ip or "")


def _scope_from_env() -> list[str]:
    return [v.strip() for v in os.getenv("ALLOWED_SCAN_NETWORKS", "").split(",") if v.strip()]


def collect_report_data(db: Session, generated_by: str, now: datetime | None = None) -> ReportData:
    """Read everything the report needs in a handful of queries."""
    assets = sorted(db.query(Asset).all(), key=lambda a: _ip_sort_key(a.ip_address))
    ports = db.query(Port).all()
    vulns = db.query(Vulnerability).all()
    scans = db.query(ScanLog).order_by(ScanLog.started_at).all()

    assets_by_id = {a.id: a for a in assets}
    ports_by_id = {p.id: p for p in ports}
    open_ports_by_asset = Counter(p.asset_id for p in ports if (p.state or "").lower() == "open")
    vulns_by_asset = Counter(v.asset_id for v in vulns)

    asset_rows = [
        AssetRow(
            id=a.id,
            ip_address=a.ip_address,
            hostname=a.hostname or "",
            os=a.os or "Unknown",
            vendor=a.vendor or "Unknown",
            status=a.host_status or "unknown",
            last_seen=a.last_seen,
            open_ports=open_ports_by_asset.get(a.id, 0),
            vulnerability_count=vulns_by_asset.get(a.id, 0),
            highest_cvss=a.highest_cvss,
            highest_severity=_asset_severity(a.highest_severity),
            known_exploited=a.known_exploited_count or 0,
        )
        for a in assets
    ]

    vuln_rows = []
    for v in vulns:
        asset = assets_by_id.get(v.asset_id)
        port = ports_by_id.get(v.port_id)
        vuln_rows.append(
            VulnerabilityRow(
                id=v.id,
                cve_id=v.cve_id or "Unknown CVE",
                severity=_severity(v.severity),
                cvss=v.cvss_score,
                epss=v.epss_score,
                epss_percentile=v.epss_percentile,
                kev_date_added=v.kev_date_added or "",
                cvss_vector=v.cvss3_vector or v.cvss2_vector or "",
                cwe_id=v.cwe_id or "",
                product=v.product or "",
                version=v.version or "",
                published=(v.published_date or "")[:10],
                description=v.description or "",
                asset_label=(
                    f"{asset.hostname} ({asset.ip_address})" if asset and asset.hostname
                    else asset.ip_address if asset else "Unknown asset"
                ),
                port_label=(
                    f"{port.port_number}/{port.service}" if port and port.service
                    else str(port.port_number) if port else "-"
                ),
            )
        )

    scored = [v.cvss for v in vuln_rows if v.cvss is not None]
    statuses = [(s.status or "").lower() for s in scans]
    finished = [s for s in scans if (s.status or "").lower().startswith("completed")]

    return ReportData(
        generated_at=now or datetime.now(timezone.utc),
        generated_by=generated_by,
        scope=_scope_from_env(),
        total_scans=len(scans),
        completed_scans=len(finished),
        failed_scans=statuses.count("failed"),
        in_progress_scans=sum(s in ("pending", "running") for s in statuses),
        first_scan_at=scans[0].started_at if scans else None,
        last_scan=scans[-1] if scans else None,
        assets=asset_rows,
        vulnerabilities=vuln_rows,
        open_ports=sum(open_ports_by_asset.values()),
        severity_counts={s: sum(v.severity == s for v in vuln_rows) for s in SEVERITIES},
        asset_severity_counts={
            s: sum(a.highest_severity == s for a in asset_rows) for s in ASSET_SEVERITIES
        },
        average_cvss=round(sum(scored) / len(scored), 1) if scored else 0.0,
        known_exploited=sum(1 for v in vuln_rows if v.kev_date_added),
        top_products=Counter(
            f"{v.product} {v.version}".strip() for v in vuln_rows if v.product
        ).most_common(5),
    )


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

INK = colors.HexColor("#0F172A")
MUTED = colors.HexColor("#64748B")
ACCENT = colors.HexColor("#2563EB")
RULE = colors.HexColor("#E2E8F0")
ZEBRA = colors.HexColor("#F8FAFC")
LEVEL_COLORS = {
    "CRITICAL": colors.HexColor("#B91C1C"),
    "HIGH": colors.HexColor("#EA580C"),
    "MEDIUM": colors.HexColor("#CA8A04"),
    "LOW": colors.HexColor("#16A34A"),
    "UNKNOWN": colors.HexColor("#94A3B8"),
    "NONE": colors.HexColor("#94A3B8"),
}

_base = getSampleStyleSheet()
STYLES = {
    "title": ParagraphStyle("title", parent=_base["Title"], fontSize=22, leading=26,
                            textColor=INK, alignment=0, spaceAfter=2 * mm),
    "subtitle": ParagraphStyle("subtitle", parent=_base["Normal"], fontSize=10,
                               textColor=MUTED, spaceAfter=6 * mm),
    # keepWithNext: a heading never sits alone at the bottom of a page.
    "h2": ParagraphStyle("h2", parent=_base["Heading2"], fontSize=14, leading=18,
                         textColor=INK, spaceBefore=6 * mm, spaceAfter=3 * mm, keepWithNext=1),
    "h3": ParagraphStyle("h3", parent=_base["Heading3"], fontSize=11, leading=14,
                         textColor=INK, spaceBefore=2 * mm, spaceAfter=1 * mm, keepWithNext=1),
    "body": ParagraphStyle("body", parent=_base["BodyText"], fontSize=9.5, leading=13, textColor=INK),
    "small": ParagraphStyle("small", parent=_base["BodyText"], fontSize=8, leading=10, textColor=INK),
    "muted": ParagraphStyle("muted", parent=_base["BodyText"], fontSize=8.5, leading=11, textColor=MUTED),
    "bullet": ParagraphStyle("bullet", parent=_base["BodyText"], fontSize=9.5, leading=13,
                             textColor=INK, leftIndent=10, bulletIndent=0, spaceAfter=1.5 * mm),
    "stat_value": ParagraphStyle("stat_value", parent=_base["Normal"], fontSize=18, leading=22,
                                 textColor=INK, alignment=TA_CENTER, fontName="Helvetica-Bold"),
    "stat_label": ParagraphStyle("stat_label", parent=_base["Normal"], fontSize=7.5, leading=9,
                                 textColor=MUTED, alignment=TA_CENTER),
}

PAGE_W, PAGE_H = A4
MARGIN = 18 * mm
CONTENT_W = PAGE_W - 2 * MARGIN


def _p(text, style="body") -> Paragraph:
    """Paragraph from *untrusted* text: always escaped."""
    return Paragraph(escape(str(text)), STYLES[style])


def _fmt_dt(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M UTC") if value else "-"


def _fmt_num(value, digits=1) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def _fmt_pct(p: float) -> str:
    """A probability as a percentage, never rounded up to a certainty."""
    return ">99.9%" if 0.9995 <= p < 1 else f"{p:.1%}"


def _level_cell(level: str) -> Paragraph:
    color = LEVEL_COLORS.get(level, LEVEL_COLORS["UNKNOWN"]).hexval()[2:]
    return Paragraph(f'<font color="#{color}"><b>{escape(level)}</b></font>', STYLES["small"])


def _table(header: list[str], rows: list[list], widths: list[float]) -> Table:
    data = [[Paragraph(f"<b>{escape(h)}</b>", STYLES["small"]) for h in header]]
    data += [[c if isinstance(c, Paragraph) else _p(c, "small") for c in row] for row in rows]
    table = Table(data, colWidths=[w * CONTENT_W for w in widths], repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    style += [("BACKGROUND", (0, r), (-1, r), ZEBRA) for r in range(2, len(data), 2)]
    table.setStyle(TableStyle(style))
    return table


def _key_value_table(pairs: list[tuple[str, str]]) -> Table:
    data = [[Paragraph(f"<b>{escape(k)}</b>", STYLES["small"]), _p(v, "small")] for k, v in pairs]
    table = Table(data, colWidths=[0.28 * CONTENT_W, 0.72 * CONTENT_W])
    table.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return table


def _stat_grid(stats: list[tuple[str, str]]) -> Table:
    cells = [[Paragraph(escape(value), STYLES["stat_value"]), Paragraph(escape(label), STYLES["stat_label"])]
             for label, value in stats]
    per_row = 4
    rows = []
    for i in range(0, len(cells), per_row):
        chunk = cells[i:i + per_row] + [["", ""]] * (per_row - len(cells[i:i + per_row]))
        rows.append([c[0] for c in chunk])
        rows.append([c[1] for c in chunk])
    table = Table(rows, colWidths=[CONTENT_W / per_row] * per_row)
    style = [("ALIGN", (0, 0), (-1, -1), "CENTER"), ("BOX", (0, 0), (-1, -1), 0.5, RULE)]
    for r in range(0, len(rows), 2):
        style += [
            ("TOPPADDING", (0, r), (-1, r), 7),
            ("BOTTOMPADDING", (0, r + 1), (-1, r + 1), 7),
            ("LINEBELOW", (0, r + 1), (-1, r + 1), 0.5, RULE),
        ]
    style += [("LINEAFTER", (c, 0), (c, -1), 0.5, RULE) for c in range(per_row - 1)]
    table.setStyle(TableStyle(style))
    return table


def _bar_chart(title: str, labels: list[str], values: list[int], horizontal=False) -> Drawing:
    width, height = CONTENT_W / 2 - 4 * mm, 62 * mm
    drawing = Drawing(width, height)
    drawing.add(String(0, height - 10, title, fontName="Helvetica-Bold", fontSize=9, fillColor=INK))

    if not any(values):
        drawing.add(String(width / 2, height / 2, "No data yet", textAnchor="middle",
                           fontName="Helvetica", fontSize=9, fillColor=MUTED))
        return drawing

    if horizontal:
        # Horizontal charts draw the first category at the bottom; reverse so
        # the list reads top-down in the same order as the labels given.
        labels, values = labels[::-1], values[::-1]

    chart = HorizontalBarChart() if horizontal else VerticalBarChart()
    chart.x, chart.y = (62, 12) if horizontal else (28, 22)
    chart.width = width - chart.x - 12
    chart.height = height - chart.y - 22
    chart.data = [values]
    chart.categoryAxis.categoryNames = labels
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 7
    chart.categoryAxis.labels.fillColor = INK
    chart.categoryAxis.strokeColor = RULE
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = max(values) * 1.2 or 1
    chart.valueAxis.valueStep = max(1, round(max(values) * 1.2 / 4))
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 7
    chart.valueAxis.labels.fillColor = MUTED
    chart.valueAxis.strokeColor = RULE
    chart.valueAxis.gridStrokeColor = RULE
    chart.valueAxis.visibleGrid = True
    chart.barSpacing = 2
    chart.bars.strokeColor = None
    chart.barLabelFormat = "%d"
    chart.barLabels.fontName = "Helvetica"
    chart.barLabels.fontSize = 7
    chart.barLabels.fillColor = INK
    if horizontal:
        chart.barLabels.dx = 8
    else:
        chart.barLabels.nudge = 6
    for i, label in enumerate(labels):
        chart.bars[(0, i)].fillColor = LEVEL_COLORS.get(label, ACCENT)
    drawing.add(chart)
    return drawing


class _NumberedCanvas(pdf_canvas.Canvas):
    """Canvas that knows the total page count, for "Page X of Y" footers."""

    footer_text = ""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            self._draw_footer(total)
            super().showPage()
        super().save()

    def _draw_footer(self, total):
        self.saveState()
        self.setStrokeColor(RULE)
        self.setLineWidth(0.5)
        self.line(MARGIN, 12 * mm, PAGE_W - MARGIN, 12 * mm)
        self.setFont("Helvetica", 7.5)
        self.setFillColor(MUTED)
        self.drawString(MARGIN, 8 * mm, self.footer_text)
        self.drawRightString(PAGE_W - MARGIN, 8 * mm, f"Page {self._pageNumber} of {total}")
        self.restoreState()


def _summary_section(data: ReportData, title: str) -> list:
    story = [
        Paragraph(escape(title), STYLES["title"]),
        Paragraph(
            escape(f"Scanvas network vulnerability assessment · Generated {_fmt_dt(data.generated_at)}"
                   f" by {data.generated_by}"),
            STYLES["subtitle"],
        ),
    ]

    # Scope & scan history
    last = data.last_scan
    story += [
        Paragraph("Scope and scan history", STYLES["h2"]),
        _key_value_table([
            ("Authorized scope", ", ".join(data.scope) if data.scope else "Not configured"),
            ("Scans run", f"{data.total_scans} total · {data.completed_scans} completed · "
                          f"{data.failed_scans} failed · {data.in_progress_scans} in progress"),
            ("Assessment period", f"{_fmt_dt(data.first_scan_at)} to "
                                  f"{_fmt_dt(last.completed_at or last.started_at)}"
                                  if last else "No scans yet"),
            ("Most recent scan", f"{last.target} · {last.status} · started {_fmt_dt(last.started_at)}"
                                 if last else "No scans yet"),
            ("Report generated", f"{_fmt_dt(data.generated_at)} by {data.generated_by}"),
        ]),
    ]

    # Executive summary
    story += [
        Paragraph("Executive summary", STYLES["h2"]),
        _stat_grid([
            ("Assets discovered", str(len(data.assets))),
            ("Open ports", str(data.open_ports)),
            ("Vulnerabilities", str(len(data.vulnerabilities))),
            ("Average CVSS", _fmt_num(data.average_cvss)),
            ("Critical", str(data.severity_counts.get("CRITICAL", 0))),
            ("High", str(data.severity_counts.get("HIGH", 0))),
            ("Known exploited (CISA KEV)", str(data.known_exploited)),
            ("Assets with high/critical findings", str(data.assets_with_critical_or_high)),
        ]),
        Spacer(1, 4 * mm),
        Paragraph("Key findings", STYLES["h3"]),
    ]
    story += [Paragraph(escape(f), STYLES["bullet"], bulletText="•") for f in data.key_findings()]

    # Charts side by side
    charts = Table(
        [[
            _bar_chart("Vulnerabilities by severity", SEVERITIES,
                       [data.severity_counts.get(s, 0) for s in SEVERITIES]),
            _bar_chart("Assets by most severe finding", ASSET_SEVERITIES,
                       [data.asset_severity_counts.get(s, 0) for s in ASSET_SEVERITIES],
                       horizontal=True),
        ]],
        colWidths=[CONTENT_W / 2] * 2,
    )
    story += [Spacer(1, 4 * mm), KeepTogether([Paragraph("Severity overview", STYLES["h2"]), charts])]
    return story


def _top_assets_table(data: ReportData) -> list:
    story = [
        Paragraph("Priority assets", STYLES["h2"]),
        _p("Assets with known-exploited (CISA KEV) vulnerabilities first, then by highest CVSS.",
           "muted"),
    ]
    if not data.assets:
        return story + [_p("No assets discovered yet.", "muted")]
    rows = [
        [a.ip_address, a.hostname or "-", a.os, str(a.open_ports), str(a.vulnerability_count),
         str(a.known_exploited), _fmt_num(a.highest_cvss), _level_cell(a.highest_severity)]
        for a in data.top_assets
    ]
    return story + [_table(
        ["IP address", "Hostname", "OS", "Open ports", "Vulns", "KEV", "Top CVSS", "Severity"],
        rows, [0.14, 0.17, 0.2, 0.09, 0.07, 0.07, 0.11, 0.15],
    )]


def _top_vulns_table(data: ReportData) -> list:
    story = [
        Paragraph("Priority vulnerabilities", STYLES["h2"]),
        _p("Known-exploited (CISA KEV) first, then by severity and CVSS.", "muted"),
    ]
    if not data.vulnerabilities:
        return story + [_p("No vulnerabilities recorded.", "muted")]
    rows = [
        [v.cve_id, _level_cell(v.severity), _fmt_num(v.cvss), _fmt_num(v.epss, 3),
         "Yes" if v.kev_date_added else "No",
         f"{v.product} {v.version}".strip() or "-", v.asset_label, v.port_label]
        for v in data.top_vulnerabilities
    ]
    return story + [_table(["CVE", "Severity", "CVSS", "EPSS", "KEV", "Product", "Asset", "Port"],
                           rows, [0.15, 0.11, 0.07, 0.08, 0.06, 0.18, 0.23, 0.12])]


METHODOLOGY = [
    "<b>Severity:</b> each vulnerability's CVSS base score and qualitative rating as published "
    "by NVD (FIRST, CVSS v3.1 Specification, section 5: Low 0.1-3.9, Medium 4.0-6.9, "
    "High 7.0-8.9, Critical 9.0-10.0; CVEs scored only with CVSS v2 carry NVD's v2 rating).",
    "<b>Exploit likelihood:</b> FIRST's Exploit Prediction Scoring System (EPSS), the estimated "
    "probability of exploitation activity in the next 30 days.",
    "<b>Known exploitation:</b> CISA's Known Exploited Vulnerabilities (KEV) catalog, as reported "
    "in each CVE's NVD record.",
    "<b>Asset summary:</b> an asset's highest CVSS score, its most severe rating and its number of "
    "KEV-listed vulnerabilities. No combined or weighted risk score is calculated.",
    "<b>Priority order:</b> KEV-listed vulnerabilities first, then by severity and CVSS. KEV "
    "first follows CISA Binding Operational Directive 22-01, which requires US federal agencies "
    "to remediate KEV-listed vulnerabilities by set deadlines and which CISA recommends to all "
    "organizations. Ordering the rest by CVSS is a common convention; CVSS measures severity, "
    "not risk, so EPSS is reported beside it.",
]


def _methodology_section() -> list:
    return [Paragraph("Methodology and sources", STYLES["h2"])] + [
        Paragraph(item, STYLES["bullet"], bulletText="•") for item in METHODOLOGY
    ]


def _render(story: list, data: ReportData, title: str) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=18 * mm,
        title=title, author="Scanvas", subject="Network vulnerability assessment",
        creator="Scanvas (NVAS)",
    )

    class Canvas(_NumberedCanvas):
        footer_text = f"Scanvas · {title} · Generated {_fmt_dt(data.generated_at)} · Confidential"

    doc.build(story, canvasmaker=Canvas)
    return buffer.getvalue()


def build_assessment_pdf(data: ReportData) -> bytes:
    title = "Security Assessment Report"
    story = _summary_section(data, title)
    story += _top_assets_table(data)
    story += _top_vulns_table(data)

    story.append(Paragraph("Asset inventory", STYLES["h2"]))
    if data.assets:
        rows = [
            [a.ip_address, a.hostname or "-", a.os, a.vendor, a.status, str(a.open_ports),
             _fmt_dt(a.last_seen), _level_cell(a.highest_severity)]
            for a in data.assets
        ]
        story.append(_table(
            ["IP address", "Hostname", "OS", "Vendor", "Status", "Open ports", "Last seen",
             "Severity"],
            rows, [0.13, 0.15, 0.17, 0.13, 0.08, 0.08, 0.15, 0.11],
        ))
    else:
        story.append(_p("No assets discovered yet.", "muted"))
    story += _methodology_section()
    return _render(story, data, title)


MAX_DESCRIPTION_CHARS = 900


def build_vulnerability_pdf(data: ReportData) -> bytes:
    title = "Vulnerability Report"
    story = _summary_section(data, title)
    story += _top_vulns_table(data)
    story.append(Paragraph("Vulnerability details", STYLES["h2"]))

    if not data.vulnerabilities:
        story.append(_p("No vulnerabilities recorded.", "muted"))

    for v in _rank_vulnerabilities(data.vulnerabilities):
        description = v.description
        if len(description) > MAX_DESCRIPTION_CHARS:
            description = description[:MAX_DESCRIPTION_CHARS].rsplit(" ", 1)[0] + " …"
        color = LEVEL_COLORS[v.severity].hexval()[2:]
        card = [
            Paragraph(
                f'{escape(v.cve_id)}  <font size="9" color="#{color}">{escape(v.severity)}</font>',
                STYLES["h3"],
            ),
            _key_value_table([
                ("Affected asset", f"{v.asset_label} · port {v.port_label}"),
                ("Product", f"{v.product} {v.version}".strip() or "-"),
                ("CVSS / EPSS", f"{_fmt_num(v.cvss)} / {_fmt_num(v.epss, 3)}"
                                + (f" (percentile {_fmt_pct(v.epss_percentile)})" if v.epss_percentile else "")),
                ("Known exploited", f"Yes, added to CISA KEV on {v.kev_date_added}"
                                    if v.kev_date_added else "Not in CISA KEV"),
                ("CVSS vector", v.cvss_vector or "-"),
                ("Weakness", v.cwe_id or "-"),
                ("Published", v.published or "-"),
            ]),
            Spacer(1, 1.5 * mm),
            _p(description or "No description available.", "small"),
            Spacer(1, 4 * mm),
        ]
        story.append(KeepTogether(card))
    story += _methodology_section()
    return _render(story, data, title)
