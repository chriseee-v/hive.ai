import { useEffect, useState, type FormEvent } from "react";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : "http://127.0.0.1:8001";

type Provider = { installed: boolean; ready?: boolean; path?: string | null; version?: string | null };
type T3Status = {
  enabled: boolean;
  url: string;
  server_command: string | null;
  providers: Record<string, Provider>;
};

export function T3ChatPanel() {
  const [status, setStatus] = useState<T3Status | null>(null);
  const [localPrompt, setLocalPrompt] = useState("");
  const [localBusy, setLocalBusy] = useState(false);
  const [localResult, setLocalResult] = useState<string | null>(null);
  const [frameReady, setFrameReady] = useState(false);
  const [frameUrl, setFrameUrl] = useState<string | null>(null);

  // T3 Code runs natively on EC2. It is embedded from its own same-host
  // origin on port 3776, where a proxy strips T3's anti-iframe headers and
  // root-relative asset paths (/assets/...) work natively.
  const t3Origin =
    typeof window !== "undefined"
      ? `${window.location.protocol}//${window.location.hostname}:3776`
      : "https://hivedeck.perch-kingsnake.ts.net:3776";
  const t3DirectUrl = status?.url ?? "http://127.0.0.1:3773";
  const providerNames = ["codex", "claude", "opencode"];

  const runOnWindows = async (event: FormEvent) => {
    event.preventDefault();
    const prompt = localPrompt.trim();
    if (!prompt || localBusy) return;
    setLocalBusy(true);
    setLocalResult("Sending to the Windows desktop agent…");
    try {
      const response = await fetch(`${API}/api/orchestrate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt, agent_id: "ollama" }),
      });
      const task = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(task?.detail || "Could not start the Windows action");
      setLocalPrompt("");
      const deadline = Date.now() + 180000;
      let current = task;
      while (
        Date.now() < deadline &&
        ["routing", "queued", "running", "awaiting_approval"].includes(String(current?.status))
      ) {
        await new Promise((resolve) => window.setTimeout(resolve, 1000));
        const next = await fetch(`${API}/api/tasks/${task.id}`).then((item) => item.json());
        current = next;
        if (next.status === "awaiting_approval") {
          setLocalResult("This action requires approval in Review.");
          break;
        }
      }
      if (current.status === "completed")
        setLocalResult(typeof current.result === "string" ? current.result : "Windows action completed.");
      else if (["failed", "cancelled", "rejected"].includes(String(current.status)))
        setLocalResult(current.error || "Windows action failed.");
      else if (current.status !== "awaiting_approval")
        setLocalResult("Windows action is still running. Follow it in Swarm or Logs.");
    } catch (error) {
      setLocalResult(error instanceof Error ? error.message : "Windows action failed");
    } finally {
      setLocalBusy(false);
    }
  };

  useEffect(() => {
    let alive = true;
    fetch(`${t3Origin}/__pairing-url`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (alive && data?.pairing_url) setFrameUrl(data.pairing_url);
        else if (alive) setFrameUrl(`${t3Origin}/`);
      })
      .catch(() => { if (alive) setFrameUrl(`${t3Origin}/`); });
    return () => { alive = false; };
  }, [t3Origin]);

  useEffect(() => {
    let alive = true;
    const read = () =>
      fetch(`${API}/api/t3/status`)
        .then((response) => response.json())
        .then((value) => { if (alive) setStatus(value as T3Status); })
        .catch(() => { if (alive) setStatus(null); });
    void read();
    const timer = window.setInterval(read, 5000);
    return () => { alive = false; window.clearInterval(timer); };
  }, []);

  return (
    <section className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-border bg-background">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.18em] text-muted-foreground">T3 Code</p>
          <p className="text-sm text-foreground">Coding-agent workspace on EC2 · embedded in the deck</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {providerNames.map((name) => {
            const provider = status?.providers?.[name];
            return (
              <span key={name} className={`rounded-full border px-2.5 py-1 text-xs ${provider?.installed ? "border-emerald-500/40 text-emerald-400" : "border-border text-muted-foreground"}`}>
                {name} · {provider?.installed ? "installed" : "not found"}
              </span>
            );
          })}
          <a href={t3DirectUrl} target="_blank" rel="noreferrer" className="rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground hover:bg-muted">Open in new tab ↗</a>
        </div>
      </header>

      <form onSubmit={runOnWindows} className="flex shrink-0 items-center gap-2 border-b border-border bg-emerald-500/5 px-4 py-3">
        <span className="hidden font-mono text-[10px] uppercase tracking-widest text-emerald-400 sm:inline">Windows action</span>
        <input value={localPrompt} onChange={(e) => setLocalPrompt(e.target.value)}
          placeholder="Run a command on this Windows machine…"
          className="min-w-0 flex-1 bg-transparent px-2 py-2 text-sm outline-none placeholder:text-muted-foreground" />
        <button type="submit" disabled={!localPrompt.trim() || localBusy}
          className="shrink-0 rounded-md bg-primary px-3 py-2 text-xs text-primary-foreground disabled:opacity-40">
          {localBusy ? "Running…" : "Run locally"}
        </button>
      </form>
      {localResult && (
        <div className="max-h-20 shrink-0 overflow-auto border-b border-border bg-muted/10 px-4 py-2 font-mono text-xs text-muted-foreground">{localResult}</div>
      )}
      {!frameReady && (
        <div className="border-b border-border bg-muted/10 px-4 py-2 text-xs text-muted-foreground">Loading T3 Code…</div>
      )}
      {frameUrl && (
        <iframe
          title="T3 Code"
          key={frameUrl}
          src={frameUrl}
          onLoad={() => setFrameReady(true)}
          className="min-h-0 w-full flex-1 border-0 bg-background"
          allow="clipboard-read; clipboard-write; microphone"
        />
      )}
    </section>
  );
}
