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

type Attachment = { id: string; name: string; size: number };
type ReviewItem = {
  id: string;
  subject: string;
  from: string;
  body: string;
  folder: string;
  decision: string | null;
  decision_note: string;
  attachments: Attachment[];
  created_at: string;
  decided_at: string | null;
};
type ReviewView = { items: ReviewItem[]; counts: Record<string, number>; folder: string };

const FOLDERS = ["all", "inbox", "approved", "removed"] as const;

export function InboxView() {
  const [view, setView] = useState<ReviewView | null>(null);
  const [folder, setFolder] = useState<string>("all");
  const [selected, setSelected] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [composing, setComposing] = useState(false);
  const [draft, setDraft] = useState({ subject: "", from: "local chat", body: "" });

  const load = useCallback(async () => {
    try {
      const data = await call<ReviewView>(
        `/api/review${folder === "all" ? "" : `?folder=${folder}`}`,
      );
      setView(data);
      setError(null);
      setSelected((current) =>
        current && data.items.some((item) => item.id === current)
          ? current
          : (data.items[0]?.id ?? null),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Review inbox is unavailable");
    }
  }, [folder]);
  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 8000);
    return () => clearInterval(timer);
  }, [load]);

  const current = view?.items.find((item) => item.id === selected) ?? null;

  const decide = async (decision: "approved" | "changes") => {
    if (!current) return;
    setBusy(true);
    try {
      await post("/api/review/action", { op: "decide", id: current.id, decision, note });
      toast.success(decision === "approved" ? "Approved" : "Sent back with your note");
      setNote("");
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not record the decision");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (item: ReviewItem) => {
    setBusy(true);
    try {
      await post("/api/review/action", { op: "delete", id: item.id });
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not remove the item");
    } finally {
      setBusy(false);
    }
  };

  const compose = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!draft.subject.trim()) return;
    setBusy(true);
    try {
      await post("/api/review/items", draft);
      setDraft({ subject: "", from: "local chat", body: "" });
      setComposing(false);
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not add the item");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
      <ErrorBar message={error} />
      <div className="flex flex-wrap items-center gap-2">
        {FOLDERS.map((name) => (
          <button
            key={name}
            onClick={() => setFolder(name)}
            className={cn(
              pill,
              folder === name
                ? "bg-foreground text-background"
                : "border border-border bg-background capitalize",
            )}
          >
            {name}
            {name !== "all" ? ` · ${view?.counts[name] ?? 0}` : ""}
          </button>
        ))}
        <button
          onClick={() => setComposing((value) => !value)}
          className={cn(pill, "ml-auto bg-primary text-primary-foreground")}
        >
          {composing ? "Close" : "+ New item"}
        </button>
      </div>

      {composing && (
        <form onSubmit={compose} className={card}>
          <div className={kicker}>ADD AN EMAIL COPY</div>
          <div className="mt-3 grid gap-2 md:grid-cols-2">
            <input
              value={draft.subject}
              onChange={(e) => setDraft({ ...draft, subject: e.target.value })}
              placeholder="Subject"
              className={field}
            />
            <input
              value={draft.from}
              onChange={(e) => setDraft({ ...draft, from: e.target.value })}
              placeholder="From"
              className={field}
            />
          </div>
          <textarea
            value={draft.body}
            onChange={(e) => setDraft({ ...draft, body: e.target.value })}
            placeholder="Body"
            rows={5}
            className="mt-2 w-full border border-border bg-background p-3 text-sm outline-none focus:border-primary"
          />
          <button
            disabled={busy || !draft.subject.trim()}
            className={cn(pill, "mt-2 bg-primary text-primary-foreground")}
          >
            Add to inbox
          </button>
        </form>
      )}

      <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-[20rem_minmax(0,1fr)]">
        <div className={cn(card, "max-h-[36rem] overflow-y-auto p-3")}>
          <div className={cn(kicker, "px-2 py-1")}>ITEMS · {view?.items.length ?? 0}</div>
          <div className="space-y-1">
            {(view?.items ?? []).map((item) => (
              <button
                key={item.id}
                onClick={() => {
                  setSelected(item.id);
                  setNote(item.decision_note ?? "");
                }}
                className={cn(
                  "w-full border p-3 text-left",
                  selected === item.id
                    ? "border-primary bg-primary/10"
                    : "border-transparent hover:border-border",
                )}
              >
                <div className="flex items-center gap-2">
                  <span className="min-w-0 flex-1 truncate text-sm font-semibold">
                    {item.subject}
                  </span>
                  {item.decision === "approved" && (
                    <span className="font-mono text-[9px] uppercase text-primary">ok</span>
                  )}
                  {item.decision === "changes" && (
                    <span className="font-mono text-[9px] uppercase text-destructive">chg</span>
                  )}
                </div>
                <div className="mt-1 truncate font-mono text-[10px] text-muted-foreground">
                  {item.from} ·{" "}
                  {new Date(item.created_at).toLocaleString([], {
                    month: "short",
                    day: "2-digit",
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </div>
                {!!item.attachments.length && (
                  <div className="mt-1 font-mono text-[10px] text-muted-foreground">
                    {item.attachments.length} attachment{item.attachments.length === 1 ? "" : "s"}
                  </div>
                )}
              </button>
            ))}
            {!view?.items.length && (
              <div className="border border-dashed border-border p-6 text-center text-xs text-muted-foreground">
                Nothing in this folder.
              </div>
            )}
          </div>
        </div>

        <div className={card}>
          {!current ? (
            <div className="grid h-60 place-items-center text-sm text-muted-foreground">
              Select an item to read it.
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className={kicker}>{current.folder.toUpperCase()}</div>
                  <h2 className="mt-1 text-xl font-semibold">{current.subject}</h2>
                  <div className="mt-1 font-mono text-[11px] text-muted-foreground">
                    {current.from} · {new Date(current.created_at).toLocaleString()}
                  </div>
                </div>
                <button
                  onClick={() => void remove(current)}
                  disabled={busy}
                  className="font-mono text-[10px] text-muted-foreground hover:text-destructive"
                >
                  delete
                </button>
              </div>
              <div className="mt-4 max-h-64 overflow-y-auto whitespace-pre-wrap border border-border bg-background p-4 text-sm leading-6">
                {current.body || "No body."}
              </div>
              {!!current.attachments.length && (
                <div className="mt-3 space-y-1">
                  <div className={kicker}>ATTACHMENTS</div>
                  {current.attachments.map((attachment) => (
                    <a
                      key={attachment.id}
                      href={`${API}/api/review/${current.id}/files/${encodeURIComponent(attachment.name)}`}
                      className="flex items-center gap-2 border-b border-border py-1.5 text-sm hover:text-primary"
                    >
                      <span className="min-w-0 flex-1 truncate">{attachment.name}</span>
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {Math.max(1, Math.round(attachment.size / 1024))} KB
                      </span>
                    </a>
                  ))}
                </div>
              )}
              {current.decision && (
                <div
                  className={cn(
                    "mt-4 border p-3 text-sm",
                    current.decision === "approved"
                      ? "border-primary/40 bg-primary/10"
                      : "border-destructive/40 bg-destructive/10",
                  )}
                >
                  <span className="font-mono text-[10px] uppercase">
                    {current.decision === "approved" ? "approved" : "needs changes"}
                  </span>
                  {current.decision_note ? (
                    <div className="mt-1 text-muted-foreground">{current.decision_note}</div>
                  ) : null}
                </div>
              )}
              <div className="mt-4 border-t border-border pt-4">
                <div className={kicker}>DECISION</div>
                <textarea
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  rows={3}
                  placeholder="Optional note back to the sending chat"
                  className="mt-2 w-full border border-border bg-background p-3 text-sm outline-none focus:border-primary"
                />
                <div className="mt-2 flex flex-wrap gap-2">
                  <button
                    disabled={busy}
                    onClick={() => void decide("changes")}
                    className={cn(pill, "border border-border bg-background")}
                  >
                    Needs changes
                  </button>
                  <button
                    disabled={busy}
                    onClick={() => void decide("approved")}
                    className={cn(pill, "bg-primary text-primary-foreground")}
                  >
                    Approve
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}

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
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className={card}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className={kicker}>WATCHED HOSTS</div>
              <div className="mt-1 text-sm text-muted-foreground">
                {view?.live ?? 0} live · {view?.down ?? 0} down · probes the TCP port every 15 s
              </div>
            </div>
            <button
              onClick={() => void load()}
              className={cn(pill, "border border-border bg-background")}
            >
              Probe now
            </button>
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
                <button
                  disabled={busy}
                  onClick={() => void act({ op: "delete", id: server.id }, "Server removed")}
                  className="font-mono text-[10px] text-muted-foreground hover:text-destructive"
                >
                  del
                </button>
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
            <button
              disabled={busy || !form.name.trim() || !form.host.trim()}
              className={cn(pill, "w-full bg-primary text-primary-foreground")}
            >
              Save server
            </button>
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
