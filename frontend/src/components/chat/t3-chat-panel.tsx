import { useEffect, useRef, useState, type FormEvent } from "react";
import { useWorkspace } from "@/components/deck/workspace-provider";
import { workspaceSnapshot } from "@/lib/workspace";
import { SECTION_META } from "@/components/deck/navigation-data";
import { supabase } from "@/integrations/supabase/client";
import { Button } from "@/components/ui/button";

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
  const workspace = useWorkspace();
  const frame = useRef<HTMLIFrameElement>(null);
  const [contextLinked, setContextLinked] = useState(false);
  const workspaceContext = workspaceSnapshot(workspace.state, "Chat", (tab) => SECTION_META[tab].label);
  const serializedContext = JSON.stringify(workspaceContext);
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
      const { data, error } = await supabase.auth.getSession();
      if (error) throw error;
      if (!data.session) throw new Error("Sign in to Command Centre before running an agent action.");
      const headers = { "Content-Type": "application/json", Authorization: `Bearer ${data.session.access_token}` };
      const response = await fetch(`${API}/api/orchestrate`, {
        method: "POST",
        headers,
        body: JSON.stringify({ prompt, agent_id: "ollama", workspace_context: workspaceContext }),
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
        const poll = await fetch(`${API}/api/tasks/${task.id}`, { headers });
        const next = await poll.json();
        if (!poll.ok) throw new Error(next?.detail || "Could not read agent status");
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

  // Opt-in bridge: only a capability message from the exact embedded window
  // and origin enables context delivery; never send tokens or transcript data.
  useEffect(() => {
    if (!frameUrl) return;
    const origin = new URL(frameUrl).origin;
    const receive = (event: MessageEvent) => {
      if (event.source !== frame.current?.contentWindow || event.origin !== origin) return;
      if (event.data?.type === "hivedeck.workspace.ready" && event.data?.schema_version === 1) setContextLinked(true);
    };
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, [frameUrl]);
  useEffect(() => {
    if (!contextLinked || !frameUrl) return;
    frame.current?.contentWindow?.postMessage({ type: "hivedeck.workspace.context", workspace_context: JSON.parse(serializedContext) }, new URL(frameUrl).origin);
  }, [contextLinked, frameUrl, serializedContext]);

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
    <section className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border border-border bg-background">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.18em] text-muted-foreground">T3 Code</p>
          <p className="text-sm text-foreground">Coding-agent workspace on EC2 · embedded in the deck</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {providerNames.map((name) => {
            const provider = status?.providers?.[name];
            return (
              <span key={name} className={`rounded-full border px-2.5 py-1 text-xs ${provider?.installed ? "border-success/40 text-success" : "border-border text-muted-foreground"}`}>
                {name} · {provider?.installed ? "installed" : "not found"}
              </span>
            );
          })}
          <a href={t3DirectUrl} target="_blank" rel="noreferrer" className="rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground hover:bg-muted">Open in new tab ↗</a>
        </div>
      </header>

      <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-border px-4 py-2" aria-label="Agent workspace context">
        <span className="font-mono text-[10px] uppercase text-muted-foreground">Open views</span>
        {workspaceContext.open_tabs.map((item) => <span key={item.tab} className="font-mono text-[11px]">{item.label}</span>)}
        <span className="w-full text-[11px] text-muted-foreground">{contextLinked ? "T3 context connected" : "Local requests include these views · T3 context not connected"}</span>
      </div>
      <form onSubmit={runOnWindows} className="flex shrink-0 items-center gap-2 border-b border-border bg-card px-4 py-3">
        <span className="hidden font-mono text-[10px] uppercase tracking-widest text-foreground sm:inline">Windows action</span>
        <input value={localPrompt} onChange={(e) => setLocalPrompt(e.target.value)}
          aria-label="Ask agent about open views"
          placeholder="Monitor or change the open views…"
          className="min-w-0 flex-1 bg-transparent px-2 py-2 text-sm outline-none placeholder:text-muted-foreground" />
        <Button type="submit" disabled={!localPrompt.trim() || localBusy}
          className="h-11 shrink-0 px-3 text-xs">
          {localBusy ? "Running…" : "Run locally"}
        </Button>
      </form>
      {localResult && (
        <div className="max-h-20 shrink-0 overflow-auto border-b border-border bg-muted/10 px-4 py-2 font-mono text-xs text-muted-foreground">{localResult}</div>
      )}
      {!frameReady && (
        <div className="border-b border-border bg-muted/10 px-4 py-2 text-xs text-muted-foreground">Loading T3 Code…</div>
      )}
      {frameUrl && (
        <iframe
          ref={frame}
          title="T3 Code"
          key={frameUrl}
          src={frameUrl}
          onLoad={() => { setFrameReady(true); setContextLinked(false); if (frameUrl) frame.current?.contentWindow?.postMessage({ type: "hivedeck.workspace.hello", schema_version: 1 }, new URL(frameUrl).origin); }}
          className="min-h-0 w-full flex-1 border-0 bg-background grayscale"
          allow="clipboard-read; clipboard-write; microphone"
        />
      )}
    </section>
  );
}
