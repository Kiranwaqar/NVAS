import { createFileRoute } from "@tanstack/react-router";
import { PageHeader } from "@/components/nvas/app-shell";
import { Card } from "@/components/nvas/ui";
import { useTheme } from "@/lib/theme";

export const Route = createFileRoute("/app/settings")({
  head: () => ({ meta: [{ title: "Settings · Scanvas" }] }),
  component: SettingsPage,
});

function SettingsPage() {
  const { theme, setTheme } = useTheme();

  return (
    <div>
      <PageHeader title="Settings" subtitle="Configure your Scanvas workspace appearance." />

      <Card className="max-w-2xl">
        <div className="mb-1 text-lg font-semibold">Theme</div>
        <div className="mb-5 text-sm text-muted-foreground">Switch between dark (default) and light appearance.</div>
        <div className="grid grid-cols-2 gap-3">
          {(["dark", "light"] as const).map((t) => (
            <button key={t} onClick={() => setTheme(t)} className={`rounded-2xl border p-4 text-left transition ${theme === t ? "border-primary ring-2 ring-primary/40" : "border-border"}`}>
              <div className={`mb-3 h-20 rounded-xl ${t === "dark" ? "bg-[oklch(0.18_0.04_260)]" : "bg-[oklch(0.99_0.005_240)]"} border border-border`} />
              <div className="font-semibold capitalize">{t}</div>
              <div className="text-xs text-muted-foreground">{t === "dark" ? "Recommended for SOC environments" : "Bright environments and presentations"}</div>
            </button>
          ))}
        </div>
      </Card>
    </div>
  );
}
