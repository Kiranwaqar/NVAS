import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { FileText, FileJson, FileSpreadsheet, Download } from "lucide-react";
import { toast } from "sonner";
import { PageHeader } from "@/components/nvas/app-shell";
import { Card, Badge } from "@/components/nvas/ui";
import { reportsAPI } from "@/lib/api";

export const Route = createFileRoute("/app/reports")({
  head: () => ({ meta: [{ title: "Reports · Scanvas" }] }),
  component: ReportsPage,
});

function ReportsPage() {
  const [downloading, setDownloading] = useState<string | null>(null);

  const downloadReport = async (type: "json" | "csv" | "pdf") => {
    setDownloading(type);
    try {
      const response =
        type === "json"
          ? await reportsAPI.exportJSON()
          : type === "csv"
            ? await reportsAPI.exportCSV()
            : await reportsAPI.exportPDF();

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `scanvas-report.${type}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      toast.success(`${type.toUpperCase()} report downloaded`);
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
        subtitle="Export your discovered assets as a real report file."
      />

      <div className="grid gap-4 md:grid-cols-3">
        {[
          {
            icon: FileText,
            title: "Export PDF",
            desc: "Asset summary as a PDF document.",
            tone: "danger" as const,
            type: "pdf" as const,
            label: "PDF",
          },
          {
            icon: FileSpreadsheet,
            title: "Export CSV",
            desc: "Asset data in spreadsheet format.",
            tone: "success" as const,
            type: "csv" as const,
            label: "CSV",
          },
          {
            icon: FileJson,
            title: "Export JSON",
            desc: "Programmatic, integration-friendly.",
            tone: "info" as const,
            type: "json" as const,
            label: "JSON",
          },
        ].map((c) => (
          <Card key={c.title} className="group relative overflow-hidden">
            <div className="flex items-start justify-between">
              <div className="grid h-11 w-11 place-items-center rounded-xl bg-foreground/5 border border-border">
                <c.icon className="h-5 w-5 text-accent" />
              </div>
              <Badge tone={c.tone}>{c.label}</Badge>
            </div>
            <div className="mt-4 text-base font-semibold">{c.title}</div>
            <p className="mt-1 text-sm text-muted-foreground">{c.desc}</p>
            <div className="mt-4">
              <button
                type="button"
                onClick={() => downloadReport(c.type)}
                disabled={downloading !== null}
                className="inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold text-primary-foreground glow-primary disabled:opacity-60"
                style={{ background: "var(--gradient-cyber)" }}
              >
                <Download className="h-4 w-4" /> {downloading === c.type ? "Downloading…" : "Download"}
              </button>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
