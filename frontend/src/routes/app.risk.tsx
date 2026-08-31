import { createFileRoute } from "@tanstack/react-router";
import { Brain, TrendingDown, Zap, ShieldCheck, RefreshCw } from "lucide-react";
import { AreaChart, Area, LineChart, Line, RadialBarChart, RadialBar, ResponsiveContainer, XAxis, YAxis, Tooltip, CartesianGrid } from "recharts";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/nvas/app-shell";
import { Card, StatCard, Badge, riskTone } from "@/components/nvas/ui";
import { Counter } from "@/components/nvas/counter";
import { AI_RISK_TREND } from "@/lib/nvas-data";
import { aiRiskAPI } from "@/lib/api";
import { ChartHeader, tooltipStyle } from "./app.dashboard";

export const Route = createFileRoute("/app/risk")({
  head: () => ({ meta: [{ title: "AI Risk Analysis · Scanvas" }] }),
  component: RiskPage,
});

type AiRiskSummary = { composite_risk: number; security_score: number; vulnerabilities_scored: number; assets_at_risk: number };
type AiRiskVuln = { id: number; cve: string; severity: string; cvss: number; description: string | null; ai_risk_score: number };
type AiRiskAsset = { asset_id: number; hostname: string | null; ip_address: string | null; ai_risk_score: number; ai_risk_level: string; vulnerability_count: number };
type ModelInfo = { algorithm: string; accuracy: number; feature_importances: Record<string, number> };

const FEATURE_LABELS: Record<string, string> = {
  cvss_score: "CVSS",
  epss_score: "EPSS",
  epss_percentile: "EPSS Percentile",
  severity_ordinal: "Severity Level",
};

function RiskPage() {
  const [summary, setSummary] = useState<AiRiskSummary | null>(null);
  const [topVulns, setTopVulns] = useState<AiRiskVuln[]>([]);
  const [topAssets, setTopAssets] = useState<AiRiskAsset[]>([]);
  const [modelInfo, setModelInfo] = useState<ModelInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        const [summaryData, vulnsData, assetsData, modelData] = await Promise.all([
          aiRiskAPI.summary(),
          aiRiskAPI.vulnerabilities(),
          aiRiskAPI.assets(6),
          aiRiskAPI.modelInfo(),
        ]);
        setSummary(summaryData);
        setTopVulns([...vulnsData].sort((a, b) => b.ai_risk_score - a.ai_risk_score).slice(0, 6));
        setTopAssets(assetsData);
        setModelInfo(modelData);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load AI risk data");
      } finally {
        setLoading(false);
      }
    };

    load();
  }, []);

  const composite = summary?.composite_risk ?? 0;
  const securityScore = summary?.security_score ?? 100;
  const radial = [{ name: "AI Risk", value: composite, fill: "var(--color-primary)" }];

  return (
    <div>
      <PageHeader
        title="AI Risk Analysis"
        subtitle="Composite scoring blends CVSS, EPSS, asset importance, exposure and threat intel."
        action={
          <div className="inline-flex items-center gap-2 rounded-xl border border-success/30 bg-success/10 px-3 py-2 text-xs text-success">
            <RefreshCw className="h-3.5 w-3.5 animate-spin-slow" /> Recalculated 2 min ago
          </div>
        }
      />

      {error && <div className="mb-4 rounded-xl border border-danger/20 bg-danger/10 p-3 text-sm text-danger">{error}</div>}

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <StatCard icon={Brain} label="AI Security Score" value={<><Counter to={securityScore} />/100</>} accent="primary" sub="Higher is safer" />
        <StatCard icon={Zap} label="Composite Risk" value={<Counter to={composite} />} accent="danger" sub={`${summary?.vulnerabilities_scored ?? 0} vulnerabilities scored`} />
        <StatCard icon={ShieldCheck} label="Assets at Risk" value={<Counter to={summary?.assets_at_risk ?? 0} />} accent="warning" />
        <StatCard icon={TrendingDown} label="Model Accuracy" value={modelInfo ? `${Math.round(modelInfo.accuracy * 100)}%` : "—"} accent="success" sub={modelInfo?.algorithm ?? "Loading…"} />
      </div>

      <div className="mt-6 grid gap-4 lg:grid-cols-3">
        <Card>
          <ChartHeader title="Composite Risk Gauge" subtitle="Live weighted score" />
          <div className="h-60">
            <ResponsiveContainer>
              <RadialBarChart cx="50%" cy="55%" innerRadius="65%" outerRadius="100%" data={radial} startAngle={210} endAngle={-30}>
                <RadialBar dataKey="value" cornerRadius={20} background={{ fill: "color-mix(in oklab, var(--color-primary) 10%, transparent)" }} />
              </RadialBarChart>
            </ResponsiveContainer>
          </div>
          <div className="-mt-12 text-center">
            <div className="text-4xl font-bold gradient-text">{composite}</div>
            <div className="text-xs text-muted-foreground">Composite AI Risk</div>
          </div>
        </Card>

        <Card className="lg:col-span-2">
          <ChartHeader title="Risk & Health Trend" subtitle="12-month composite movement" />
          <div className="h-60">
            <ResponsiveContainer>
              <AreaChart data={AI_RISK_TREND}>
                <defs>
                  <linearGradient id="rr" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="var(--color-danger)" stopOpacity={0.4} /><stop offset="100%" stopColor="var(--color-danger)" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="hh" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="var(--color-success)" stopOpacity={0.4} /><stop offset="100%" stopColor="var(--color-success)" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="var(--color-border)" strokeDasharray="3 3" />
                <XAxis dataKey="month" stroke="var(--color-muted-foreground)" fontSize={11} />
                <YAxis stroke="var(--color-muted-foreground)" fontSize={11} />
                <Tooltip contentStyle={tooltipStyle} />
                <Area dataKey="composite" stroke="var(--color-danger)" strokeWidth={2} fill="url(#rr)" />
                <Area dataKey="health" stroke="var(--color-success)" strokeWidth={2} fill="url(#hh)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card>
          <ChartHeader title="Highest Risk Vulnerabilities" subtitle="Prioritised by AI-predicted score" />
          <ul className="space-y-2">
            {topVulns.length === 0 ? (
              <li className="p-3 text-sm text-muted-foreground">
                {loading ? "Loading…" : "No vulnerabilities scored yet — run a scan first."}
              </li>
            ) : topVulns.map((v) => (
              <li key={v.id} className="flex items-center gap-3 rounded-xl border border-border bg-foreground/5 p-3">
                <div className="grid h-10 w-10 place-items-center rounded-lg bg-danger/15 text-danger font-bold">{Math.round(v.ai_risk_score)}</div>
                <div className="flex-1 min-w-0">
                  <div className="font-mono text-xs text-primary">{v.cve}</div>
                  <div className="truncate text-sm">{v.description || "No description available."}</div>
                </div>
                <Badge tone={riskTone(v.severity)}>{v.severity}</Badge>
              </li>
            ))}
          </ul>
        </Card>

        <Card>
          <ChartHeader title="Highest Risk Assets" subtitle="Aggregated AI score per host" />
          <ul className="space-y-2">
            {topAssets.length === 0 ? (
              <li className="p-3 text-sm text-muted-foreground">
                {loading ? "Loading…" : "No assets scored yet — run a scan first."}
              </li>
            ) : topAssets.map((a) => (
              <li key={a.asset_id} className="flex items-center gap-3 rounded-xl border border-border bg-foreground/5 p-3">
                <div className="grid h-10 w-10 place-items-center rounded-lg bg-warning/15 text-warning font-bold">{Math.round(a.ai_risk_score)}</div>
                <div className="flex-1 min-w-0">
                  <div className="truncate text-sm font-medium">{a.hostname || a.ip_address}</div>
                  <div className="font-mono text-xs text-muted-foreground">{a.ip_address} · {a.vulnerability_count} CVEs</div>
                </div>
                <Badge tone={riskTone(a.ai_risk_level)}>{a.ai_risk_level}</Badge>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <Card className="mt-4">
        <ChartHeader title="How the composite AI score works" subtitle={modelInfo ? `${modelInfo.algorithm} · feature importances from the trained model` : undefined} />
        <div className="grid gap-3 md:grid-cols-4">
          {Object.entries(modelInfo?.feature_importances ?? {}).map(([key, weight]) => (
            <div key={key} className="rounded-xl border border-border bg-foreground/5 p-3">
              <div className="text-xs uppercase tracking-widest text-muted-foreground">{FEATURE_LABELS[key] ?? key}</div>
              <div className="mt-1 text-xl font-bold gradient-text">{Math.round(weight * 100)}%</div>
              <div className="mt-1 text-xs text-muted-foreground">Contribution to the model's prediction</div>
            </div>
          ))}
        </div>
      </Card>

      <Card className="mt-4">
        <ChartHeader title="Monthly Improvement" />
        <div className="h-56">
          <ResponsiveContainer>
            <LineChart data={AI_RISK_TREND}>
              <CartesianGrid stroke="var(--color-border)" strokeDasharray="3 3" />
              <XAxis dataKey="month" stroke="var(--color-muted-foreground)" fontSize={11} />
              <YAxis stroke="var(--color-muted-foreground)" fontSize={11} />
              <Tooltip contentStyle={tooltipStyle} />
              <Line dataKey="health" stroke="var(--color-primary)" strokeWidth={2} dot={{ r: 3 }} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </Card>
    </div>
  );
}
