import { useState } from "react";

// n8n is served from a sibling subdomain so the gate cookie (Domain=hivedeck.online)
// is a same-site cookie and survives the iframe. Falls back to the signed gate
// bridge when no n8n origin is configured for the current host.
const n8nUrl = () => {
  const configured = import.meta.env["VITE_N8N_URL"] as string | undefined;
  if (configured) return configured;
  if (typeof window === "undefined") return "/n8n/bridge";
  const host = window.location.hostname;
  if (host.startsWith("deck.")) return `${window.location.protocol}//n8n.${host.slice(5)}/`;
  return `${window.location.origin}/n8n/bridge`;
};

export function AutomationsView() {
  const [url] = useState(n8nUrl);
  const [ready, setReady] = useState(false);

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
