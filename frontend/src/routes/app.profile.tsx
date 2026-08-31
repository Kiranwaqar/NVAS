import { createFileRoute } from "@tanstack/react-router";
import { Mail, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/nvas/app-shell";
import { Card, Badge } from "@/components/nvas/ui";
import { getStoredUser, StoredUser } from "@/lib/api";

export const Route = createFileRoute("/app/profile")({
  head: () => ({ meta: [{ title: "Profile · Scanvas" }] }),
  component: ProfilePage,
});

function ProfilePage() {
  const [user, setUser] = useState<StoredUser | null>(null);

  useEffect(() => {
    setUser(getStoredUser());
  }, []);

  const displayName = user?.fullName || user?.username || "Security Admin";
  const displayHandle = user?.username ? `@${user.username}` : "@user";
  const displayRole = user?.role ? user.role.charAt(0).toUpperCase() + user.role.slice(1) : "User";

  return (
    <div>
      <PageHeader title="My Profile" subtitle="Your Scanvas account details." />

      <Card className="mx-auto max-w-sm text-center">
        <div className="relative mx-auto h-28 w-28">
          <div className="absolute inset-0 rounded-full opacity-50 blur-xl" style={{ background: "var(--gradient-cyber)" }} />
          <div className="relative grid h-28 w-28 place-items-center rounded-full border border-border text-2xl font-bold text-white" style={{ background: "var(--gradient-cyber)" }}>
          {displayName
            .split(" ")
            .map((word) => word[0])
            .join("")
            .slice(0, 2)
            .toUpperCase()}
        </div>
        </div>
        <div className="mt-4 text-lg font-bold">{displayName}</div>
        <div className="text-sm text-muted-foreground">{displayHandle}</div>
        <Badge tone="info">{displayRole}</Badge>
        <div className="mt-4 grid gap-2 text-left text-sm">
          <Row icon={Mail} k="Email" v={user?.email || user?.username || "—"} />
          <Row icon={ShieldCheck} k="Role" v={displayRole} />
        </div>
      </Card>
    </div>
  );
}

function Row({ icon: Icon, k, v }: { icon: any; k: string; v: string }) {
  return (
    <div className="flex items-center justify-between rounded-xl border border-border bg-foreground/5 px-3 py-2">
      <span className="flex items-center gap-2 text-xs text-muted-foreground"><Icon className="h-3.5 w-3.5" /> {k}</span>
      <span className="font-medium">{v}</span>
    </div>
  );
}
