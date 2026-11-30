import { useState } from "react";

// The n8n gate lives on a different host and cannot read the deck's host-only
// session cookie. /n8n/bridge (served by the public deck gate) exchanges that
// session for a short-lived ticket and lands the browser on the n8n gate.
const bridgeUrl = () =>
  typeof window === "undefined" ? "/n8n/bridge" : `${window.location.origin}/n8n/bridge`;

export function AutomationsView() {
  const [url] = useState(bridgeUrl);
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
