import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Star, Trash2, RefreshCw, Plus, ExternalLink } from "lucide-react";

import { commandCentreApi } from "@/lib/command-centre-api";

const API = commandCentreApi();

type Repo = {
  id: string;
  owner: string;
  repo: string;
  url: string;
  stars?: number | null;
  forks?: number | null;
  language?: string | null;
  description?: string | null;
  updated_at?: string | null;
  fetched_at?: number | null;
  error?: string | null;
  added_at?: string;
};

type Payload = { repos: Repo[]; total_stars: number; count: number };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API}${path}`, { credentials: "include", ...init });
  const data = (await r.json().catch(() => ({}))) as { detail?: string; error?: string };
  if (!r.ok) throw new Error(data?.detail || data?.error || `Request failed (${r.status})`);
  return data as T;
}

const fmtStars = (n?: number | null) => {
  if (typeof n !== "number") return "—";
  return n.toLocaleString();
};

export function GitHubStarsView() {
  const [data, setData] = useState<Payload>({ repos: [], total_stars: 0, count: 0 });
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (refresh = false) => {
    if (refresh) setRefreshing(true);
    try {
      const d = await call<Payload>(`/api/github-stars${refresh ? "?refresh=true" : ""}`);
      setData(d);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load star counts");
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const t = window.setInterval(() => void load(), 60000);
    return () => window.clearInterval(t);
  }, [load]);

  const add = async (event: FormEvent) => {
    event.preventDefault();
    const value = input.trim();
    if (!value || busy) return;
    setBusy(true);
    setError(null);
    try {
      await call<Repo>("/api/github-stars", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo: value }),
      });
      setInput("");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not add repo");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id: string) => {
    try {
      await call(`/api/github-stars/${encodeURIComponent(id)}`, { method: "DELETE" });
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not remove repo");
    }
  };

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto p-4">
      <div className="border border-border bg-card p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="font-mono text-[11px] uppercase tracking-widest text-muted-foreground">
              GitHub Star Counter
            </div>
            <div className="mt-1 text-sm text-muted-foreground">
              Track repositories and watch their star counts.
            </div>
          </div>
          <div className="flex items-center gap-3">
            <div className="border border-border bg-background px-3 py-2 text-right">
              <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Total stars</div>
              <div className="font-mono text-2xl text-foreground">{data.total_stars.toLocaleString()}</div>
            </div>
            <button
              type="button"
              onClick={() => void load(true)}
              disabled={refreshing}
              className="inline-flex h-11 items-center gap-2 border border-border px-3 font-mono text-xs text-muted-foreground hover:text-foreground disabled:opacity-40"
              aria-label="Refresh star counts"
              title="Refresh star counts"
            >
              <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>

        <form onSubmit={add} className="flex gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="owner/repo or https://github.com/owner/repo"
            className="min-w-0 flex-1 border border-border bg-background px-3 py-2 font-mono text-sm outline-none placeholder:text-muted-foreground"
            aria-label="Repository to track"
          />
          <button
            type="submit"
            disabled={!input.trim() || busy}
            className="inline-flex shrink-0 items-center gap-2 bg-primary px-4 py-2 text-xs text-primary-foreground disabled:opacity-40"
          >
            <Plus className="h-4 w-4" />
            {busy ? "Adding…" : "Track repo"}
          </button>
        </form>
        {error && <p className="mt-2 text-xs text-destructive" role="alert">{error}</p>}
      </div>

      <div className="border border-border bg-card/40">
        <div className="grid grid-cols-[minmax(0,1fr)_auto_auto_auto] gap-3 border-b border-border px-4 py-2 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">
          <span>Repository</span>
          <span className="w-24 text-right">Stars</span>
          <span className="hidden w-20 text-right sm:block">Forks</span>
          <span className="w-20 text-right">Actions</span>
        </div>
        <div className="max-h-[65vh] overflow-auto">
          {data.repos.map((r) => (
            <div
              key={r.id}
              className="grid grid-cols-[minmax(0,1fr)_auto_auto_auto] items-center gap-3 border-b border-border px-4 py-3 last:border-b-0"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2 min-w-0">
                  <a
                    href={r.url}
                    target="_blank"
                    rel="noreferrer"
                    className="truncate font-mono text-sm text-foreground hover:text-primary"
                    title={r.url}
                  >
                    {r.owner}/{r.repo}
                  </a>
                  {r.language && (
                    <span className="hidden shrink-0 rounded-full border border-border px-2 py-0.5 font-mono text-[10px] text-muted-foreground md:inline">
                      {r.language}
                    </span>
                  )}
                </div>
                <div className="truncate text-xs text-muted-foreground">
                  {r.error ? <span className="text-destructive">{r.error}</span> : (r.description || "No description")}
                </div>
              </div>
              <div className="w-24 text-right font-mono text-lg text-foreground">
                <span className="inline-flex items-center justify-end gap-1">
                  <Star className="h-4 w-4 text-amber-400" fill="currentColor" />
                  {fmtStars(r.stars)}
                </span>
              </div>
              <div className="hidden w-20 text-right font-mono text-sm text-muted-foreground sm:block">
                {fmtStars(r.forks)}
              </div>
              <div className="flex w-20 items-center justify-end gap-1">
                <a
                  href={r.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex h-9 w-9 items-center justify-center border border-border text-muted-foreground hover:text-foreground"
                  aria-label={`Open ${r.owner}/${r.repo} on GitHub`}
                  title="Open on GitHub"
                >
                  <ExternalLink className="h-4 w-4" />
                </a>
                <button
                  type="button"
                  onClick={() => void remove(r.id)}
                  className="inline-flex h-9 w-9 items-center justify-center border border-border text-muted-foreground hover:text-destructive"
                  aria-label={`Remove ${r.owner}/${r.repo}`}
                  title="Remove"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            </div>
          ))}
          {!data.repos.length && (
            <div className="p-8 text-center text-sm text-muted-foreground">
              No repositories tracked yet. Add an <span className="font-mono">owner/repo</span> to start counting stars.
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
