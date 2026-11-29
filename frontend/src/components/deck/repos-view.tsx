import { useCallback, useEffect, useState, type FormEvent } from "react";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : "http://127.0.0.1:8001";

type Analysis = {
  name?: string;
  purpose?: string;
  stack?: string[];
  structure?: string;
  key_files?: string[];
  how_to_run?: string;
  notes?: string;
  description?: string | null;
  language?: string | null;
  stars?: number | null;
  forks?: number | null;
  updated_at?: string | null;
  license?: string | null;
  private?: boolean;
  repo_url?: string;
};

type Job = {
  id: string;
  url: string;
  repo?: string;
  status: "queued" | "running" | "completed" | "failed";
  created: number;
  finished?: number;
  result?: Analysis;
  error?: string | null;
};

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API}${path}`, init);
  const data = (await r.json().catch(() => ({}))) as { detail?: string; error?: string };
  if (!r.ok) throw new Error(data?.detail || data?.error || `Request failed (${r.status})`);
  return data as T;
}

const fmt = (ts?: number) => (ts ? new Date(ts * 1000).toLocaleString() : "");

export function ReposView() {
  const [url, setUrl] = useState("");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selected, setSelected] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [token, setToken] = useState("");
  const [tokenStatus, setTokenStatus] = useState<{ configured: boolean; source: string } | null>(null);

  const load = useCallback(async () => {
    try {
      const d = await call<{ jobs: Job[] }>("/api/repos/jobs?limit=30");
      setJobs(d.jobs || []);
      setError(null);
      setSelected((prev) => (prev ? d.jobs.find((j) => j.id === prev.id) || prev : d.jobs[0] || null));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load jobs");
    }
  }, []);

  const loadToken = useCallback(async () => {
    try {
      setTokenStatus(await call<{ configured: boolean; source: string }>("/api/repos/token"));
    } catch {
      setTokenStatus(null);
    }
  }, []);

  useEffect(() => {
    void load();
    void loadToken();
    const t = window.setInterval(() => void load(), 2500);
    return () => window.clearInterval(t);
  }, [load, loadToken]);

  const analyze = async (event: FormEvent) => {
    event.preventDefault();
    const value = url.trim();
    if (!value || busy) return;
    setBusy(true);
    setError(null);
    try {
      const job = await call<Job>("/api/repos/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: value }),
      });
      setSelected(job);
      setUrl("");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not start analysis");
    } finally {
      setBusy(false);
    }
  };

  const saveToken = async (event: FormEvent) => {
    event.preventDefault();
    if (!token.trim()) return;
    try {
      const status = await call<{ configured: boolean; source: string }>("/api/repos/token", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: token.trim() }),
      });
      setTokenStatus(status);
      setToken("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save token");
    }
  };

  const r = selected?.result;
  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto p-4">
      <div className="border border-border bg-card p-4">
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <span className="font-mono text-[11px] uppercase tracking-widest text-muted-foreground">
            GitHub repo analyzer · T3 Code reads the full source
          </span>
          {tokenStatus && (
            <span className={`rounded-full border px-2.5 py-1 font-mono text-[10px] ${tokenStatus.configured ? "border-emerald-500/40 text-emerald-400" : "border-border text-muted-foreground"}`}>
              token: {tokenStatus.configured ? `configured (${tokenStatus.source})` : "not set"}
            </span>
          )}
        </div>
        <form onSubmit={analyze} className="flex gap-2">
          <input
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://github.com/owner/repo"
            className="min-w-0 flex-1 border border-border bg-background px-3 py-2 font-mono text-sm outline-none placeholder:text-muted-foreground"
          />
          <button type="submit" disabled={!url.trim() || busy} className="shrink-0 bg-primary px-4 py-2 text-xs text-primary-foreground disabled:opacity-40">
            {busy ? "Queued…" : "Analyze"}
          </button>
        </form>
        <form onSubmit={saveToken} className="mt-3 flex gap-2">
          <input
            type="password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder="GitHub personal access token (for private repos)"
            className="min-w-0 flex-1 border border-border bg-background px-3 py-2 font-mono text-xs outline-none placeholder:text-muted-foreground"
          />
          <button type="submit" disabled={!token.trim()} className="shrink-0 border border-border px-3 py-2 text-xs disabled:opacity-40">Save token</button>
        </form>
        {error && <p className="mt-2 text-xs text-destructive">{error}</p>}
      </div>

      <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-[240px_1fr]">
        <div className="border border-border bg-card/40">
          <div className="border-b border-border px-3 py-2 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Recent analyses</div>
          <div className="max-h-[60vh] overflow-auto">
            {jobs.map((j) => (
              <button
                key={j.id}
                onClick={() => setSelected(j)}
                className={`block w-full border-b border-border px-3 py-2 text-left font-mono text-[11px] ${selected?.id === j.id ? "bg-muted" : ""}`}
              >
                <span className="block truncate text-foreground">{j.url.replace("https://github.com/", "")}</span>
                <span className="text-muted-foreground">{j.status} · {fmt(j.created)}</span>
              </button>
            ))}
            {!jobs.length && <p className="p-3 text-xs text-muted-foreground">No analyses yet.</p>}
          </div>
        </div>

        <div className="border border-border bg-card/40 p-4">
          {!selected && <p className="text-sm text-muted-foreground">Paste a GitHub URL above to analyze a repository in place.</p>}
          {selected && (
            <>
              <div className="mb-4 flex flex-wrap items-center gap-3">
                <h3 className="text-lg font-semibold">{r?.name || selected.repo || selected.url}</h3>
                <span className={`rounded-full border px-2.5 py-1 font-mono text-[10px] ${selected.status === "completed" ? "border-emerald-500/40 text-emerald-400" : selected.status === "failed" ? "border-destructive/40 text-destructive" : "border-border text-muted-foreground"}`}>
                  {selected.status}
                </span>
                {r?.repo_url && (
                  <a href={r.repo_url} target="_blank" rel="noreferrer" className="font-mono text-[10px] text-muted-foreground hover:text-foreground">open on GitHub ↗</a>
                )}
              </div>
              {selected.status === "failed" && <p className="text-sm text-destructive">{selected.error}</p>}
              {["queued", "running"].includes(selected.status) && (
                <div className="flex items-center gap-3 text-sm text-muted-foreground">
                  <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-primary" />
                  Cloning the repo, registering it with T3 Code, and reading the full source tree…
                </div>
              )}
              {r && (
                <div className="space-y-4 text-sm">
                  <div><div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Purpose</div><p>{r.purpose || r.description || "—"}</p></div>
                  {!!r.stack?.length && (
                    <div><div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Stack</div><div className="flex flex-wrap gap-2">{r.stack.map((s) => <span key={s} className="rounded-full border border-border px-2.5 py-1 font-mono text-[10px]">{s}</span>)}</div></div>
                  )}
                  <div><div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Structure</div><p className="whitespace-pre-wrap">{r.structure || "—"}</p></div>
                  {!!r.key_files?.length && (
                    <div><div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Key files</div><ul className="list-inside list-disc font-mono text-xs">{r.key_files.map((f) => <li key={f}>{f}</li>)}</ul></div>
                  )}
                  <div><div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">How to run</div><p className="whitespace-pre-wrap">{r.how_to_run || "—"}</p></div>
                  {r.notes && <div><div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Notes</div><p className="whitespace-pre-wrap">{r.notes}</p></div>}
                  <div className="flex flex-wrap gap-4 border-t border-border pt-3 font-mono text-[10px] text-muted-foreground">
                    {r.language && <span>language: {r.language}</span>}
                    {typeof r.stars === "number" && <span>stars: {r.stars}</span>}
                    {r.license && <span>license: {r.license}</span>}
                    {r.updated_at && <span>updated: {String(r.updated_at).slice(0, 10)}</span>}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </section>
  );
}
