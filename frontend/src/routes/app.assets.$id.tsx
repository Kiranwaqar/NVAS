import { createFileRoute, Link, notFound } from "@tanstack/react-router";
import { ArrowLeft, Cpu, HardDrive, Network, ShieldCheck, Wifi, ListChecks, Wrench } from "lucide-react";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/nvas/app-shell";
import { Card, Badge, KevBadge, severityTone, formatProbability } from "@/components/nvas/ui";
import { assetsAPI, exploitPredictionAPI, type PredictedVulnerability } from "@/lib/api";
import { formatApiDate } from "@/lib/utils";

export const Route = createFileRoute("/app/assets/$id")({
  head: () => ({ meta: [{ title: "Asset Details · Scanvas" }] }),
  component: AssetDetail,
});

function AssetDetail() {
  const { id } = Route.useParams();
  const [asset, setAsset] = useState<any | null>(null);
  const [ports, setPorts] = useState<any[]>([]);
  const [vulns, setVulns] = useState<PredictedVulnerability[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;

    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        const assetData = await assetsAPI.getById(id);
        if (!assetData || assetData.message) {
          throw new Error(assetData?.message || "Asset not found");
        }
        setAsset(assetData);
        const [portData, allVulns] = await Promise.all([
          assetsAPI.getPorts(id),
          exploitPredictionAPI.vulnerabilities(),
        ]);
        setPorts(portData);
        // Remediation priority: CISA KEV first (BOD 22-01), then CVSS.
        setVulns(
          allVulns
            .filter((v) => String(v.asset_id) === String(id))
            .sort((a, b) =>
              a.known_exploited !== b.known_exploited
                ? (a.known_exploited ? -1 : 1)
                : (b.cvss ?? 0) - (a.cvss ?? 0),
            ),
        );
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load asset");
      } finally {
        setLoading(false);
      }
    };

    load();
  }, [id]);

  if (loading) {
    return <div className="p-6 text-sm text-muted-foreground">Loading asset details…</div>;
  }

  if (error || !asset) {
    throw notFound();
  }

  const highestCvss: number | null = asset.highest_cvss ?? null;
  const highestSeverity: string = asset.highest_severity ?? "NONE";
  const knownExploited = vulns.filter((v) => v.known_exploited).length;
  const severityCounts = {
    CRITICAL: vulns.filter((v) => v.severity === "CRITICAL").length,
    HIGH: vulns.filter((v) => v.severity === "HIGH").length,
    MEDIUM: vulns.filter((v) => v.severity === "MEDIUM").length,
    LOW: vulns.filter((v) => v.severity === "LOW").length,
  };

  return (
    <div>
      <Link to="/app/assets" className="mb-4 inline-flex items-center gap-2 text-xs text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-3.5 w-3.5" /> Back to assets
      </Link>
      <PageHeader
        title={asset.hostname}
        subtitle={`${asset.ip_address} · ${asset.vendor} · ${asset.os}`}
        action={<Badge tone={severityTone(highestSeverity)}>{highestSeverity}</Badge>}
      />

      <div className="grid gap-4 lg:grid-cols-3">
        <InfoCard icon={Cpu} label="Operating System" value={asset.os} />
        <InfoCard icon={HardDrive} label="Vendor" value={asset.vendor} />
        <InfoCard icon={Network} label="MAC Address" value={<span className="font-mono">{asset.mac_address}</span>} />
        <InfoCard icon={Wifi} label="Status" value={<Badge tone={asset.host_status === "up" ? "success" : "default"}>{asset.host_status ?? "unknown"}</Badge>} />
        <InfoCard icon={ShieldCheck} label="Last Scan" value={formatApiDate(asset.last_seen)} />
        <Card>
          <div className="text-xs uppercase tracking-widest text-muted-foreground">Most Severe Finding</div>
          <div className="mt-2 flex items-end gap-2">
            <div className="text-4xl font-bold">{highestCvss != null ? highestCvss.toFixed(1) : "—"}</div>
            <div className="pb-1 text-xs text-muted-foreground">highest CVSS / 10</div>
          </div>
          <div className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">
            <Badge tone={severityTone(highestSeverity)}>{highestSeverity}</Badge>
            <span>{knownExploited} known exploited (CISA KEV)</span>
          </div>
        </Card>
      </div>

      <Card className="mt-4">
        <div className="mb-4 text-sm font-semibold">Open Ports & Services</div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[400px] text-sm">
            <thead className="text-left text-[11px] uppercase tracking-widest text-muted-foreground">
              <tr><th className="py-2">Port</th><th>Service</th><th>State</th></tr>
            </thead>
            <tbody>
              {ports.length === 0 ? (
                <tr><td colSpan={3} className="py-6 text-center text-muted-foreground">No open ports found.</td></tr>
              ) : ports.map((p, i) => (
                <tr key={i} className="border-t border-border">
                  <td className="py-3 font-mono">{p.port_number}</td>
                  <td className="font-medium">{p.service}</td>
                  <td><Badge tone={p.state === "open" ? "success" : "default"}>{p.state}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card className="mt-4 overflow-hidden p-0">
        <div className="border-b border-border px-4 py-3 text-sm font-semibold">Associated Vulnerabilities ({vulns.length})</div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[800px] text-sm">
            <thead className="bg-foreground/5 text-left text-[11px] uppercase tracking-widest text-muted-foreground">
              <tr>{["CVE", "CVSS", "Severity", "EPSS", "KEV", "AI Prediction", "Product / Version"].map((c) => <th key={c} className="px-4 py-3">{c}</th>)}</tr>
            </thead>
            <tbody>
              {vulns.length === 0 ? (
                <tr><td colSpan={7} className="px-4 py-8 text-center text-muted-foreground">No vulnerabilities detected on this asset.</td></tr>
              ) : vulns.map((v) => (
                <tr key={v.id} className="border-t border-border hover:bg-foreground/5">
                  <td className="px-4 py-3 font-mono text-primary">{v.cve}</td>
                  <td className="px-4 py-3 font-mono">{v.cvss != null ? v.cvss.toFixed(1) : "—"}</td>
                  <td className="px-4 py-3"><Badge tone={severityTone(v.severity)}>{v.severity}</Badge></td>
                  <td className="px-4 py-3 font-mono text-muted-foreground">{formatProbability(v.epss)}</td>
                  <td className="px-4 py-3">{v.known_exploited ? <KevBadge dateAdded={v.kev_date_added} /> : <span className="text-muted-foreground">—</span>}</td>
                  <td className="px-4 py-3 font-mono">{formatProbability(v.predicted_exploitation)}</td>
                  <td className="px-4 py-3 text-muted-foreground">{v.product || "Unknown"} · {v.version || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card>
          <div className="mb-2 flex items-center gap-2 text-sm font-semibold"><Wrench className="h-4 w-4 text-success" /> Vulnerability Breakdown</div>
          <div className="space-y-2 text-sm">
            {([
              ["CRITICAL", "danger"],
              ["HIGH", "warning"],
              ["MEDIUM", "info"],
              ["LOW", "success"],
            ] as const).map(([level, tone]) => (
              <div key={level} className="flex items-center justify-between">
                <Badge tone={tone}>{level}</Badge>
                <span className="font-mono">{severityCounts[level]}</span>
              </div>
            ))}
          </div>
        </Card>

        <Card className="lg:col-span-2">
          <div className="mb-2 flex items-center gap-2 text-sm font-semibold"><ListChecks className="h-4 w-4 text-primary" /> Summary</div>
          <p className="text-sm leading-relaxed text-muted-foreground">
            {vulns.length === 0 ? (
              <>No known vulnerabilities were matched to the {ports.length} services found on this asset.</>
            ) : (
              <>
                {vulns.length} vulnerabilities were matched to the {ports.length} services found on this asset. The most
                severe has a CVSS base score of <b className="text-foreground">{highestCvss?.toFixed(1) ?? "—"}</b> ({highestSeverity}).{" "}
                {knownExploited > 0 ? (
                  <><b className="text-danger">{knownExploited}</b> of them {knownExploited === 1 ? "is" : "are"} in CISA's Known Exploited
                  Vulnerabilities catalog (confirmed exploitation). CISA recommends prioritizing these (BOD 22-01), so they are listed first above.</>
                ) : (
                  <>None is in CISA's Known Exploited Vulnerabilities catalog; they are listed by CVSS above.</>
                )}
              </>
            )}
          </p>
        </Card>
      </div>
    </div>
  );
}

function InfoCard({ icon: Icon, label, value }: { icon: any; label: string; value: any }) {
  return (
    <Card>
      <div className="flex items-center gap-2 text-xs uppercase tracking-widest text-muted-foreground">
        <Icon className="h-3.5 w-3.5 text-accent" /> {label}
      </div>
      <div className="mt-2 text-base font-semibold">{value}</div>
    </Card>
  );
}
