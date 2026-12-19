import { createFileRoute } from "@tanstack/react-router";
import { useMemo, useState, useEffect } from "react";
import {
  Search,
  Download,
  Filter,
  ShieldAlert,
  Bug,
  Activity,
  Siren,
  ServerCog,
  X,
  ExternalLink,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { PageHeader } from "@/components/nvas/app-shell";
import { Card, StatCard, Badge, KevBadge, severityTone, formatProbability } from "@/components/nvas/ui";
import { Counter } from "@/components/nvas/counter";
import { exploitPredictionAPI, assetsAPI, reportsAPI, saveResponseAsFile, type PredictedVulnerability } from "@/lib/api";
import { ADMIN_ONLY_NOTE, useIsAdmin } from "@/lib/use-is-admin";
import { toast } from "sonner";

type VulnsSearch = { q?: string };

export const Route = createFileRoute("/app/vulnerabilities")({
  // Lets the global search bar link here pre-filtered, e.g. ?q=CVE-2021-44228
  validateSearch: (search: Record<string, unknown>): VulnsSearch => ({
    q: typeof search.q === "string" && search.q ? search.q : undefined,
  }),
  head: () => ({ meta: [{ title: "Vulnerabilities · Scanvas" }] }),
  component: VulnsPage,
});

type VulnerabilitySummary = PredictedVulnerability;

// Remediation priority: CISA KEV first (BOD 22-01), then CVSS base score.
function byPriority(a: VulnerabilitySummary, b: VulnerabilitySummary) {
  if (a.known_exploited !== b.known_exploited) return a.known_exploited ? -1 : 1;
  return (b.cvss ?? 0) - (a.cvss ?? 0);
}

interface AssetLookup {
  hostname?: string;
  ip_address?: string;
}

function VulnsPage() {
  const { q: initialQuery } = Route.useSearch();
  const [q, setQ] = useState(initialQuery ?? "");

  // Re-apply when navigating here again from the global search with a new term.
  useEffect(() => {
    setQ(initialQuery ?? "");
    setPage(1);
  }, [initialQuery]);
  const [sev, setSev] = useState<string>("All");
  const [kevOnly, setKevOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [exporting, setExporting] = useState(false);
  const isAdmin = useIsAdmin();
  const locked = isAdmin === false;

  const exportCsv = async () => {
    setExporting(true);
    try {
      const response = await reportsAPI.exportVulnerabilitiesCSV();
      await saveResponseAsFile(response, "scanvas-vulnerabilities.csv");
      toast.success("Vulnerabilities downloaded (CSV)");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not export the vulnerabilities");
    } finally {
      setExporting(false);
    }
  };
  const [selected, setSelected] = useState<VulnerabilitySummary | null>(null);
  const [vulns, setVulns] = useState<VulnerabilitySummary[]>([]);
  const [assetsById, setAssetsById] = useState<Record<number, AssetLookup>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const pageSize = 10;

  const summary = useMemo(() => {
    const total = vulns.length;
    const bySeverity = (level: string) =>
      vulns.filter((v) => (v.severity ?? "").toUpperCase() === level).length;
    const critical = bySeverity("CRITICAL");
    const high = bySeverity("HIGH");
    const medium = bySeverity("MEDIUM");
    const low = bySeverity("LOW");
    const scored = vulns.filter((v) => v.cvss != null);
    const avgCvss = scored.length
      ? scored.reduce((sum, v) => sum + Number(v.cvss), 0) / scored.length
      : 0;
    const knownExploited = vulns.filter((v) => v.known_exploited).length;
    const affectedAssets = new Set(vulns.map((v) => v.asset_id).filter((id) => id != null)).size;
    return { total, critical, high, medium, low, avgCvss, knownExploited, affectedAssets };
  }, [vulns]);

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        const [vulnData, assetData] = await Promise.all([
          exploitPredictionAPI.vulnerabilities(),
          assetsAPI.getAll(),
        ]);
        setVulns([...vulnData].sort(byPriority));
        setAssetsById(
          Object.fromEntries(assetData.map((a: any) => [a.id, { hostname: a.hostname, ip_address: a.ip_address }])),
        );
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load vulnerabilities");
      } finally {
        setLoading(false);
      }
    };

    load();
  }, []);

  const filtered = useMemo(
    () =>
      vulns.filter((v) => {
        const cve = (v.cve ?? "").toString();
        const product = [v.product, v.version].filter(Boolean).join(" ");
        const m = [cve, product].join(" ").toLowerCase().includes(q.toLowerCase());
        const s = sev === "All" || (v.severity ?? "").toUpperCase() === sev.toUpperCase();
        return m && s && (!kevOnly || v.known_exploited);
      }),
    [q, sev, kevOnly, vulns],
  );
  const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const rows = filtered.slice((page - 1) * pageSize, page * pageSize);

  return (
    <div>
      <PageHeader
        title="Vulnerability Management"
        subtitle="CVSS severity, FIRST EPSS, CISA KEV status and the AI exploit prediction. Known-exploited first, then by CVSS."
        action={
          <button
            onClick={exportCsv}
            disabled={locked || exporting || vulns.length === 0}
            title={locked ? ADMIN_ONLY_NOTE : "Download every vulnerability as CSV"}
            className="inline-flex h-10 items-center gap-2 rounded-xl border border-border bg-foreground/5 px-3 text-sm font-medium hover:bg-foreground/10 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Download className="h-4 w-4" /> {locked ? "Export (admins only)" : exporting ? "Exporting…" : "Export CSV"}
          </button>
        }
      />

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4 lg:grid-cols-5">
        <StatCard
          icon={Bug}
          label="Total"
          value={<Counter to={summary.total} />}
          accent="primary"
        />
        <StatCard
          icon={ShieldAlert}
          label="Critical"
          value={<Counter to={summary.critical} />}
          accent="danger"
        />
        <StatCard
          icon={ShieldAlert}
          label="High"
          value={<Counter to={summary.high} />}
          accent="warning"
        />
        <StatCard
          icon={Activity}
          label="Avg CVSS"
          value={summary.avgCvss.toFixed(1)}
          accent="secondary"
        />
        <StatCard
          icon={Siren}
          label="Known Exploited"
          value={<Counter to={summary.knownExploited} />}
          sub="In CISA KEV"
          accent="danger"
        />
        <StatCard
          icon={ServerCog}
          label="Affected Assets"
          value={<Counter to={summary.affectedAssets} />}
          accent="warning"
        />
        <StatCard
          icon={ShieldAlert}
          label="Medium"
          value={<Counter to={summary.medium} />}
          accent="secondary"
        />
        <StatCard
          icon={ShieldAlert}
          label="Low"
          value={<Counter to={summary.low} />}
          accent="success"
        />
      </div>

      <Card className="mt-6 overflow-hidden p-0">
        <div className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-3">
          <div className="relative max-w-sm flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <input
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(1);
              }}
              placeholder="Search CVE, product..."
              className="h-10 w-full rounded-xl border border-input bg-muted/40 pl-10 pr-4 text-sm outline-none focus:border-primary/60"
            />
          </div>
          <div className="ml-auto text-xs text-muted-foreground">
            {loading
              ? "Loading vulnerabilities..."
              : `Showing ${rows.length} of ${filtered.length}`}
          </div>
        </div>

        <div className="flex items-center gap-2 border-b border-border px-4 py-3">
          <Filter className="h-4 w-4 text-muted-foreground" />
          {["All", "Critical", "High", "Medium", "Low"].map((s) => (
            <button
              key={s}
              onClick={() => {
                setSev(s);
                setPage(1);
              }}
              className={`rounded-lg border border-border px-2.5 py-1 text-xs ${sev === s ? "bg-primary/15 text-primary border-primary/40" : "hover:bg-foreground/10"}`}
            >
              {s}
            </button>
          ))}
          <button
            onClick={() => {
              setKevOnly((k) => !k);
              setPage(1);
            }}
            className={`rounded-lg border border-border px-2.5 py-1 text-xs ${kevOnly ? "bg-danger/15 text-danger border-danger/40" : "hover:bg-foreground/10"}`}
          >
            Known exploited (KEV)
          </button>
          <div className="ml-auto text-xs text-muted-foreground">
            Showing {rows.length} of {filtered.length}
          </div>
        </div>

        <div className="overflow-x-auto">
          {error ? (
            <div className="p-6 text-sm text-danger">{error}</div>
          ) : (
            <table className="w-full min-w-[900px] text-sm">
              <thead className="bg-foreground/5 text-left text-[11px] uppercase tracking-widest text-muted-foreground">
                <tr>
                  {[
                    "CVE",
                    "CVSS",
                    "Severity",
                    "EPSS",
                    "KEV",
                    "AI Prediction",
                    "Asset",
                    "Product / Version",
                  ].map((c) => (
                    <th key={c} className="px-4 py-3 font-semibold">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((v) => {
                  const asset = v.asset_id != null ? assetsById[v.asset_id] : undefined;
                  const cve = v.cve ?? "N/A";
                  const severity = v.severity ?? "UNKNOWN";
                  const product = v.product ?? "Unknown";
                  const version = v.version ?? "";
                  return (
                    <tr
                      key={v.id ?? cve}
                      onClick={() => setSelected(v)}
                      className="cursor-pointer border-t border-border hover:bg-foreground/5"
                    >
                      <td className="px-4 py-3 font-mono text-primary">{cve}</td>
                      <td className="px-4 py-3 font-mono">{v.cvss != null ? v.cvss.toFixed(1) : "—"}</td>
                      <td className="px-4 py-3">
                        <Badge tone={severityTone(severity)}>{severity}</Badge>
                      </td>
                      <td className="px-4 py-3 font-mono text-muted-foreground">{formatProbability(v.epss)}</td>
                      <td className="px-4 py-3">{v.known_exploited ? <KevBadge dateAdded={v.kev_date_added} /> : <span className="text-muted-foreground">—</span>}</td>
                      <td className="px-4 py-3 font-mono" title={v.predicted_exploitation == null ? "Outside the model's scope (published before 2016 or no CVSS v3 vector)" : "Predicted probability of exploitation"}>
                        {v.predicted_exploitation == null ? <span className="text-muted-foreground">—</span> : formatProbability(v.predicted_exploitation)}
                      </td>
                      <td className="px-4 py-3 font-medium">
                        {asset?.hostname || asset?.ip_address || v.asset_id}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        {product}
                        {version ? ` · ${version}` : ""}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>

        <div className="flex items-center justify-between border-t border-border px-4 py-3 text-xs">
          <div className="text-muted-foreground">
            Page {page} of {pages}
          </div>
          <div className="flex gap-1">
            <button
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="rounded-lg border border-border px-3 py-1.5 hover:bg-foreground/10"
            >
              Prev
            </button>
            <button
              onClick={() => setPage((p) => Math.min(pages, p + 1))}
              className="rounded-lg border border-border px-3 py-1.5 hover:bg-foreground/10"
            >
              Next
            </button>
          </div>
        </div>
      </Card>

      <AnimatePresence>
        {selected && (
          <VulnDrawer
            v={selected}
            asset={selected.asset_id != null ? assetsById[selected.asset_id] : undefined}
            onClose={() => setSelected(null)}
          />
        )}
      </AnimatePresence>
    </div>
  );
}

function VulnDrawer({
  v,
  asset,
  onClose,
}: {
  v: VulnerabilitySummary;
  asset?: AssetLookup;
  onClose: () => void;
}) {
  const cve = v.cve ?? "N/A";
  const severity = v.severity ?? "UNKNOWN";
  const description = v.description ?? "No description available.";
  const cweNumber = v.cwe_id?.startsWith("CWE-") ? v.cwe_id.slice(4) : null;
  const references = [
    ...(cve !== "N/A" ? [{ label: "NVD", url: `https://nvd.nist.gov/vuln/detail/${cve}` }] : []),
    ...(v.known_exploited
      ? [{ label: "CISA KEV catalog", url: "https://www.cisa.gov/known-exploited-vulnerabilities-catalog" }]
      : []),
    ...(cweNumber ? [{ label: v.cwe_id!, url: `https://cwe.mitre.org/data/definitions/${cweNumber}.html` }] : []),
    { label: "FIRST EPSS", url: "https://www.first.org/epss/" },
  ];

  return (
    <>
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="fixed inset-0 z-40 bg-black/60"
        onClick={onClose}
      />
      <motion.aside
        initial={{ x: "100%" }}
        animate={{ x: 0 }}
        exit={{ x: "100%" }}
        transition={{ type: "spring", damping: 28, stiffness: 240 }}
        className="fixed inset-y-0 right-0 z-50 w-full max-w-2xl overflow-y-auto border-l border-border bg-background glass-strong"
      >
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-border bg-background/80 px-5 py-4 backdrop-blur">
          <div>
            <div className="flex items-center gap-2">
              <span className="font-mono text-sm text-primary">{cve}</span>
              <Badge tone={severityTone(severity)}>{severity}</Badge>
              {v.known_exploited && <KevBadge dateAdded={v.kev_date_added} />}
            </div>
            <div className="mt-1 text-base font-semibold">{description}</div>
          </div>
          <button
            onClick={onClose}
            className="grid h-8 w-8 place-items-center rounded-lg border border-border hover:bg-foreground/10"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4 p-5">
          <div className="grid grid-cols-3 gap-3">
            <Metric label="CVSS" value={v.cvss != null ? v.cvss.toFixed(1) : "N/A"} tone="danger" />
            <Metric label="EPSS" value={formatProbability(v.epss)} tone="warning" />
            <Metric label="AI Prediction" value={v.predicted_exploitation == null ? "N/A" : formatProbability(v.predicted_exploitation)} tone="primary" />
          </div>

          <Section title="What these numbers mean">
            <ul className="list-disc space-y-1 pl-4">
              <li><b>CVSS {v.cvss != null ? v.cvss.toFixed(1) : "N/A"} ({severity})</b>: how severe the flaw is if exploited, from NVD (FIRST CVSS standard).</li>
              <li><b>EPSS {formatProbability(v.epss)}</b>: FIRST's estimated probability of exploitation activity in the next 30 days.</li>
              <li>
                <b>{v.known_exploited ? `In CISA KEV since ${v.kev_date_added}` : "Not in CISA KEV"}</b>:
                {v.known_exploited ? " exploitation in the wild is confirmed; CISA recommends prioritizing these (BOD 22-01)." : " no confirmed exploitation on CISA's list."}
              </li>
              <li>
                <b>AI prediction {v.predicted_exploitation == null ? "unavailable" : formatProbability(v.predicted_exploitation)}</b>:
                {v.predicted_exploitation == null
                  ? " the model covers CVEs published from 2016 with a CVSS v3 vector. If this one qualifies, rescan the asset to record its vector."
                  : " the model's probability that this CVE is exploited in the wild, learned from CISA KEV using its CVSS v3 metrics and weakness type."}
              </li>
            </ul>
          </Section>

          <div className="grid grid-cols-2 gap-3 text-sm">
            <KV k="Product" v={v.product ?? "Unknown"} />
            <KV k="Version" v={v.version ?? "Unknown"} />
            <KV k="Asset" v={asset?.hostname || asset?.ip_address || v.asset_id || "Unknown"} />
            <KV k="Weakness" v={v.cwe_id ?? "Not specified"} />
          </div>

          <Section title="References">
            <div className="flex flex-wrap gap-2">
              {references.map((r) => (
                <a
                  key={r.label}
                  href={r.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-foreground/5 px-2.5 py-1.5 text-xs hover:bg-foreground/10"
                >
                  <ExternalLink className="h-3 w-3" /> {r.label}
                </a>
              ))}
            </div>
          </Section>
        </div>
      </motion.aside>
    </>
  );
}

function Metric({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone: "danger" | "warning" | "primary";
}) {
  const map: Record<string, string> = {
    danger: "text-danger bg-danger/10",
    warning: "text-warning bg-warning/10",
    primary: "text-primary bg-primary/10",
  };
  return (
    <div className={`rounded-xl border border-border p-3 ${map[tone]}`}>
      <div className="text-[10px] uppercase tracking-widest text-muted-foreground">{label}</div>
      <div className="mt-1 text-2xl font-bold">{value}</div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="mb-1.5 text-xs uppercase tracking-widest text-muted-foreground">{title}</div>
      <div className="text-sm leading-relaxed">{children}</div>
    </div>
  );
}

function KV({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-border bg-foreground/5 px-3 py-2">
      <div className="text-[10px] uppercase tracking-widest text-muted-foreground">{k}</div>
      <div className="text-sm font-medium">{v}</div>
    </div>
  );
}
