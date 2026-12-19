import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { FileText, FileJson, FileSpreadsheet, Download, ShieldAlert } from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/nvas/app-shell";
import { Card, Badge } from "@/components/nvas/ui";
import { reportsAPI, saveResponseAsFile } from "@/lib/api";
import { ADMIN_ONLY_NOTE, useIsAdmin } from "@/lib/use-is-admin";

export const Route = createFileRoute("/app/reports")({
  head: () => ({ meta: [{ title: "Reports · Scanvas" }] }),
  component: ReportsPage,
});

const REPORTS = [
  {
    id: "assessment",
    icon: FileText,
    title: "Security assessment",
    desc: "Executive summary, key findings, severity charts, priority assets and vulnerabilities, and the full asset inventory.",
    tone: "danger" as const,
    label: "PDF",
    fetch: reportsAPI.exportPDF,
    fallbackName: "scanvas-assessment.pdf",
  },
  {
    id: "vulnerabilities",
    icon: ShieldAlert,
    title: "Vulnerability report",
    desc: "The same summary plus a detailed card for every vulnerability, known-exploited (CISA KEV) first.",
    tone: "warning" as const,
    label: "PDF",
    fetch: reportsAPI.exportVulnerabilitiesPDF,
    fallbackName: "scanvas-vulnerabilities.pdf",
  },
  {
    id: "csv",
    icon: FileSpreadsheet,
    title: "Asset data",
    desc: "Assets with their highest CVSS, most severe rating and number of known-exploited (CISA KEV) vulnerabilities.",
    tone: "success" as const,
    label: "CSV",
    fetch: reportsAPI.exportCSV,
    fallbackName: "scanvas-assets.csv",
  },
  {
    id: "json",
    icon: FileJson,
    title: "Asset data",
    desc: "Assets with their ports, for integrations and scripts.",
    tone: "info" as const,
    label: "JSON",
    fetch: reportsAPI.exportJSON,
    fallbackName: "scanvas-assets.json",
  },
  {
    id: "vulnerabilities-csv",
    icon: FileSpreadsheet,
    title: "Vulnerability data",
    desc: "Every vulnerability with CVSS, severity, EPSS, CISA KEV status and date, CVSS vector and CWE.",
    tone: "success" as const,
    label: "CSV",
    fetch: reportsAPI.exportVulnerabilitiesCSV,
    fallbackName: "scanvas-vulnerabilities.csv",
  },
  {
    id: "vulnerabilities-json",
    icon: FileJson,
    title: "Vulnerability data",
    desc: "The same vulnerability data, for integrations and scripts.",
    tone: "info" as const,
    label: "JSON",
    fetch: reportsAPI.exportVulnerabilitiesJSON,
    fallbackName: "scanvas-vulnerabilities.json",
  },
];

function ReportsPage() {
  const [downloading, setDownloading] = useState<string | null>(null);
  const isAdmin = useIsAdmin();
  const locked = isAdmin === false;

  const downloadReport = async (report: (typeof REPORTS)[number]) => {
    setDownloading(report.id);
    try {
      const response = await report.fetch();
      await saveResponseAsFile(response, report.fallbackName);
      toast.success(`${report.title} (${report.label}) downloaded`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to download report");
    } finally {
      setDownloading(null);
    }
  };

  return (
    <div>
      <PageHeader
        title="Reporting Center"
        subtitle="Download assessment reports and raw data from your latest scans. Exports require an administrator account."
      />

      {locked && (
        <div className="mb-4 rounded-xl border border-warning/30 bg-warning/10 px-4 py-3 text-sm text-warning">
          {ADMIN_ONLY_NOTE}
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {REPORTS.map((report) => (
          <Card key={report.id} className="group relative flex flex-col overflow-hidden">
            <div className="flex items-start justify-between">
              <div className="grid h-11 w-11 place-items-center rounded-xl bg-foreground/5 border border-border">
                <report.icon className="h-5 w-5 text-accent" />
              </div>
              <Badge tone={report.tone}>{report.label}</Badge>
            </div>
            <div className="mt-4 text-base font-semibold">{report.title}</div>
            <p className="mt-1 flex-1 text-sm text-muted-foreground">{report.desc}</p>
            <div className="mt-4">
              <button
                type="button"
                onClick={() => downloadReport(report)}
                disabled={downloading !== null || locked}
                title={locked ? ADMIN_ONLY_NOTE : undefined}
                className="inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold text-primary-foreground glow-primary disabled:cursor-not-allowed disabled:opacity-50"
                style={{ background: "var(--gradient-cyber)" }}
              >
                <Download className="h-4 w-4" />{" "}
                {locked ? "Admins only" : downloading === report.id ? "Generating…" : "Download"}
              </button>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
