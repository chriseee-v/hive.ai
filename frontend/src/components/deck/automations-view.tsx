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
    <section className="relative flex min-h-0 flex-1 flex-col overflow-hidden bg-background">
      {!ready && <div className="absolute inset-0 z-10 grid place-items-center bg-background text-xs text-muted-foreground">Loading n8n…</div>}
      <iframe
        key={url}
        title="n8n Automations"
        src={url}
        onLoad={() => setReady(true)}
        className="h-full w-full flex-1 border-0 bg-background"
        allow="clipboard-read; clipboard-write; microphone"
      />
      <a href={url} target="_blank" rel="noreferrer"
        className="absolute bottom-3 right-3 z-20 rounded-full border border-border bg-background/90 px-3 py-1 text-[10px] text-muted-foreground backdrop-blur hover:text-foreground">Open in new tab ↗</a>
    </section>
  );
}
