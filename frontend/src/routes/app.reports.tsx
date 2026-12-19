import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { FileText, Download, ShieldAlert, Server } from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/nvas/app-shell";
import { Card, AdminOnlyNotice, ActionIcon, buttonPrimary, buttonSecondary } from "@/components/nvas/ui";
import { reportsAPI, saveResponseAsFile } from "@/lib/api";
import { ADMIN_ONLY_NOTE, useIsAdmin } from "@/lib/use-is-admin";

export const Route = createFileRoute("/app/reports")({
  head: () => ({ meta: [{ title: "Reports · Scanvas" }] }),
  component: ReportsPage,
});

type ReportFormat = { label: string; fetch: () => Promise<Response>; fallbackName: string };
type Report = { id: string; icon: typeof FileText; title: string; desc: string; formats: ReportFormat[] };

// One card per report; each card offers every format that report comes in.
const REPORTS: Report[] = [
  {
    id: "assessment",
    icon: FileText,
    title: "Security assessment",
    desc: "Executive summary, key findings, severity charts, priority assets and vulnerabilities, and the full asset inventory.",
    formats: [
      { label: "PDF", fetch: reportsAPI.exportPDF, fallbackName: "scanvas-assessment.pdf" },
    ],
  },
  {
    id: "vulnerabilities",
    icon: ShieldAlert,
    title: "Vulnerabilities",
    desc: "Every vulnerability with CVSS, severity, EPSS and CISA KEV status, known-exploited first. The PDF adds a summary and a detail card for each.",
    formats: [
      { label: "PDF", fetch: reportsAPI.exportVulnerabilitiesPDF, fallbackName: "scanvas-vulnerabilities.pdf" },
      { label: "CSV", fetch: reportsAPI.exportVulnerabilitiesCSV, fallbackName: "scanvas-vulnerabilities.csv" },
      { label: "JSON", fetch: reportsAPI.exportVulnerabilitiesJSON, fallbackName: "scanvas-vulnerabilities.json" },
    ],
  },
  {
    id: "assets",
    icon: Server,
    title: "Assets",
    desc: "Every discovered asset with its highest CVSS, most severe rating and known-exploited count. JSON also includes open ports.",
    formats: [
      { label: "CSV", fetch: reportsAPI.exportCSV, fallbackName: "scanvas-assets.csv" },
      { label: "JSON", fetch: reportsAPI.exportJSON, fallbackName: "scanvas-assets.json" },
    ],
  },
];

function ReportsPage() {
  const [downloading, setDownloading] = useState<string | null>(null);
  const isAdmin = useIsAdmin();
  const locked = isAdmin === false;

  const download = async (report: Report, format: ReportFormat) => {
    setDownloading(`${report.id}-${format.label}`);
    try {
      const response = await format.fetch();
      await saveResponseAsFile(response, format.fallbackName);
      toast.success(`${report.title} (${format.label}) downloaded`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to download report");
    } finally {
      setDownloading(null);
    }
  };

  return (
    <div>
      <PageHeader title="Reporting Center" subtitle="Download reports and raw data from your latest scans." />

      {locked && <AdminOnlyNotice action="Downloading reports" />}

      <div className="grid gap-4 md:grid-cols-3">
        {REPORTS.map((report) => (
          <Card key={report.id} className="flex flex-col">
            <div className="grid h-11 w-11 place-items-center rounded-xl border border-border bg-foreground/5">
              <report.icon className="h-5 w-5 text-accent" />
            </div>
            <div className="mt-4 text-base font-semibold">{report.title}</div>
            <p className="mt-1 flex-1 text-sm text-muted-foreground">{report.desc}</p>
            <div className="mt-4 flex flex-wrap gap-2">
              {report.formats.map((format, i) => {
                const key = `${report.id}-${format.label}`;
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => download(report, format)}
                    disabled={downloading !== null || locked}
                    title={locked ? ADMIN_ONLY_NOTE : `Download ${report.title.toLowerCase()} as ${format.label}`}
                    className={i === 0 ? buttonPrimary : buttonSecondary}
                    style={i === 0 ? { background: "var(--gradient-cyber)" } : undefined}
                  >
                    <ActionIcon locked={locked} icon={Download} />
                    {downloading === key ? "Generating…" : format.label}
                  </button>
                );
              })}
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
