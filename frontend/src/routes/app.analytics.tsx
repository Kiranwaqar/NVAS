import { createFileRoute } from "@tanstack/react-router";
import { BarChart, Bar, PieChart, Pie, Cell, LineChart, Line, ResponsiveContainer, XAxis, YAxis, Tooltip, CartesianGrid } from "recharts";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/nvas/app-shell";
import { Card } from "@/components/nvas/ui";
import { dashboardAPI } from "@/lib/api";
import { ChartHeader } from "./app.dashboard";
import { tooltipProps } from "@/lib/chart-tooltip";

export const Route = createFileRoute("/app/analytics")({
  head: () => ({ meta: [{ title: "Analytics · Scanvas" }] }),
  component: AnalyticsPage,
});

const COLORS = ["var(--color-primary)", "var(--color-secondary)", "var(--color-accent)", "var(--color-success)", "var(--color-warning)"];

function AnalyticsPage() {
  const [vendors, setVendors] = useState<{ name: string; value: number }[]>([]);
  const [osDist, setOsDist] = useState<{ name: string; value: number }[]>([]);
  const [vulnTrend, setVulnTrend] = useState<{ month: string; count: number }[]>([]);
  const [topVulns, setTopVulns] = useState<{ cve: string; cvss: number }[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      setError(null);
      try {
        const [vendorData, osData, trendData, vulnData] = await Promise.all([
          dashboardAPI.vendors(),
          dashboardAPI.operatingSystems(),
          dashboardAPI.vulnerabilityTrends(),
          dashboardAPI.topVulnerabilities(),
        ]);
        setVendors(vendorData.map((v: any) => ({ name: v.vendor, value: v.count })));
        setOsDist(osData.map((o: any) => ({ name: o.os, value: o.count })));
        setVulnTrend(trendData);
        setTopVulns(vulnData.map((v: any) => ({ cve: v.cve, cvss: v.cvss ?? 0 })));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load analytics data");
      }
    };

    load();
  }, []);

  return (
    <div>
      {error && <div className="mb-4 rounded-xl border border-danger/20 bg-danger/10 p-3 text-sm text-danger">{error}</div>}
      <PageHeader title="Analytics" subtitle="Vendor, OS, and vulnerability trends across your discovered assets." />

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card>
          <ChartHeader title="Vendor Distribution" />
          <div className="h-64">
            <ResponsiveContainer>
              <PieChart>
                <Pie data={vendors} dataKey="value" nameKey="name" outerRadius={95} innerRadius={50}>
                  {vendors.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                </Pie>
                <Tooltip {...tooltipProps} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <ChartHeader title="OS Distribution" />
          <div className="h-64">
            <ResponsiveContainer>
              <BarChart data={osDist}>
                <CartesianGrid stroke="var(--color-border)" strokeDasharray="3 3" />
                <XAxis dataKey="name" stroke="var(--color-muted-foreground)" fontSize={11} />
                <YAxis stroke="var(--color-muted-foreground)" fontSize={11} />
                <Tooltip {...tooltipProps} />
                <Bar dataKey="value" radius={[8, 8, 0, 0]} fill="var(--color-accent)" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <ChartHeader title="Vulnerabilities Over Time" subtitle="Newly discovered per month" />
          <div className="h-64">
            <ResponsiveContainer>
              <LineChart data={vulnTrend}>
                <CartesianGrid stroke="var(--color-border)" strokeDasharray="3 3" />
                <XAxis dataKey="month" stroke="var(--color-muted-foreground)" fontSize={11} />
                <YAxis stroke="var(--color-muted-foreground)" fontSize={11} />
                <Tooltip {...tooltipProps} />
                <Line dataKey="count" stroke="var(--color-warning)" strokeWidth={2} dot={{ r: 3 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <ChartHeader title="Top Vulnerabilities" subtitle="Known-exploited (CISA KEV) first, then by CVSS score" />
          <div className="h-64">
            <ResponsiveContainer>
              <BarChart data={topVulns} layout="vertical">
                <CartesianGrid stroke="var(--color-border)" strokeDasharray="3 3" />
                <XAxis type="number" domain={[0, 10]} stroke="var(--color-muted-foreground)" fontSize={11} />
                <YAxis dataKey="cve" type="category" stroke="var(--color-muted-foreground)" fontSize={11} width={120} />
                <Tooltip {...tooltipProps} />
                <Bar dataKey="cvss" radius={[0, 8, 8, 0]} fill="var(--color-danger)" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>
    </div>
  );
}
