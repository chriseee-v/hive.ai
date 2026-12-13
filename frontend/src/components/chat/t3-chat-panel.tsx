import { useEffect, useRef, useState, type FormEvent } from "react";
import { useWorkspace } from "@/components/deck/workspace-provider";
import { workspaceSnapshot } from "@/lib/workspace";
import { SECTION_META } from "@/components/deck/navigation-data";
import { identityHeaders } from "@/lib/identity";
import { Button } from "@/components/ui/button";
import { commandCentreApi } from "@/lib/command-centre-api";

const API = commandCentreApi();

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
  const [me, setMe] = useState<{ email?: string; is_owner?: boolean } | null>(null);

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
      const auth = await identityHeaders();
      if (!auth.Authorization) throw new Error("Sign in to Command Centre before running an agent action.");
      const headers = { "Content-Type": "application/json", ...auth };
      const response = await fetch(`${API}/api/orchestrate`, {
        method: "POST",
        headers,
        body: JSON.stringify({ prompt, agent_id: "opencode", workspace_context: workspaceContext }),
      });
      const task = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(task?.detail || "Could not start the Windows action");
      setLocalPrompt("");
      // 1-hour safety bound instead of the old 3-minute cap: agent actions
      // with native subagents legitimately run far longer than 3 minutes.
      const deadline = Date.now() + 3600000;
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
    (async () => {
      try {
        const headers = await identityHeaders();
        const r = await fetch(`${API}/api/me`, { credentials: "include", headers });
        const data = r.ok ? await r.json() : null;
        if (alive) setMe(data ?? { is_owner: false });
      } catch {
        if (alive) setMe({ is_owner: false });
      }
    })();
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    let alive = true;
    // Wait for identity to load so we don't burn a pairing token before we
    // know the user is owner / before the Clerk token is ready.
    if (!me) return () => { alive = false; };
    if (!me.is_owner) { setFrameUrl(null); return () => { alive = false; }; }
    (async () => {
      try {
        const headers = await identityHeaders();
        const r = await fetch(`${t3Origin}/__pairing-url`, { headers });
        const data = r.ok ? await r.json() : null;
        if (alive && data?.pairing_url) setFrameUrl(data.pairing_url);
        else if (alive) setFrameUrl(`${t3Origin}/`);
      } catch {
        if (alive) setFrameUrl(`${t3Origin}/`);
      }
    })();
    return () => { alive = false; };
  }, [t3Origin, me]);

  useEffect(() => {
    let alive = true;
    const read = async () => {
      try {
        const headers = await identityHeaders();
        const response = await fetch(`${API}/api/t3/status`, { credentials: "include", headers });
        const value = await response.json();
        if (alive) setStatus(value as T3Status);
      } catch {
        if (alive) setStatus(null);
      }
    };
    void read();
    const timer = window.setInterval(read, 5000);
    return () => { alive = false; window.clearInterval(timer); };
  }, []);

  if (me && !me.is_owner) {
    return (
      <section className="flex min-h-0 flex-1 flex-col items-center justify-center gap-3 bg-background p-6 text-center">
        <p className="font-mono text-[11px] uppercase text-muted-foreground">Private workspace</p>
        <h2 className="text-xl font-semibold">T3 chat is not shared</h2>
        <p className="max-w-md text-sm text-muted-foreground">
          This T3 workspace belongs to the owner environment. Your account will get its own isolated workspace when tenant T3 provisioning is enabled.
        </p>
      </section>
    );
  }

  return (
    <section className="relative flex min-h-0 flex-1 flex-col overflow-hidden bg-background">
      {!frameReady && frameUrl && <div className="absolute inset-0 z-10 grid place-items-center bg-background text-xs text-muted-foreground">Loading T3 Code…</div>}
      {frameUrl && (
        <iframe
          ref={frame}
          title="T3 Code"
          key={frameUrl}
          src={frameUrl}
          onLoad={() => { setFrameReady(true); setContextLinked(false); if (frameUrl) frame.current?.contentWindow?.postMessage({ type: "hivedeck.workspace.hello", schema_version: 1 }, new URL(frameUrl).origin); }}
          className="h-full w-full flex-1 border-0 bg-background"
          allow="clipboard-read; clipboard-write; microphone"
        />
      )}
      <a href={t3DirectUrl} target="_blank" rel="noreferrer"
        className="absolute bottom-3 right-3 z-20 rounded-full border border-border bg-background/90 px-3 py-1 text-[10px] text-muted-foreground backdrop-blur hover:text-foreground">Open in new tab ↗</a>
    </section>
  );
}
