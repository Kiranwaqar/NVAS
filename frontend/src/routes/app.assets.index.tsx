import { createFileRoute, Link } from "@tanstack/react-router";
import { Download, Eye, RefreshCw, Trash2, Search } from "lucide-react";
import { useState, useEffect } from "react";
import { toast } from "sonner";
import { PageHeader } from "@/components/nvas/app-shell";
import { Card, Badge, severityTone } from "@/components/nvas/ui";
import { assetsAPI, reportsAPI, saveResponseAsFile, scanAPI } from "@/lib/api";
import { formatApiDate } from "@/lib/utils";
import { ADMIN_ONLY_NOTE, useIsAdmin } from "@/lib/use-is-admin";

export const Route = createFileRoute("/app/assets/")({
  component: AssetsPage,
});

type AssetRow = {
  id: number;
  ip_address: string;
  hostname?: string | null;
  mac_address?: string | null;
  vendor?: string | null;
  os?: string | null;
  host_status?: string | null;
  last_seen?: string | null;
  highest_cvss?: number | null;
  highest_severity?: string | null;
  known_exploited_count?: number;
};

const iconButton =
  "grid h-8 w-8 place-items-center rounded-lg border border-border hover:bg-foreground/10 disabled:cursor-not-allowed disabled:opacity-40";

function AssetsPage() {
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [assets, setAssets] = useState<AssetRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null); // e.g. "delete-5", "rescan-5", "export"
  const isAdmin = useIsAdmin();
  const locked = isAdmin === false;
  const pageSize = 10;

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const load = async () => {
        setLoading(true);
        setError(null);
        try {
          const data = q.trim() ? await assetsAPI.search(q.trim()) : await assetsAPI.getAll();
          setAssets(data);
        } catch (err) {
          setError(err instanceof Error ? err.message : "Failed to load assets");
        } finally {
          setLoading(false);
        }
      };

      load();
    }, 250);

    return () => window.clearTimeout(timer);
  }, [q]);

  const pages = Math.max(1, Math.ceil(assets.length / pageSize));
  const rows = assets.slice((page - 1) * pageSize, page * pageSize);

  const rescan = async (asset: AssetRow) => {
    setBusy(`rescan-${asset.id}`);
    try {
      const response = await scanAPI.start(asset.ip_address, "quick");
      const data = await response.json();
      toast.success(`Quick rescan of ${asset.ip_address} started (scan #${data.scan_id}). Follow it on the Live Scan page.`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not start the rescan");
    } finally {
      setBusy(null);
    }
  };

  const remove = async (asset: AssetRow) => {
    const name = asset.hostname ? `${asset.hostname} (${asset.ip_address})` : asset.ip_address;
    if (!window.confirm(`Delete ${name}? Its ports and vulnerabilities are deleted too. A later scan will find it again.`)) {
      return;
    }
    setBusy(`delete-${asset.id}`);
    try {
      await assetsAPI.remove(asset.id);
      const remaining = assets.filter((a) => a.id !== asset.id);
      setAssets(remaining);
      setPage((p) => Math.min(p, Math.max(1, Math.ceil(remaining.length / pageSize))));
      toast.success(`Deleted ${name}`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not delete the asset");
    } finally {
      setBusy(null);
    }
  };

  const exportCsv = async () => {
    setBusy("export");
    try {
      const response = await reportsAPI.exportCSV();
      await saveResponseAsFile(response, "scanvas-assets.csv");
      toast.success("Asset list downloaded (CSV)");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not export the assets");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div>
      <PageHeader
        title="Asset Inventory"
        subtitle={loading ? "Loading assets..." : `${assets.length} discovered endpoints across monitored subnets`}
        action={
          <button
            onClick={exportCsv}
            disabled={locked || busy === "export" || assets.length === 0}
            title={locked ? ADMIN_ONLY_NOTE : "Download the asset list as CSV"}
            className="inline-flex h-10 items-center gap-2 rounded-xl border border-border bg-foreground/5 px-3 text-sm font-medium hover:bg-foreground/10 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Download className="h-4 w-4" /> {busy === "export" ? "Exporting…" : "Export CSV"}
          </button>
        }
      />

      {locked && (
        <div className="mb-4 rounded-xl border border-warning/30 bg-warning/10 px-4 py-3 text-sm text-warning">
          Viewing only. Rescanning, deleting and exporting are for admins.
        </div>
      )}

      <Card className="overflow-hidden p-0">
        <div className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-3">
          <div className="relative max-w-sm flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <input
              value={q}
              onChange={(e) => { setQ(e.target.value); setPage(1); }}
              placeholder="Search by IP, hostname, vendor, OS..."
              aria-label="Search assets"
              className="h-10 w-full rounded-xl border border-input bg-muted/40 pl-10 pr-4 text-sm outline-none focus:border-primary/60"
            />
          </div>
          <div className="ml-auto text-xs text-muted-foreground">{loading ? "Loading assets..." : `Showing ${rows.length} of ${assets.length}`}</div>
        </div>

        <div className="overflow-x-auto">
          {error ? (
            <div className="p-6 text-sm text-danger">{error}</div>
          ) : (
            <table className="w-full min-w-[1000px] text-sm">
              <thead className="bg-foreground/5 text-left text-[11px] uppercase tracking-widest text-muted-foreground">
                <tr>
                  {["IP", "Hostname", "MAC", "Vendor", "OS", "Severity", "Status", "Last Scan", "Actions"].map((c) => (
                    <th key={c} className="px-4 py-3 font-semibold">{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((a) => (
                  <tr key={a.id} className="border-t border-border hover:bg-foreground/5">
                    <td className="px-4 py-3 font-mono">{a.ip_address}</td>
                    <td className="px-4 py-3 font-medium">{a.hostname}</td>
                    <td className="px-4 py-3 font-mono text-muted-foreground">{a.mac_address}</td>
                    <td className="px-4 py-3">{a.vendor}</td>
                    <td className="px-4 py-3 text-muted-foreground">{a.os}</td>
                    <td className="px-4 py-3"><span className="inline-flex items-center gap-1.5" title={a.highest_cvss != null ? `Most severe finding: CVSS ${a.highest_cvss.toFixed(1)}` : "No known vulnerabilities"}><Badge tone={severityTone(a.highest_severity)}>{a.highest_severity ?? "NONE"}</Badge>{(a.known_exploited_count ?? 0) > 0 && <Badge tone="danger">{a.known_exploited_count} KEV</Badge>}</span></td>
                    <td className="px-4 py-3"><Badge tone={a.host_status === "up" ? "success" : "default"}>{a.host_status ?? "unknown"}</Badge></td>
                    <td className="px-4 py-3 text-muted-foreground">{formatApiDate(a.last_seen, "date")}</td>
                    <td className="px-4 py-3">
                      <div className="flex gap-1">
                        <Link to="/app/assets/$id" params={{ id: String(a.id) }} className={iconButton} title="View" aria-label={`View ${a.ip_address}`}>
                          <Eye className="h-3.5 w-3.5" />
                        </Link>
                        <button
                          onClick={() => rescan(a)}
                          disabled={locked || busy !== null}
                          className={iconButton}
                          title={locked ? ADMIN_ONLY_NOTE : "Quick rescan"}
                          aria-label={`Quick rescan of ${a.ip_address}`}
                        >
                          <RefreshCw className={`h-3.5 w-3.5 ${busy === `rescan-${a.id}` ? "animate-spin" : ""}`} />
                        </button>
                        <button
                          onClick={() => remove(a)}
                          disabled={locked || busy !== null}
                          className={`${iconButton} text-danger hover:bg-danger/10`}
                          title={locked ? ADMIN_ONLY_NOTE : "Delete"}
                          aria-label={`Delete ${a.ip_address}`}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        <div className="flex items-center justify-between border-t border-border px-4 py-3 text-xs">
          <div className="text-muted-foreground">Page {page} of {pages}</div>
          <div className="flex gap-1">
            <button onClick={() => setPage((p) => Math.max(1, p - 1))} className="rounded-lg border border-border px-3 py-1.5 hover:bg-foreground/10">Prev</button>
            <button onClick={() => setPage((p) => Math.min(pages, p + 1))} className="rounded-lg border border-border px-3 py-1.5 hover:bg-foreground/10">Next</button>
          </div>
        </div>
      </Card>
    </div>
  );
}
