import { useEffect, useState, type FormEvent } from "react";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : "http://127.0.0.1:8001";

type Provider = {
  installed: boolean;
  ready?: boolean;
  path?: string | null;
  version?: string | null;
};
type T3Status = {
  enabled: boolean;
  url: string;
  server_command: string | null;
  providers: Record<string, Provider>;
};

export function T3ChatPanel() {
  const [status, setStatus] = useState<T3Status | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [pairingToken, setPairingToken] = useState("");
  const [pairingUrl, setPairingUrl] = useState<string | null>(null);
  const [autoPaired, setAutoPaired] = useState(false);
  const [localPrompt, setLocalPrompt] = useState("");
  const [localBusy, setLocalBusy] = useState(false);
  const [localResult, setLocalResult] = useState<string | null>(null);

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
        setLocalResult(
          typeof current.result === "string" ? current.result : "Windows action completed.",
        );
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
    const read = () =>
      fetch(`${API}/api/t3/status`)
        .then((response) => response.json())
        .then((value) => {
          if (alive) setStatus(value as T3Status);
        })
        .catch(() => {
          if (alive) setStatus(null);
        });
    void read();
    const timer = window.setInterval(read, 5000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    let alive = true;
    const readHandoff = () => {
      // The deck runs on this host: ask for a freshly minted, long-lived pairing URL
      // so the token screen never appears. Falls back to the paired-device route.
      fetch(`${API}/api/t3/local-pairing`, { credentials: "include" })
        .then((response) => (response.ok ? response.json() : null))
        .then((data) => {
          if (alive && data?.pairing_url) {
            setPairingUrl(data.pairing_url);
            return true;
          }
          return false;
        })
        .catch(() => false)
        .then((local) => {
          if (local) return;
          const token =
            typeof window === "undefined"
              ? ""
              : (window.localStorage.getItem("command-centre-remote-token") ??
                window.sessionStorage.getItem("command-centre-remote-token") ??
                "");
          if (token && typeof window !== "undefined")
            window.localStorage.setItem("command-centre-remote-token", token);
          const headers: Record<string, string> = {};
          if (token) headers["Authorization"] = `Bearer ${token}`;
          fetch(`${API}/api/t3/pairing`, { credentials: "include", headers })
            .then((response) => (response.ok ? response.json() : null))
            .then((data) => {
              if (alive && data?.pairing_url) setPairingUrl(data.pairing_url);
            })
            .catch(() => {
              /* Retry while the device pairing is being approved. */
            });
        });
    };
    void readHandoff();
    const timer = window.setInterval(() => {
      if (!pairingUrl && !autoPaired) void readHandoff();
    }, 3000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [pairingUrl, autoPaired]);

  const t3Url = status?.url ?? "http://127.0.0.1:3773";
  const providerNames = ["codex", "claude", "opencode"];
  const serverReachable = loaded;
  const frameUrl = autoPaired ? t3Url : (pairingUrl ?? t3Url);

  return (
    <section className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-border bg-background">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-3">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.18em] text-muted-foreground">
            T3 Code
          </p>
          <p className="text-sm text-foreground">Coding-agent workspace on this Windows machine</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {providerNames.map((name) => {
            const provider = status?.providers?.[name];
            return (
              <span
                key={name}
                className={`rounded-full border px-2.5 py-1 text-xs ${provider?.installed ? "border-emerald-500/40 text-emerald-400" : "border-border text-muted-foreground"}`}
              >
                {name} · {provider?.installed ? "installed" : "not found"}
              </span>
            );
          })}
        </div>
      </header>
      <form
        onSubmit={runOnWindows}
        className="flex shrink-0 items-center gap-2 border-b border-border bg-emerald-500/5 px-4 py-3"
      >
        <span className="hidden font-mono text-[10px] uppercase tracking-widest text-emerald-400 sm:inline">
          Windows action
        </span>
        <input
          value={localPrompt}
          onChange={(event) => setLocalPrompt(event.target.value)}
          placeholder="Run a command on this Windows machine…"
          className="min-w-0 flex-1 bg-transparent px-2 py-2 text-sm outline-none placeholder:text-muted-foreground"
        />
        <button
          type="submit"
          disabled={!localPrompt.trim() || localBusy}
          className="shrink-0 rounded-md bg-primary px-3 py-2 text-xs text-primary-foreground disabled:opacity-40"
        >
          {localBusy ? "Running…" : "Run locally"}
        </button>
      </form>
      {localResult && (
        <div className="max-h-20 shrink-0 overflow-auto border-b border-border bg-muted/10 px-4 py-2 font-mono text-xs text-muted-foreground">
          {localResult}
        </div>
      )}
      {!serverReachable && (
        <div className="flex items-center justify-between gap-4 border-b border-border bg-muted/20 px-4 py-3 text-sm">
          <span>
            {status ? (
              "T3 Code is running on Windows, but this device cannot reach its LAN UI on port 3773. Run .\\setup-t3-lan-firewall.ps1 once as Administrator, then reload."
            ) : (
              <>
                T3 Code status is unavailable. Start it with{" "}
                <code className="rounded bg-muted px-1.5 py-0.5">.\run-t3.ps1</code>.
              </>
            )}
          </span>
          <a
            className="shrink-0 rounded-md border border-border px-3 py-1.5 text-xs hover:bg-muted"
            href={t3Url}
            target="_blank"
            rel="noreferrer"
          >
            Open T3
          </a>
        </div>
      )}
      {pairingUrl && !autoPaired && (
        <div className="flex flex-wrap items-center gap-3 border-b border-border bg-amber-500/10 px-4 py-3 text-sm">
          <span className="text-muted-foreground">
            If T3 shows an invalid token inside the iPad preview, complete pairing in a full browser
            tab:
          </span>
          <a
            className="rounded-md bg-primary px-3 py-1.5 text-xs text-primary-foreground"
            href={pairingUrl}
            target="_blank"
            rel="noreferrer"
          >
            Open T3 pairing in new tab
          </a>
        </div>
      )}
      {!pairingUrl && !autoPaired && (
        <div className="flex flex-wrap items-center gap-2 border-b border-border bg-muted/10 px-4 py-3 text-sm">
          <span className="text-muted-foreground">T3 pairing token:</span>
          <input
            value={pairingToken}
            onChange={(event) => setPairingToken(event.target.value)}
            placeholder="Paste the one-time token from the T3 terminal"
            className="min-w-64 flex-1 rounded-md border border-border bg-background px-3 py-1.5 text-xs outline-none focus:ring-1 focus:ring-primary"
          />
          <button
            type="button"
            disabled={!pairingToken.trim()}
            onClick={() =>
              setPairingUrl(`${t3Url}/pair#token=${encodeURIComponent(pairingToken.trim())}`)
            }
            className="rounded-md bg-primary px-3 py-1.5 text-xs text-primary-foreground disabled:opacity-40"
          >
            Connect T3
          </button>
        </div>
      )}
      <iframe
        title="T3 Code"
        src={frameUrl}
        onLoad={() => {
          setLoaded(true);
          if (pairingUrl && !autoPaired) {
            // The one-time token has been consumed; let the browser's T3 session
            // keep the iframe authenticated on subsequent loads.
            window.setTimeout(() => setAutoPaired(true), 4000);
          }
        }}
        className="min-h-0 w-full flex-1 border-0 bg-background"
        allow="clipboard-read; clipboard-write; microphone"
      />
    </section>
  );
}
