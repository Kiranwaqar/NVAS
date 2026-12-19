import { createFileRoute, Link } from "@tanstack/react-router";
import { motion } from "framer-motion";
import {
  Server, Wifi, Network, ShieldAlert, Activity, CheckCircle2, Siren, ServerCog, ArrowUpRight,
} from "lucide-react";
import {
  PieChart, Pie, Cell, ResponsiveContainer, Tooltip,
} from "recharts";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/nvas/app-shell";
import { Card, StatCard, Badge, KevBadge, severityTone, formatProbability } from "@/components/nvas/ui";
import { Counter } from "@/components/nvas/counter";
import { assetsAPI, dashboardAPI, scanAPI } from "@/lib/api";
import { tooltipProps } from "@/lib/chart-tooltip";

export const Route = createFileRoute("/app/dashboard")({
  head: () => ({ meta: [{ title: "Dashboard · Scanvas" }] }),
  component: Dashboard,
});

const COLORS = ["var(--color-primary)", "var(--color-secondary)", "var(--color-accent)", "var(--color-success)", "var(--color-warning)"];
// CVSS qualitative severity ratings (FIRST CVSS v3.1, section 5).
const SEVERITY_COLORS: Record<string, string> = {
  NONE: "var(--color-muted-foreground)",
  LOW: "var(--color-success)",
  MEDIUM: "var(--color-secondary)",
  HIGH: "var(--color-warning)",
  CRITICAL: "var(--color-danger)",
};

function Dashboard() {
  const [summary, setSummary] = useState<{ total_assets: number; active_assets: number } | null>(null);
  const [networkSummary, setNetworkSummary] = useState<{ total_assets: number; active_hosts: number; total_ports: number } | null>(null);
  const [dashboardSummary, setDashboardSummary] = useState<{
    known_exploited_vulnerabilities: number;
    severity: { critical: number; high: number; medium: number; low: number };
  } | null>(null);
  const [severityDist, setSeverityDist] = useState<Record<string, number>>({});
  const [osDist, setOsDist] = useState<{ os: string; count: number }[]>([]);
  const [priorityAssets, setPriorityAssets] = useState<any[]>([]);
  const [topVulns, setTopVulns] = useState<any[]>([]);
  const [scanCounts, setScanCounts] = useState({ running: 0, completed: 0 });
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      setError(null);
      try {
        const [
          assetsSummary, networkSummaryData, dashSummary,
          severity, os, assets, vulns, history,
        ] = await Promise.all([
          assetsAPI.summary(),
          assetsAPI.networkSummary(),
          dashboardAPI.summary(),
          dashboardAPI.assetSeverityDistribution(),
          dashboardAPI.operatingSystems(),
          dashboardAPI.priorityAssets(),
          dashboardAPI.topVulnerabilities(),
          scanAPI.getHistory(),
        ]);
        setSummary(assetsSummary);
        setNetworkSummary(networkSummaryData);
        setDashboardSummary(dashSummary);
        setSeverityDist(severity);
        setOsDist(os);
        setPriorityAssets(assets);
        setTopVulns(vulns.slice(0, 5));
        setScanCounts({
          running: history.filter((s: any) => s.status === "running").length,
          completed: history.filter((s: any) => (s.status ?? "").startsWith("completed")).length,
        });
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load dashboard data");
      }
    };

    load();
  }, []);

  const totalAssets = summary?.total_assets ?? 0;
  const onlineHosts = networkSummary?.active_hosts ?? 0;
  const openPorts = networkSummary?.total_ports ?? 0;
  const criticalVulns = dashboardSummary?.severity.critical ?? 0;
  const knownExploited = dashboardSummary?.known_exploited_vulnerabilities ?? 0;
  const assetsCriticalOrHigh = (severityDist.CRITICAL ?? 0) + (severityDist.HIGH ?? 0);

  const severityDistData = Object.entries(severityDist).map(([name, value]) => ({
    name, value, color: SEVERITY_COLORS[name] ?? "var(--color-primary)",
  }));
  const osDistData = osDist.map((d) => ({ name: d.os, value: d.count }));

  return (
    <div>
      <PageHeader
        title="Security Operations Overview"
        subtitle={error ?? "Real-time posture across discovered assets, exposures and active scans."}
        action={
          <Link to="/app/scan" className="inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold text-primary-foreground glow-primary" style={{ background: "var(--gradient-cyber)" }}>
            New Scan <ArrowUpRight className="h-4 w-4" />
          </Link>
        }
      />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {[
          { icon: Server, label: "Total Assets", value: <Counter to={totalAssets} />, accent: "primary" as const },
          { icon: Wifi, label: "Online Hosts", value: <Counter to={onlineHosts} />, accent: "success" as const },
          { icon: Network, label: "Open Ports", value: <Counter to={openPorts} />, accent: "secondary" as const },
          { icon: ShieldAlert, label: "Critical Vulns", value: <Counter to={criticalVulns} />, accent: "danger" as const },
          { icon: Activity, label: "Running Scans", value: <Counter to={scanCounts.running} />, accent: "warning" as const },
          { icon: CheckCircle2, label: "Completed Scans", value: <Counter to={scanCounts.completed} />, accent: "success" as const },
          { icon: Siren, label: "Known Exploited", value: <Counter to={knownExploited} />, sub: "In CISA KEV", accent: "danger" as const },
          { icon: ServerCog, label: "Assets Critical/High", value: <Counter to={assetsCriticalOrHigh} />, sub: "By most severe finding", accent: "warning" as const },
        ].map((s, i) => (
          <motion.div key={i} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.04 }}>
            <StatCard {...s} />
          </motion.div>
        ))}
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <Card>
          <ChartHeader title="Asset Severity" subtitle="Assets by their most severe finding (CVSS rating)" />
          <div className="h-64">
            <ResponsiveContainer>
              <PieChart>
                <Pie data={severityDistData} dataKey="value" nameKey="name" innerRadius={55} outerRadius={90} paddingAngle={2}>
                  {severityDistData.map((d, i) => <Cell key={i} fill={d.color} />)}
                </Pie>
                <Tooltip {...tooltipProps} />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="grid grid-cols-2 gap-2 text-xs">
            {severityDistData.map((d) => (
              <div key={d.name} className="flex items-center justify-between rounded-lg border border-border bg-foreground/5 px-2.5 py-1.5">
                <span className="flex items-center gap-2"><span className="h-2 w-2 rounded-full" style={{ background: d.color }} />{d.name}</span>
                <span className="font-mono">{d.value}</span>
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <ChartHeader title="Operating Systems" subtitle="Distribution across inventory" />
          <div className="h-64">
            <ResponsiveContainer>
              <PieChart>
                <Pie data={osDistData} dataKey="value" nameKey="name" outerRadius={90} label={{ fontSize: 10, fill: "var(--color-muted-foreground)" }}>
                  {osDistData.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                </Pie>
                <Tooltip {...tooltipProps} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <div className="mt-4">
        <Card>
          <ChartHeader
            title="Priority Assets"
            subtitle="Known-exploited (CISA KEV) vulnerabilities first, then highest CVSS"
          />
          <div className="overflow-x-auto">
            <table className="w-full min-w-[600px] text-sm">
              <thead className="text-left text-[11px] uppercase tracking-widest text-muted-foreground">
                <tr><th className="py-2">Host</th><th>IP</th><th>Known Exploited</th><th>Highest CVSS</th><th>Severity</th></tr>
              </thead>
              <tbody>
                {priorityAssets.length === 0 ? (
                  <tr><td colSpan={5} className="py-6 text-center text-muted-foreground">No vulnerable assets yet — run a scan first.</td></tr>
                ) : priorityAssets.map((a) => (
                  <tr key={a.id} className="border-t border-border">
                    <td className="py-3 font-medium">{a.hostname || a.ip_address}</td>
                    <td className="font-mono text-muted-foreground">{a.ip_address}</td>
                    <td className="font-mono">{a.known_exploited_count > 0 ? <span className="text-danger">{a.known_exploited_count}</span> : 0}</td>
                    <td className="font-mono">{a.highest_cvss?.toFixed(1) ?? "—"}</td>
                    <td><Badge tone={severityTone(a.highest_severity)}>{a.highest_severity}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      <div className="mt-4">
        <Card>
          <ChartHeader
            title="Priority Vulnerabilities"
            subtitle="Known-exploited (CISA KEV) first, then by CVSS base score"
          />
          <ul className="space-y-2">
            {topVulns.length === 0 ? (
              <li className="p-3 text-sm text-muted-foreground">No vulnerabilities found yet — run a scan first.</li>
            ) : topVulns.map((v, i) => (
              <li key={`${v.cve}-${i}`} className="flex items-center gap-3 rounded-lg border border-border bg-foreground/5 p-2.5">
                <div className="grid h-9 w-9 place-items-center rounded-md bg-danger/15 text-xs font-bold text-danger" title="CVSS base score">{v.cvss?.toFixed(1) ?? "—"}</div>
                <div className="min-w-0 flex-1">
                  <div className="font-mono text-xs text-primary">{v.cve}</div>
                  <div className="truncate text-xs text-muted-foreground">
                    {v.product} {v.version} · EPSS {formatProbability(v.epss)}
                  </div>
                </div>
                {v.known_exploited && <KevBadge />}
                <Badge tone={severityTone(v.severity)}>{v.severity}</Badge>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}

export function ChartHeader({ title, subtitle }: { title: string; subtitle?: string }) {
  return (
    <div className="mb-4 flex items-start justify-between">
      <div>
        <div className="text-sm font-semibold">{title}</div>
        {subtitle && <div className="text-xs text-muted-foreground">{subtitle}</div>}
      </div>
    </div>
  );
}
