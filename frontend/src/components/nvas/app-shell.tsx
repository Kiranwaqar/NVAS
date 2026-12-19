import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { motion } from "framer-motion";
import {
  LayoutDashboard, Radar, ServerCog, FileBarChart2, LineChart,
  Settings, User, LogOut, Search, Sun, Moon, Menu,
  ShieldAlert, Brain, Loader2,
} from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, severityTone } from "@/components/nvas/ui";
import logo from "@/images/logo.svg";
import { getAuthToken, getStoredUser, logout, searchAPI, StoredUser, type SearchResults } from "@/lib/api";

const NAV = [
  { to: "/app/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { to: "/app/scan", label: "Live Scan", icon: Radar },
  { to: "/app/assets", label: "Assets", icon: ServerCog },
  { to: "/app/vulnerabilities", label: "Vulnerabilities", icon: ShieldAlert },
  { to: "/app/exploit-prediction", label: "AI Exploit Prediction", icon: Brain },
  { to: "/app/reports", label: "Reports", icon: FileBarChart2 },
  { to: "/app/analytics", label: "Analytics", icon: LineChart },
  { to: "/app/settings", label: "Settings", icon: Settings },
  { to: "/app/profile", label: "Profile", icon: User },
];

export function AppShell({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  // The token lives in localStorage, so this can only be checked in the
  // browser. Render nothing (and fetch nothing) until it has been.
  const [authed, setAuthed] = useState(false);

  useEffect(() => {
    if (getAuthToken()) {
      setAuthed(true);
    } else {
      navigate({ to: "/login", replace: true });
    }
  }, [navigate]);

  if (!authed) return null;

  return (
    <div className="relative min-h-screen overflow-x-hidden bg-background text-foreground">
      <div className="pointer-events-none fixed inset-0 cyber-grid opacity-40" />
      <div className="pointer-events-none fixed -top-40 left-1/3 h-[500px] w-[500px] rounded-full opacity-20 blur-[140px]" style={{ background: "var(--color-primary)" }} />

      <Sidebar open={open} onClose={() => setOpen(false)} />
      <div className="lg:pl-64">
        <Topbar onMenu={() => setOpen(true)} />
        <main className="relative px-4 py-6 sm:px-6 lg:px-8">{children}</main>
      </div>
    </div>
  );
}

function Sidebar({ open, onClose }: { open: boolean; onClose: () => void }) {
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  return (
    <>
      {open && <div className="fixed inset-0 z-40 bg-black/50 lg:hidden" onClick={onClose} />}
      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-50 w-64 transform border-r border-border bg-sidebar transition-transform duration-200 lg:translate-x-0",
          open ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        )}
      >
        <div className="flex h-16 items-center gap-3 border-b border-sidebar-border px-5">
          <img src={logo} alt="Scanvas" className="h-9 w-9" />
          <div>
            <div className="text-sm font-bold tracking-tight">Scan<span className="text-accent">vas</span></div>
            <div className="text-[10px] uppercase tracking-[0.18em] text-muted-foreground">Vulnerability Suite</div>
          </div>
        </div>
        <nav className="px-3 py-4">
          {NAV.map((item) => {
            const active = pathname === item.to;
            const Icon = item.icon;
            return (
              <Link
                key={item.to}
                to={item.to}
                onClick={onClose}
                className={cn(
                  "group relative mb-1 flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition-colors",
                  active ? "text-foreground" : "text-muted-foreground hover:text-foreground hover:bg-sidebar-accent"
                )}
              >
                {active && (
                  <motion.span
                    layoutId="nav-active"
                    className="absolute inset-0 rounded-xl"
                    style={{ background: "color-mix(in oklab, var(--color-primary) 18%, transparent)", boxShadow: "inset 0 0 0 1px color-mix(in oklab, var(--color-primary) 40%, transparent)" }}
                    transition={{ type: "spring", stiffness: 400, damping: 32 }}
                  />
                )}
                <Icon className={cn("relative h-4 w-4", active && "text-primary")} />
                <span className="relative">{item.label}</span>
              </Link>
            );
          })}
        </nav>
        <div className="absolute bottom-0 left-0 right-0 border-t border-sidebar-border p-3">
          <Link to="/login" onClick={logout} className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm text-muted-foreground hover:text-foreground hover:bg-sidebar-accent">
            <LogOut className="h-4 w-4" /> Logout
          </Link>
        </div>
      </aside>
    </>
  );
}

function Topbar({ onMenu }: { onMenu: () => void }) {
  const { theme, toggle } = useTheme();
  const [user, setUser] = useState<StoredUser | null>(null);

  useEffect(() => {
    setUser(getStoredUser());
  }, []);

  const displayName = user?.fullName || user?.username || "Security Admin";
  const displayEmail = user?.email || user?.username || "admin@scanvas.io";
  const initials = displayName
    .split(" ")
    .filter(Boolean)
    .map((word) => word[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-border glass px-4 sm:px-6 lg:px-8">
      <Button variant="ghost" size="icon" className="lg:hidden" onClick={onMenu}>
        <Menu className="h-5 w-5" />
      </Button>
      <GlobalSearch />
      <div className="ml-auto flex items-center gap-2">
        <Button variant="ghost" size="icon" onClick={toggle}>
          {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </Button>
        <div className="ml-2 flex items-center gap-2 rounded-xl border border-border bg-muted/40 px-2 py-1.5">
          <div className="grid h-7 w-7 place-items-center rounded-lg text-xs font-semibold text-white" style={{ background: "var(--gradient-cyber)" }}>
            {initials}
          </div>
          <div className="hidden text-left sm:block">
            <div className="text-xs font-semibold leading-tight">{displayName}</div>
            <div className="text-[10px] text-muted-foreground">{displayEmail}</div>
          </div>
        </div>
      </div>
    </header>
  );
}

type SearchItem =
  | { kind: "asset"; id: number; title: string; subtitle: string; badge?: string | null }
  | { kind: "vuln"; id: number; cve: string; title: string; subtitle: string; badge?: string | null };

const MIN_QUERY_LENGTH = 2;
const SEARCH_DEBOUNCE_MS = 300;

function toItems(results: SearchResults): SearchItem[] {
  const assets: SearchItem[] = results.assets.map((a) => ({
    kind: "asset",
    id: a.id,
    title: a.hostname || a.ip_address,
    subtitle: [a.hostname ? a.ip_address : null, a.os, a.vendor].filter(Boolean).join(" · "),
    badge: a.highest_severity && a.highest_severity !== "NONE" ? a.highest_severity : null,
  }));
  const vulns: SearchItem[] = results.vulnerabilities.map((v) => ({
    kind: "vuln",
    id: v.id,
    cve: v.cve_id ?? "",
    title: v.cve_id || "Unknown CVE",
    subtitle: [v.product, v.version, v.cvss_score != null ? `CVSS ${v.cvss_score}` : null]
      .filter(Boolean)
      .join(" · "),
    badge: v.severity,
  }));
  return [...assets, ...vulns];
}

function GlobalSearch() {
  const navigate = useNavigate();
  const [term, setTerm] = useState("");
  const [items, setItems] = useState<SearchItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const containerRef = useRef<HTMLDivElement>(null);

  const query = term.trim();

  // Debounced fetch; aborts the previous request so stale results never win.
  useEffect(() => {
    if (query.length < MIN_QUERY_LENGTH) {
      setItems([]);
      setError(null);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    const timer = setTimeout(async () => {
      try {
        const results = await searchAPI.query(query, 5, controller.signal);
        setItems(toItems(results));
        setError(null);
        setActive(0);
      } catch (err) {
        if (controller.signal.aborted) return;
        setItems([]);
        setError(err instanceof Error ? err.message : "Search failed");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, SEARCH_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query]);

  // Close when clicking anywhere outside the search box.
  useEffect(() => {
    const onPointerDown = (e: PointerEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, []);

  const go = (item: SearchItem) => {
    setOpen(false);
    setTerm("");
    if (item.kind === "asset") {
      navigate({ to: "/app/assets/$id", params: { id: String(item.id) } });
    } else {
      navigate({ to: "/app/vulnerabilities", search: { q: item.cve || undefined } });
    }
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape") {
      setOpen(false);
      return;
    }
    if (!items.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActive((i) => (i + 1) % items.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => (i - 1 + items.length) % items.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      go(items[active] ?? items[0]);
    }
  };

  const showPanel = open && query.length >= MIN_QUERY_LENGTH;
  const assetItems = items.filter((i) => i.kind === "asset");
  const vulnItems = items.filter((i) => i.kind === "vuln");

  const renderItem = (item: SearchItem) => {
    const index = items.indexOf(item);
    return (
      <li key={`${item.kind}-${item.id}`} role="option" aria-selected={index === active}>
        <button
          type="button"
          onMouseEnter={() => setActive(index)}
          onClick={() => go(item)}
          className={cn(
            "flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left text-sm",
            index === active ? "bg-muted" : "hover:bg-muted/60",
          )}
        >
          <span className="min-w-0">
            <span className="block truncate font-medium">{item.title}</span>
            {item.subtitle && (
              <span className="block truncate text-xs text-muted-foreground">{item.subtitle}</span>
            )}
          </span>
          {item.badge && <Badge tone={severityTone(item.badge)}>{item.badge}</Badge>}
        </button>
      </li>
    );
  };

  return (
    <div ref={containerRef} className="relative max-w-md flex-1">
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
      <input
        value={term}
        onChange={(e) => {
          setTerm(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={onKeyDown}
        placeholder="Search assets and vulnerabilities..."
        aria-label="Search assets and vulnerabilities"
        role="combobox"
        aria-expanded={showPanel}
        aria-controls="global-search-results"
        className="h-10 w-full rounded-xl border border-input bg-muted/40 pl-10 pr-10 text-sm outline-none transition focus:border-primary/60 focus:bg-muted/60"
      />
      {loading && (
        <Loader2 className="absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 animate-spin text-muted-foreground" />
      )}
      {showPanel && (
        <div
          id="global-search-results"
          className="absolute left-0 right-0 top-12 z-50 max-h-[70vh] overflow-y-auto rounded-xl border border-border bg-background p-2 shadow-xl"
        >
          {error ? (
            <p className="px-3 py-2 text-sm text-danger">{error}</p>
          ) : !loading && items.length === 0 ? (
            <p className="px-3 py-2 text-sm text-muted-foreground">No matches for “{query}”.</p>
          ) : (
            <ul role="listbox">
              {assetItems.length > 0 && (
                <li className="px-3 pb-1 pt-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Assets
                </li>
              )}
              {assetItems.map(renderItem)}
              {vulnItems.length > 0 && (
                <li className="px-3 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Vulnerabilities
                </li>
              )}
              {vulnItems.map(renderItem)}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

export function PageHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-bold sm:text-3xl">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}
