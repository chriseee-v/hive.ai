import { useState } from "react";

// Go through the deck's own gate first: it is same-origin, so the browser always
// sends the session cookie (even an older host-only one). The gate exchanges it
// for a short-lived ticket and redirects to the n8n sibling subdomain, where a
// Domain=hivedeck.online cookie is set. That keeps the embedded n8n session
// valid for every asset request, regardless of whether the user re-logged in
// after the cookie scope changed.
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
