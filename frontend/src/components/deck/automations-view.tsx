import { useEffect, useState } from "react";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : "http://127.0.0.1:8001";

type ShareInfo = { n8n_url?: string };

export function AutomationsView() {
  const [url, setUrl] = useState("https://hivedeck.perch-kingsnake.ts.net:5680/");
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let alive = true;
    fetch(`${API}/api/share/info`)
      .then((r) => r.json())
      .then((d: ShareInfo) => { if (alive && d.n8n_url) setUrl(d.n8n_url); })
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  return (
    <section className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.18em] text-muted-foreground">n8n Automations</p>
          <p className="text-sm text-foreground">Workflow automation · self-hosted on EC2 · persistent storage</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-full border border-emerald-500/40 px-2.5 py-1 text-xs text-emerald-400">unlimited workflows</span>
          <a href={url} target="_blank" rel="noreferrer" className="rounded-full border border-border px-3 py-1 text-xs text-muted-foreground hover:bg-muted">Open in new tab ↗</a>
        </div>
      </header>
      {!ready && <div className="border-b border-border bg-muted/10 px-4 py-2 text-xs text-muted-foreground">Loading n8n…</div>}
      <iframe
        key={url}
        title="n8n Automations"
        src={url}
        onLoad={() => setReady(true)}
        className="min-h-0 w-full flex-1 border-0 bg-background"
        allow="clipboard-read; clipboard-write; microphone"
      />
    </section>
  );
}
