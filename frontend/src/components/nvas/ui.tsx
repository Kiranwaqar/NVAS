import { type ComponentType, type ReactNode } from "react";
import { Lock } from "lucide-react";
import { cn } from "@/lib/utils";

// Shared button styles, so every page's buttons have the same height,
// padding, weight and disabled look. Pair buttonPrimary with
// style={{ background: "var(--gradient-cyber)" }}. A button beside form
// fields may add a height class to match them (via cn).
export const buttonPrimary =
  "inline-flex h-10 items-center justify-center gap-2 rounded-xl px-4 text-sm font-semibold text-primary-foreground glow-primary transition disabled:cursor-not-allowed disabled:opacity-50 disabled:shadow-none";
export const buttonSecondary =
  "inline-flex h-10 items-center justify-center gap-2 rounded-xl border border-border bg-foreground/5 px-4 text-sm font-semibold transition hover:bg-foreground/10 disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:bg-foreground/5";

// The same notice on every page that has admin-only actions.
// `action` completes the sentence: "<action> requires an administrator account."
export function AdminOnlyNotice({ action, extra }: { action: string; extra?: string }) {
  return (
    <div className="mb-4 flex items-start gap-3 rounded-xl border border-warning/30 bg-warning/10 px-4 py-3 text-sm">
      <Lock className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
      <p>
        <span className="font-semibold text-warning">View-only access.</span>{" "}
        <span className="text-foreground/80">
          {action} requires an administrator account.{extra ? ` ${extra}` : ""}
        </span>
      </p>
    </div>
  );
}

// Icon for a button: a lock when the action is unavailable to this user.
export function ActionIcon({ locked, icon: Icon }: { locked: boolean; icon: ComponentType<{ className?: string }> }) {
  return locked ? <Lock className="h-4 w-4" /> : <Icon className="h-4 w-4" />;
}

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("rounded-2xl border border-border glass p-5", className)}>{children}</div>;
}

export function StatCard({
  icon: Icon, label, value, sub, accent = "primary",
}: {
  icon: any; label: string; value: ReactNode; sub?: ReactNode;
  accent?: "primary" | "success" | "warning" | "danger" | "secondary";
}) {
  const colorMap: Record<string, string> = {
    primary: "text-primary",
    secondary: "text-secondary",
    success: "text-success",
    warning: "text-warning",
    danger: "text-danger",
  };
  const bgMap: Record<string, string> = {
    primary: "bg-primary/15",
    secondary: "bg-secondary/15",
    success: "bg-success/15",
    warning: "bg-warning/15",
    danger: "bg-danger/15",
  };
  return (
    <Card className="relative h-full overflow-hidden">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="truncate text-xs uppercase tracking-widest text-muted-foreground" title={label}>{label}</div>
          <div className="mt-2 text-2xl font-bold tracking-tight sm:text-3xl">{value}</div>
          {sub && <div className="mt-1 text-xs text-muted-foreground">{sub}</div>}
        </div>
        <div className={cn("grid h-10 w-10 shrink-0 place-items-center rounded-xl", bgMap[accent])}>
          <Icon className={cn("h-5 w-5", colorMap[accent])} />
        </div>
      </div>
    </Card>
  );
}

export function Badge({ children, tone = "default" }: { children: ReactNode; tone?: "default" | "success" | "warning" | "danger" | "info" }) {
  const map: Record<string, string> = {
    default: "bg-muted text-muted-foreground",
    success: "bg-success/15 text-success",
    warning: "bg-warning/15 text-warning",
    danger: "bg-danger/15 text-danger",
    info: "bg-accent/15 text-accent",
  };
  return <span className={cn("inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider", map[tone])}>{children}</span>;
}

// Colours for the CVSS qualitative severity ratings (FIRST CVSS v3.1, section 5).
export function severityTone(s: string | null | undefined): "danger" | "warning" | "info" | "success" | "default" {
  const normalized = (s || "").toUpperCase();
  if (normalized === "CRITICAL") return "danger";
  if (normalized === "HIGH") return "warning";
  if (normalized === "MEDIUM") return "info";
  if (normalized === "LOW") return "success";
  return "default";
}

// Marks a CVE listed in CISA's Known Exploited Vulnerabilities catalog.
export function KevBadge({ dateAdded }: { dateAdded?: string | null }) {
  return (
    <span title={`In CISA's Known Exploited Vulnerabilities catalog${dateAdded ? ` since ${dateAdded}` : ""}: confirmed exploitation in the wild`}>
      <Badge tone="danger">KEV</Badge>
    </span>
  );
}

// An EPSS or model probability (0-1) as a percentage.
export function formatProbability(p: number | null | undefined): string {
  if (p == null) return "—";
  if (p > 0 && p < 0.001) return "<0.1%";
  // Never round a probability up to a certainty, or down to an impossibility.
  if (p < 1 && p > 0.995) return ">99%";
  return `${(p * 100).toFixed(p < 0.1 ? 1 : 0)}%`;
}
