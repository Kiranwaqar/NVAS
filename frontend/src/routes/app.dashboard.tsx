import { createFileRoute, Link } from "@tanstack/react-router";
import { motion } from "framer-motion";
import {
  Server, Wifi, Network, ShieldAlert, Activity, CheckCircle2, GaugeCircle, ServerCog, ArrowUpRight,
} from "lucide-react";
import {
  PieChart, Pie, Cell, ResponsiveContainer, Tooltip,
} from "recharts";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/nvas/app-shell";
import { Card, StatCard, Badge, riskTone } from "@/components/nvas/ui";
import { Counter } from "@/components/nvas/counter";
import { assetsAPI, dashboardAPI, aiRiskAPI, scanAPI } from "@/lib/api";

export const Route = createFileRoute("/app/dashboard")({
  head: () => ({ meta: [{ title: "Dashboard · Scanvas" }] }),
  component: Dashboard,
});

const COLORS = ["var(--color-primary)", "var(--color-secondary)", "var(--color-accent)", "var(--color-success)", "var(--color-warning)"];
const RISK_COLORS: Record<string, string> = {
  LOW: "var(--color-success)",
  MEDIUM: "var(--color-secondary)",
  HIGH: "var(--color-warning)",
  CRITICAL: "var(--color-danger)",
};

function Dashboard() {
  const [summary, setSummary] = useState<{ total_assets: number; active_assets: number } | null>(null);
  const [networkSummary, setNetworkSummary] = useState<{ total_assets: number; active_hosts: number; total_ports: number } | null>(null);
  const [dashboardSummary, setDashboardSummary] = useState<{ severity: { critical: number; high: number; medium: number; low: number } } | null>(null);
  const [aiSummary, setAiSummary] = useState<{ composite_risk: number; assets_at_risk: number } | null>(null);
  const [riskDist, setRiskDist] = useState<Record<string, number>>({});
  const [osDist, setOsDist] = useState<{ os: string; count: number }[]>([]);
  const [topRiskyAssets, setTopRiskyAssets] = useState<any[]>([]);
  const [topVulns, setTopVulns] = useState<any[]>([]);
  const [scanCounts, setScanCounts] = useState({ running: 0, completed: 0 });
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      setError(null);
      try {
        const [
          assetsSummary, networkSummaryData, dashSummary, aiRiskSummary,
          risk, os, riskyAssets, vulns, history,
        ] = await Promise.all([
          assetsAPI.summary(),
          assetsAPI.networkSummary(),
          dashboardAPI.summary(),
          aiRiskAPI.summary(),
          dashboardAPI.riskDistribution(),
          dashboardAPI.operatingSystems(),
          dashboardAPI.topRiskyAssets(),
          aiRiskAPI.vulnerabilities(),
          scanAPI.getHistory(),
        ]);
        setSummary(assetsSummary);
        setNetworkSummary(networkSummaryData);
        setDashboardSummary(dashSummary);
        setAiSummary(aiRiskSummary);
        setRiskDist(risk);
        setOsDist(os);
        setTopRiskyAssets(riskyAssets);
        setTopVulns([...vulns].sort((a: any, b: any) => b.ai_risk_score - a.ai_risk_score).slice(0, 5));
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
  const avgRisk = aiSummary?.composite_risk ?? 0;
  const assetsAtRisk = aiSummary?.assets_at_risk ?? 0;

  const riskDistData = Object.entries(riskDist).map(([name, value]) => ({
    name, value, color: RISK_COLORS[name] ?? "var(--color-primary)",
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
          { icon: GaugeCircle, label: "Average Risk", value: <Counter to={avgRisk} />, accent: "secondary" as const },
          { icon: ServerCog, label: "Assets at Risk", value: <Counter to={assetsAtRisk} />, accent: "warning" as const },
        ].map((s, i) => (
          <motion.div key={i} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.04 }}>
            <StatCard {...s} />
          </motion.div>
        ))}
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <Card>
          <ChartHeader title="Risk Distribution" subtitle="Assets by calculated risk level" />
          <div className="h-64">
            <ResponsiveContainer>
              <PieChart>
                <Pie data={riskDistData} dataKey="value" nameKey="name" innerRadius={55} outerRadius={90} paddingAngle={2}>
                  {riskDistData.map((d, i) => <Cell key={i} fill={d.color} />)}
                </Pie>
                <Tooltip contentStyle={tooltipStyle} />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="grid grid-cols-2 gap-2 text-xs">
            {riskDistData.map((d) => (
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
                <Tooltip contentStyle={tooltipStyle} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <div className="mt-4">
        <Card>
          <ChartHeader title="Top Risky Assets" subtitle="Highest calculated risk score" />
          <div className="overflow-x-auto">
            <table className="w-full min-w-[600px] text-sm">
              <thead className="text-left text-[11px] uppercase tracking-widest text-muted-foreground">
                <tr><th className="py-2">Host</th><th>IP</th><th>Risk Score</th><th>Level</th></tr>
              </thead>
              <tbody>
                {topRiskyAssets.length === 0 ? (
                  <tr><td colSpan={4} className="py-6 text-center text-muted-foreground">No assets scored yet — run a scan first.</td></tr>
                ) : topRiskyAssets.map((a) => (
                  <tr key={a.id} className="border-t border-border">
                    <td className="py-3 font-medium">{a.hostname || a.ip_address}</td>
                    <td className="font-mono text-muted-foreground">{a.ip_address}</td>
                    <td className="font-mono">{a.risk_score}</td>
                    <td><Badge tone={riskTone(a.risk_level)}>{a.risk_level}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      <div className="mt-4">
        <Card>
          <ChartHeader title="Top Vulnerabilities" subtitle="By AI-predicted risk score" />
          <ul className="space-y-2">
            {topVulns.length === 0 ? (
              <li className="p-3 text-sm text-muted-foreground">No vulnerabilities scored yet — run a scan first.</li>
            ) : topVulns.map((v) => (
              <li key={v.id} className="flex items-center gap-3 rounded-lg border border-border bg-foreground/5 p-2.5">
                <div className="grid h-9 w-9 place-items-center rounded-md bg-danger/15 text-xs font-bold text-danger">{Math.round(v.ai_risk_score)}</div>
                <div className="min-w-0 flex-1">
                  <div className="font-mono text-xs text-primary">{v.cve}</div>
                  <div className="truncate text-xs text-muted-foreground">{v.product} {v.version}</div>
                </div>
                <Badge tone={riskTone(v.severity)}>{v.severity}</Badge>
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

export const tooltipStyle = {
  background: "var(--color-popover)",
  border: "1px solid var(--color-border)",
  borderRadius: 12,
  fontSize: 12,
  color: "var(--color-foreground)",
};
