import { DeckButton } from "@/components/deck/deck-button";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { pill } from "@/components/deck/parts";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : (import.meta.env["VITE_COMMAND_CENTRE_API"] ?? "http://127.0.0.1:8001");

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  const data = (await response.json().catch(() => ({}))) as { detail?: string };
  if (!response.ok) throw new Error(data?.detail || `Request failed (${response.status})`);
  return data as T;
}

const post = <T,>(path: string, body: unknown) =>
  call<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
const field =
  "h-11 w-full border border-border bg-background px-3 text-sm outline-none focus:border-primary";
const card = "border border-border bg-card p-5";
const kicker = "font-mono text-[11px] tracking-widest text-muted-foreground";

function ErrorBar({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <div className="border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">
      {message}
    </div>
  );
}

/* ------------------------------------------------------------------ inbox */

export { InboxView } from "@/components/deck/mail-inbox";

/* ---------------------------------------------------------------- servers */

type Server = {
  id: string;
  name: string;
  host: string;
  port: number;
  kind: string;
  group: string;
  notes: string;
  status: "live" | "down" | "unset";
  latency_ms: number | null;
  checked_at: string;
  error?: string;
};
type ServersView = { servers: Server[]; live: number; down: number; checked_at: string };

export function ServersView() {
  const [view, setView] = useState<ServersView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ name: "", host: "", port: "22", kind: "server", group: "" });

  const load = useCallback(async () => {
    try {
      setView(await call<ServersView>("/api/servers"));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Servers are unavailable");
    }
  }, []);
  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 15000);
    return () => clearInterval(timer);
  }, [load]);

  const act = async (body: Record<string, unknown>, message?: string) => {
    setBusy(true);
    try {
      await post("/api/servers/action", body);
      if (message) toast.success(message);
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Server action failed");
    } finally {
      setBusy(false);
    }
  };

  const add = async (event: React.FormEvent) => {
    event.preventDefault();
    await act({ op: "save", server: { ...form, port: Number(form.port || 22) } }, "Server saved");
    setForm({ name: "", host: "", port: "22", kind: "server", group: "" });
  };

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
      <ErrorBar message={error} />
      <div className="grid gap-4 @5xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className={card}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className={kicker}>WATCHED HOSTS</div>
              <div className="mt-1 text-sm text-muted-foreground">
                {view?.live ?? 0} live · {view?.down ?? 0} down · probes the TCP port every 15 s
              </div>
            </div>
            <DeckButton
              onClick={() => void load()}
              className={cn(pill, "border border-border bg-background")}
            >
              Probe now
            </DeckButton>
          </div>
          <div className="mt-4 space-y-2">
            {(view?.servers ?? []).map((server) => (
              <div
                key={server.id}
                className="flex flex-wrap items-center gap-3 border border-border bg-background p-3"
              >
                <span
                  className={cn(
                    "h-2 w-2",
                    server.status === "live"
                      ? "bg-primary"
                      : server.status === "down"
                        ? "bg-destructive"
                        : "bg-border",
                  )}
                />
                <div className="min-w-0 flex-1">
                  <div className="font-semibold">
                    {server.name}
                    {server.group ? (
                      <span className="ml-2 font-mono text-[10px] uppercase text-muted-foreground">
                        {server.group}
                      </span>
                    ) : null}
                  </div>
                  <div className="mt-0.5 truncate font-mono text-[11px] text-muted-foreground">
                    {server.host}:{server.port}
                    {server.status === "live"
                      ? ` · ${server.latency_ms} ms`
                      : server.error
                        ? ` · ${server.error}`
                        : ""}
                  </div>
                </div>
                <span className="font-mono text-[10px] uppercase text-muted-foreground">
                  {server.status}
                </span>
                <DeckButton
                  disabled={busy}
                  onClick={() => void act({ op: "delete", id: server.id }, "Server removed")}
                  className="font-mono text-[10px] text-muted-foreground hover:text-destructive"
                >
                  del
                </DeckButton>
              </div>
            ))}
            {!view?.servers.length && (
              <div className="border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
                No servers watched yet. Add one on the right; this host itself needs no entry.
              </div>
            )}
          </div>
          <div className="mt-4 font-mono text-[10px] text-muted-foreground">
            Last probe: {view ? new Date(view.checked_at).toLocaleTimeString() : "—"}
          </div>
        </div>

        <form onSubmit={add} className={card}>
          <div className={kicker}>ADD SERVER</div>
          <div className="mt-3 space-y-2">
            <input
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              placeholder="Name"
              className={field}
            />
            <input
              value={form.host}
              onChange={(e) => setForm({ ...form, host: e.target.value })}
              placeholder="Host or Tailscale name"
              className={field}
            />
            <div className="flex gap-2">
              <input
                value={form.port}
                onChange={(e) => setForm({ ...form, port: e.target.value.replace(/\D/g, "") })}
                placeholder="22"
                inputMode="numeric"
                className={cn(field, "w-24")}
              />
              <input
                value={form.group}
                onChange={(e) => setForm({ ...form, group: e.target.value })}
                placeholder="Group (optional)"
                className={field}
              />
            </div>
            <select
              value={form.kind}
              onChange={(e) => setForm({ ...form, kind: e.target.value })}
              className={field}
            >
              <option value="server">server</option>
              <option value="nas">nas</option>
              <option value="router">router</option>
              <option value="mac">mac</option>
              <option value="windows">windows</option>
            </select>
            <DeckButton
              disabled={busy || !form.name.trim() || !form.host.trim()}
              className={cn(pill, "w-full bg-primary text-primary-foreground")}
            >
              Save server
            </DeckButton>
          </div>
          <div className="mt-4 border-t border-border pt-3 text-xs text-muted-foreground">
            Uses a plain TCP connect (default port 22), so it works for ssh, https and anything else
            that listens.
          </div>
        </form>
      </div>
    </section>
  );
}
