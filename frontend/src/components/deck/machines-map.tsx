import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { cn } from "@/lib/utils";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : (import.meta.env["VITE_COMMAND_CENTRE_API"] ?? "http://127.0.0.1:8001");

const WS = API.replace(/^http/, "ws");

type Machine = {
  id: string;
  name: string;
  host: string;
  os?: string;
  online: boolean;
  kind?: string;
  cpu_percent?: number;
  memory_percent?: number;
  memory_used_mb?: number;
  memory_total_mb?: number;
};

type Proc = {
  pid: number;
  name: string;
  username?: string;
  memory_mb: number;
  memory_bytes?: number;
  cpu_percent: number;
  status?: string;
  cmdline?: string;
};

type BrowserTab = { id: string; title: string; url: string; favicon?: string };
type DesktopWindow = {
  handle: number;
  title: string;
  class_name?: string;
  pid: number;
  process?: string;
  foreground?: boolean;
  minimized?: boolean;
  bounds?: { left?: number; top?: number; width?: number; height?: number };
};
type WindowLayout = {
  name: string;
  place: { app?: string; title?: string; process?: string; slot: string; screen?: number }[];
};
type WindowSpace = { id: string; name: string; created?: number; window_count: number };
type DesktopControl = {
  name: string;
  automation_id?: string;
  control_type?: string;
  enabled?: boolean;
  offscreen?: boolean;
};
type WorkspaceItems = {
  tabs: BrowserTab[];
  browser_available: boolean;
  projects: { id: string; path: string; name: string; client: string; pid?: number }[];
  panes: { id: string; label: string; status: string; agent: string; client: string }[];
};
type T3MapState = { providers?: Record<string, { installed: boolean; ready?: boolean }> };
type T3MapTelemetry = {
  available: boolean;
  runs?: { run_id: string; provider: string; status: string; requested_at: string }[];
  subagents?: { subagent_id: string; provider: string; status: string; updated_at: string }[];
};

const pill =
  "inline-flex h-11 items-center justify-center rounded-full px-5 font-mono text-[12px] uppercase tracking-wider transition active:scale-95 disabled:opacity-40";

function fmtMem(mb: number) {
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
  return `${Math.round(mb)} MB`;
}

export function MachinesMap() {
  const [machines, setMachines] = useState<Machine[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string>("local");
  const [network, setNetwork] = useState<{
    provider?: string | null;
    installed: boolean;
    connected: boolean;
    peers?: { id: string; name: string; online: boolean; address?: string | null }[];
    error?: string | null;
  } | null>(null);
  const [t3State, setT3State] = useState<T3MapState | null>(null);
  const [t3Telemetry, setT3Telemetry] = useState<T3MapTelemetry | null>(null);

  const loadMachines = useCallback(() => {
    fetch(`${API}/api/machines`)
      .then((r) => r.json())
      .then((d) => {
        const list = Array.isArray(d?.machines) ? d.machines : [];
        setMachines(list);
        setError(null);
        if (list.length && !list.find((m: Machine) => m.id === selected)) setSelected(list[0].id);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load machines"));
  }, [selected]);

  useEffect(() => {
    void loadMachines();
    const t = setInterval(loadMachines, 5000);
    return () => clearInterval(t);
  }, [loadMachines]);

  useEffect(() => {
    let alive = true;
    const load = () =>
      fetch(`${API}/api/network/status`)
        .then((r) => r.json())
        .then((data) => {
          if (alive) setNetwork(data);
        })
        .catch(() => {
          if (alive)
            setNetwork({
              installed: false,
              connected: false,
              error: "Network presence status is unavailable.",
            });
        });
    void load();
    const timer = setInterval(load, 10000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    let alive = true;
    const loadT3 = async () => {
      try {
        const token =
          typeof window === "undefined"
            ? ""
            : (window.localStorage.getItem("command-centre-remote-token") ?? "");
        const telemetryInit: RequestInit = {
          credentials: "include",
          ...(token ? { headers: { Authorization: `Bearer ${token}` } } : {}),
        };
        const stamp = Date.now();
        const [statusResponse, telemetryResponse] = await Promise.all([
          fetch(`${API}/api/t3/status?_=${stamp}`, { cache: "no-store" }),
          fetch(`${API}/api/t3/telemetry?_=${stamp}`, { ...telemetryInit, cache: "no-store" }),
        ]);
        const status = await statusResponse.json();
        const telemetry = telemetryResponse.ok ? await telemetryResponse.json() : null;
        if (alive) {
          setT3State(status);
          setT3Telemetry(telemetry);
        }
      } catch {
        if (alive) {
          setT3State(null);
          setT3Telemetry(null);
        }
      }
    };
    void loadT3();
    const timer = setInterval(() => void loadT3(), 5000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  const current = machines.find((m) => m.id === selected) ?? machines[0] ?? null;

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
      <div className="border border-border bg-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
              MACHINES MAP
            </div>
            <div className="mt-1 text-sm text-muted-foreground">
              Your machines, connection status, and remote control.
            </div>
          </div>
          <button onClick={loadMachines} className={cn(pill, "bg-card-2")}>
            Refresh
          </button>
        </div>
        {error && (
          <div className="mt-3 border border-destructive/40 bg-destructive/10 p-3 font-mono text-xs text-destructive">
            {error}
          </div>
        )}
        <div className="mt-3 flex flex-wrap items-center gap-3 border border-border bg-background p-3 font-mono text-[11px]">
          <span
            className={cn(
              "h-2 w-2 rounded-full",
              network?.connected ? "bg-success" : "bg-muted-foreground",
            )}
          />
          <span>NETWORK PRESENCE</span>
          <span className="text-muted-foreground">
            {network?.provider
              ? `${network.provider} · ${network.connected ? "connected" : "not connected"}`
              : "No VPN provider detected"}
          </span>
          {network?.connected && (
            <span className="text-muted-foreground">
              {network.peers?.filter((peer) => peer.online).length ?? 0} online peer(s)
            </span>
          )}
          {network?.error && <span className="text-muted-foreground">{network.error}</span>}
        </div>
        <div className="mt-3 border border-border bg-background p-3">
          <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
            AGENTS ON THIS MACHINE · T3 CODE
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            {Object.entries(t3State?.providers ?? {}).map(([name, provider]) => (
              <span
                key={name}
                className={cn(
                  "rounded-full border px-3 py-1.5 font-mono text-xs",
                  provider.installed
                    ? "border-success/50 text-success"
                    : "border-border text-muted-foreground",
                )}
              >
                {name} · {provider.installed ? "available" : "not installed"}
              </span>
            ))}
            <span className="rounded-full border border-border px-3 py-1.5 font-mono text-xs text-muted-foreground">
              {t3Telemetry?.subagents?.filter(
                (agent) => !["completed", "failed", "settled"].includes(agent.status.toLowerCase()),
              ).length ?? 0}{" "}
              active delegated agents
            </span>
          </div>
          {!t3State && (
            <p className="mt-2 text-sm text-muted-foreground">T3 agent presence is unavailable.</p>
          )}
        </div>
        <div className="dotgrid relative mt-5 min-h-[14rem] overflow-hidden border border-border bg-background/40 p-4">
          <svg viewBox="0 0 1000 260" className="h-full w-full">
            {machines.map((m, i) => {
              const cx = 140 + (i % 4) * 240;
              const cy = 90 + Math.floor(i / 4) * 120;
              const active = m.id === selected;
              return (
                <g key={m.id} onClick={() => setSelected(m.id)} className="cursor-pointer">
                  {i > 0 && (
                    <line
                      x1={140}
                      y1={90}
                      x2={cx}
                      y2={cy}
                      stroke="var(--border)"
                      strokeDasharray="4 6"
                    />
                  )}
                  {m.online && (
                    <line
                      x1={140}
                      y1={90}
                      x2={cx}
                      y2={cy}
                      stroke="var(--primary)"
                      strokeWidth="2"
                      strokeDasharray="2 8"
                      opacity={active ? 1 : 0.4}
                    >
                      <animate
                        attributeName="stroke-dashoffset"
                        from="0"
                        to="-20"
                        dur="2s"
                        repeatCount="indefinite"
                      />
                    </line>
                  )}
                  <circle
                    cx={cx}
                    cy={cy}
                    r={active ? 46 : 40}
                    fill="var(--card)"
                    stroke={
                      active
                        ? "var(--primary)"
                        : m.online
                          ? "var(--success, var(--primary))"
                          : "var(--border)"
                    }
                    strokeWidth={active ? 4 : 2}
                  />
                  <circle cx={cx + 26} cy={cy - 26} r="7" fill={m.online ? "#22c55e" : "#71717a"} />
                  <text
                    x={cx}
                    y={cy - 2}
                    textAnchor="middle"
                    fill="var(--foreground)"
                    fontSize="14"
                    fontWeight="600"
                  >
                    {m.name.length > 14 ? m.name.slice(0, 13) + "…" : m.name}
                  </text>
                  <text
                    x={cx}
                    y={cy + 16}
                    textAnchor="middle"
                    fill="var(--muted-foreground)"
                    fontSize="10"
                    fontFamily="monospace"
                  >
                    {m.online ? "ONLINE" : "OFFLINE"}
                  </text>
                </g>
              );
            })}
            {!machines.length && (
              <text
                x="500"
                y="130"
                textAnchor="middle"
                fill="var(--muted-foreground)"
                fontSize="14"
              >
                No machines found
              </text>
            )}
          </svg>
          <div className="pointer-events-none absolute bottom-3 right-3 font-mono text-[10px] text-muted-foreground">
            Tap a machine to connect and manage it
          </div>
        </div>
      </div>

      {current ? (
        <MachinePanel machine={current} />
      ) : (
        <div className="border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
          Select a machine to connect.
        </div>
      )}
    </section>
  );
}

function MachinePanel({ machine }: { machine: Machine }) {
  const [view, setView] = useState<"windows" | "processes" | "browser" | "workspace" | "screen">(
    "windows",
  );
  const online = machine.online && machine.id === "local";
  return (
    <div className="flex min-h-0 flex-1 flex-col border border-border bg-card">
      <div className="flex flex-wrap items-center gap-3 border-b border-border p-4">
        <span className={cn("h-2.5 w-2.5 rounded-full", online ? "bg-green-500" : "bg-zinc-500")} />
        <div className="min-w-0">
          <div className="truncate font-semibold">{machine.name}</div>
          <div className="font-mono text-[11px] text-muted-foreground">
            {machine.os ?? machine.host} · {online ? "connected" : "not available for control yet"}
          </div>
        </div>
        <div className="ml-auto flex flex-wrap gap-2 font-mono text-[11px] text-muted-foreground">
          {machine.cpu_percent != null && <span>CPU {Math.round(machine.cpu_percent)}%</span>}
          {machine.memory_percent != null && <span>MEM {Math.round(machine.memory_percent)}%</span>}
        </div>
      </div>
      <div className="flex gap-1 border-b border-border bg-background p-2">
        {(
          [
            ["windows", "Windows"],
            ["processes", "Apps & Processes"],
            ["browser", "Browser Tabs"],
            ["workspace", "Workspace"],
            ["screen", "Live Screen"],
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            onClick={() => setView(k)}
            className={cn(
              "h-11 flex-1 rounded-full px-3 text-sm",
              view === k ? "bg-foreground font-semibold text-background" : "text-muted-foreground",
            )}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="min-h-0 flex-1 p-4">
        {!online ? (
          <div className="grid h-60 place-items-center border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
            Remote machine control is not connected yet. This PC (local) is available for full
            control now; other machines can be added once a remote agent connection is configured.
          </div>
        ) : view === "windows" ? (
          <WindowsView machineId={machine.id} />
        ) : view === "processes" ? (
          <ProcessesView machineId={machine.id} />
        ) : view === "browser" ? (
          <BrowserView machineId={machine.id} />
        ) : view === "workspace" ? (
          <WorkspaceView machineId={machine.id} />
        ) : (
          <ScreenView machineId={machine.id} />
        )}
      </div>
    </div>
  );
}

function WindowsView({ machineId }: { machineId: string }) {
  const [windows, setWindows] = useState<DesktopWindow[]>([]);
  const [controls, setControls] = useState<DesktopControl[]>([]);
  const [controlWindow, setControlWindow] = useState<number | null>(null);
  const [layouts, setLayouts] = useState<WindowLayout[]>([]);
  const [spaces, setSpaces] = useState<WindowSpace[]>([]);
  const [spaceName, setSpaceName] = useState("");
  const [thumbs, setThumbs] = useState(true);
  const [tick, setTick] = useState(0);
  const [broken, setBroken] = useState<Record<number, boolean>>({});
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await fetch(`${API}/api/machines/${machineId}/windows`);
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "Windows enumeration is unavailable");
      setWindows(Array.isArray(d?.windows) ? d.windows : []);
      setMessage(null);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not read desktop windows");
    } finally {
      setLoading(false);
    }
  }, [machineId]);

  const loadWall = useCallback(async () => {
    try {
      const [layoutResponse, spaceResponse] = await Promise.all([
        fetch(`${API}/api/machines/${machineId}/window-layouts`),
        fetch(`${API}/api/machines/${machineId}/window-spaces`),
      ]);
      const layoutData = await layoutResponse.json();
      const spaceData = await spaceResponse.json();
      if (layoutResponse.ok)
        setLayouts(Array.isArray(layoutData?.layouts) ? layoutData.layouts : []);
      if (spaceResponse.ok) setSpaces(Array.isArray(spaceData?.spaces) ? spaceData.spaces : []);
    } catch {
      // the wall works without saved layouts and Spaces
    }
  }, [machineId]);

  useEffect(() => {
    void load();
    void loadWall();
    const timer = setInterval(load, 2500);
    const wall = setInterval(() => void loadWall(), 20000);
    return () => {
      clearInterval(timer);
      clearInterval(wall);
    };
  }, [load, loadWall]);

  useEffect(() => {
    if (!thumbs) return;
    const timer = setInterval(() => setTick((value) => value + 1), 10000);
    return () => clearInterval(timer);
  }, [thumbs]);

  const act = async (item: DesktopWindow, action: "focus" | "minimize" | "restore" | "close") => {
    if (action === "close" && !globalThis.confirm(`Close "${item.title}"?`)) return;
    try {
      const r = await fetch(`${API}/api/machines/${machineId}/windows/${item.handle}/${action}`, {
        method: "POST",
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "Window action failed");
      setMessage(`${action} requested for ${item.title}`);
      void load();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Window action failed");
    }
  };

  const moveTo = async (item: DesktopWindow, slot: string) => {
    try {
      const r = await fetch(`${API}/api/machines/${machineId}/windows/${item.handle}/layout`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ slot }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "Could not move the window");
      setMessage(`${item.title} → ${slot}`);
      void load();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not move the window");
    }
  };

  const applyLayout = async (name: string) => {
    try {
      const r = await fetch(`${API}/api/machines/${machineId}/window-layouts`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "apply", name }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "Could not apply the layout");
      setMessage(`${d.moved?.length ?? 0} windows arranged as ${name}`);
      void load();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not apply the layout");
    }
  };

  const captureSpace = async () => {
    const name = spaceName.trim();
    if (!name) {
      setMessage("Name the Space first");
      return;
    }
    try {
      const r = await fetch(`${API}/api/machines/${machineId}/window-spaces`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "capture", name }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "Could not capture the Space");
      setSpaceName("");
      setMessage(`Saved Space ${name}`);
      await loadWall();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not capture the Space");
    }
  };

  const restoreSpace = async (space: WindowSpace) => {
    try {
      const r = await fetch(`${API}/api/machines/${machineId}/window-spaces`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "apply", id: space.id }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "Could not restore the Space");
      setMessage(`${d.restored?.length ?? 0} windows restored from ${space.name}`);
      void load();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not restore the Space");
    }
  };

  const forgetSpace = async (space: WindowSpace) => {
    try {
      const r = await fetch(`${API}/api/machines/${machineId}/window-spaces`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "delete", id: space.id }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "Could not delete the Space");
      await loadWall();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not delete the Space");
    }
  };

  const inspectControls = async (item: DesktopWindow) => {
    try {
      const r = await fetch(`${API}/api/machines/${machineId}/windows/${item.handle}/controls`);
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "UI Automation is unavailable");
      setControls(
        Array.isArray(d?.controls)
          ? d.controls.filter((c: DesktopControl) => c.name || c.automation_id)
          : [],
      );
      setControlWindow(item.handle);
      setMessage(`${d?.count ?? 0} real UI Automation controls found in ${item.title}`);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Could not inspect controls");
    }
  };

  const invoke = async (control: DesktopControl) => {
    if (controlWindow == null) return;
    try {
      const r = await fetch(
        `${API}/api/machines/${machineId}/windows/${controlWindow}/controls/invoke`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: control.name, automation_id: control.automation_id }),
        },
      );
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "Control invocation failed");
      setMessage(`Invoked ${control.name || control.automation_id}`);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Control invocation failed");
    }
  };

  return (
    <div className="flex h-full min-h-[22rem] flex-col">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <button onClick={() => void load()} className={cn(pill, "bg-card-2")}>
          {loading ? "Reading…" : "Refresh windows"}
        </button>
        <button
          onClick={() => setThumbs((value) => !value)}
          className={cn(
            pill,
            thumbs ? "bg-foreground text-background" : "border border-border bg-card",
          )}
        >
          Thumbnails {thumbs ? "on" : "off"}
        </button>
        <span className="font-mono text-[11px] text-muted-foreground">
          {windows.length} visible windows · live Win32 data
        </span>
      </div>

      {message && (
        <div className="mb-3 border border-border bg-background p-2 font-mono text-xs text-muted-foreground">
          {message}
        </div>
      )}

      <div className="mb-3 grid gap-2 border border-border bg-card p-3 lg:grid-cols-2">
        <div>
          <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">
            Saved layouts
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {layouts.map((layout) => (
              <button
                key={layout.name}
                onClick={() => void applyLayout(layout.name)}
                className="border border-border bg-background px-2.5 py-1.5 text-xs hover:border-primary"
                title={`${layout.place.length} placements`}
              >
                {layout.name}
              </button>
            ))}
            {!layouts.length && <span className="text-xs text-muted-foreground">None yet.</span>}
          </div>
        </div>
        <div>
          <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">
            Spaces · exact window sets
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {spaces.map((space) => (
              <span key={space.id} className="flex items-center border border-border bg-background">
                <button
                  onClick={() => void restoreSpace(space)}
                  className="px-2.5 py-1.5 text-xs hover:text-primary"
                >
                  {space.name}
                  <span className="ml-1 font-mono text-[9px] text-muted-foreground">
                    {space.window_count}
                  </span>
                </button>
                <button
                  onClick={() => void forgetSpace(space)}
                  className="border-l border-border px-2 py-1.5 font-mono text-[10px] text-muted-foreground hover:text-destructive"
                  aria-label={`Delete ${space.name}`}
                >
                  ×
                </button>
              </span>
            ))}
            <input
              value={spaceName}
              onChange={(event) => setSpaceName(event.target.value)}
              placeholder="Name this Space"
              className="h-8 w-40 border border-border bg-background px-2 text-xs outline-none focus:border-primary"
            />
            <button
              onClick={() => void captureSpace()}
              className="border border-primary/50 px-2.5 py-1.5 font-mono text-[10px] uppercase text-primary"
            >
              Capture
            </button>
          </div>
          <div className="mt-1 font-mono text-[9px] text-muted-foreground">
            Saves every open window's exact place and size; apply puts them back.
          </div>
        </div>
      </div>

      <div className="min-h-0 flex-1 space-y-2 overflow-auto">
        {windows.map((item) => (
          <article
            key={item.handle}
            className={cn("border border-border p-3", item.foreground && "border-primary/70")}
          >
            <div className="flex items-start gap-3">
              {thumbs && !item.minimized && !broken[item.handle] ? (
                <img
                  src={`${API}/api/machines/${machineId}/windows/${item.handle}/thumb?t=${tick}`}
                  alt={`Thumbnail of ${item.title}`}
                  loading="lazy"
                  onError={() => setBroken((current) => ({ ...current, [item.handle]: true }))}
                  className="h-20 w-32 shrink-0 border border-border object-cover object-top"
                />
              ) : (
                <div className="grid h-20 w-32 shrink-0 place-items-center border border-dashed border-border font-mono text-[9px] text-muted-foreground">
                  {item.minimized ? "minimized" : "no picture"}
                </div>
              )}
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium" title={item.title}>
                  {item.title}
                </div>
                <div className="mt-1 truncate font-mono text-[10px] text-muted-foreground">
                  {item.process || "unknown process"} · PID {item.pid} · HWND {item.handle}
                  {item.foreground ? " · foreground" : ""}
                  {item.bounds?.width ? ` · ${item.bounds.width}×${item.bounds.height}` : ""}
                </div>
                <div className="mt-2 flex flex-wrap gap-1">
                  {["left", "right", "top", "bottom", "center", "full"].map((slot) => (
                    <button
                      key={slot}
                      onClick={() => void moveTo(item, slot)}
                      className="border border-border px-2 py-1 font-mono text-[9px] uppercase text-muted-foreground hover:border-primary hover:text-primary"
                    >
                      {slot}
                    </button>
                  ))}
                </div>
              </div>
              <div className="flex shrink-0 flex-wrap justify-end gap-1">
                <button
                  onClick={() => void act(item, "focus")}
                  className="h-9 rounded-full border border-border px-3 font-mono text-[10px] uppercase"
                >
                  Focus
                </button>
                <button
                  onClick={() => void inspectControls(item)}
                  className="h-9 rounded-full border border-primary/50 px-3 font-mono text-[10px] uppercase text-primary"
                >
                  Inspect UI
                </button>
                {item.minimized ? (
                  <button
                    onClick={() => void act(item, "restore")}
                    className="h-9 rounded-full border border-border px-3 font-mono text-[10px] uppercase"
                  >
                    Restore
                  </button>
                ) : (
                  <button
                    onClick={() => void act(item, "minimize")}
                    className="h-9 rounded-full border border-border px-3 font-mono text-[10px] uppercase"
                  >
                    Minimize
                  </button>
                )}
                <button
                  onClick={() => void act(item, "close")}
                  className="h-9 rounded-full border border-destructive/50 px-3 font-mono text-[10px] uppercase text-destructive"
                >
                  Close
                </button>
              </div>
            </div>
          </article>
        ))}
        {!windows.length && !message && (
          <div className="grid h-48 place-items-center border border-dashed border-border p-6 text-center text-sm text-muted-foreground">
            No visible titled windows were reported by Windows.
          </div>
        )}
      </div>

      {controlWindow != null && (
        <div className="mt-3 border-t border-border pt-3">
          <div className="mb-2 flex items-center justify-between">
            <span className="font-mono text-[11px] text-muted-foreground">
              UI AUTOMATION CONTROLS · {controls.length}
            </span>
            <button
              onClick={() => setControlWindow(null)}
              className="font-mono text-[10px] uppercase text-muted-foreground"
            >
              Hide
            </button>
          </div>
          <div className="max-h-48 space-y-1 overflow-auto">
            {controls.map((control, i) => (
              <button
                key={`${control.automation_id}-${i}`}
                disabled={control.enabled === false || control.offscreen}
                onClick={() => void invoke(control)}
                className="flex w-full items-center justify-between border border-border p-2 text-left text-xs disabled:opacity-40"
              >
                <span className="truncate">{control.name || "(unnamed control)"}</span>
                <span className="ml-2 shrink-0 font-mono text-[10px] text-muted-foreground">
                  {control.control_type?.replace("ControlType.", "")}
                </span>
              </button>
            ))}
            {!controls.length && (
              <div className="text-xs text-muted-foreground">
                No named controls were exposed by this window.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function ProcessesView({ machineId }: { machineId: string }) {
  const [procs, setProcs] = useState<Proc[]>([]);
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await fetch(
        `${API}/api/machines/${machineId}/processes?limit=400&q=${encodeURIComponent(q)}`,
      );
      const d = await r.json();
      setProcs(Array.isArray(d?.processes) ? d.processes : []);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Failed to load processes");
    } finally {
      setLoading(false);
    }
  }, [machineId, q]);

  useEffect(() => {
    void load();
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [load]);

  const kill = async (pid: number, name: string) => {
    if (!confirm(`Close "${name}" (PID ${pid})?`)) return;
    setBusy(pid);
    setMsg(null);
    try {
      const r = await fetch(`${API}/api/machines/${machineId}/processes/${pid}/kill`, {
        method: "POST",
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "Failed to close process");
      setMsg(`Closed ${d.name || name} (${pid})`);
      void load();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Failed to close process");
    } finally {
      setBusy(null);
    }
  };

  const top = useMemo(() => procs.slice(0, 200), [procs]);

  return (
    <div className="flex h-full min-h-[22rem] flex-col">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search app or PID…"
          className="h-11 min-w-[12rem] flex-1 rounded-full border border-border bg-background px-4 font-mono text-sm outline-none focus:border-primary"
        />
        <button onClick={() => void load()} className={cn(pill, "bg-card-2")}>
          {loading ? "Loading…" : "Refresh"}
        </button>
        <span className="font-mono text-[11px] text-muted-foreground">
          {procs.length} processes
        </span>
      </div>
      {msg && (
        <div className="mb-2 border border-border bg-background p-2 font-mono text-xs text-muted-foreground">
          {msg}
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-auto border border-border">
        <table className="w-full font-mono text-xs">
          <thead className="sticky top-0 bg-card text-left text-muted-foreground">
            <tr>
              <th className="p-3">App / Process</th>
              <th className="p-3">PID</th>
              <th className="p-3">Memory</th>
              <th className="p-3">CPU</th>
              <th className="p-3">Status</th>
              <th className="p-3">Action</th>
            </tr>
          </thead>
          <tbody>
            {top.map((p) => (
              <tr key={p.pid} className="border-t border-border hover:bg-background/60">
                <td
                  className="max-w-[22rem] truncate p-3 font-sans text-sm font-medium"
                  title={p.cmdline || p.name}
                >
                  {p.name || "—"}
                </td>
                <td className="p-3 text-muted-foreground">{p.pid}</td>
                <td className="p-3">{fmtMem(p.memory_mb)}</td>
                <td className="p-3">{(p.cpu_percent || 0).toFixed(1)}%</td>
                <td className="p-3 text-muted-foreground">{p.status || "—"}</td>
                <td className="p-3">
                  <button
                    disabled={busy === p.pid}
                    onClick={() => void kill(p.pid, p.name)}
                    className={cn(
                      "h-9 rounded-full border border-destructive/50 px-4 text-[11px] uppercase text-destructive hover:bg-destructive hover:text-destructive-foreground disabled:opacity-40",
                    )}
                  >
                    {busy === p.pid ? "Closing…" : "Close"}
                  </button>
                </td>
              </tr>
            ))}
            {!top.length && (
              <tr>
                <td colSpan={6} className="p-8 text-center text-sm text-muted-foreground">
                  No processes found.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="mt-2 font-mono text-[10px] text-muted-foreground">
        Sorted by memory (highest first). Closing a system process may require administrator rights.
      </div>
    </div>
  );
}

function BrowserView({ machineId }: { machineId: string }) {
  const [data, setData] = useState<{
    available: boolean;
    port?: number | null;
    tabs: BrowserTab[];
    hint?: string;
    count?: number;
  } | null>(null);
  const [loading, setLoading] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await fetch(`${API}/api/machines/${machineId}/browser/tabs`);
      const d = await r.json();
      setData(d);
      setMsg(null);
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Failed to load browser tabs");
    } finally {
      setLoading(false);
    }
  }, [machineId]);

  useEffect(() => {
    void load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [load]);

  const closeTab = async (id: string) => {
    setBusy(id);
    setMsg(null);
    try {
      const r = await fetch(`${API}/api/machines/${machineId}/browser/tabs/close`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "Failed to close tab");
      setMsg(`Closed tab`);
      void load();
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Failed to close tab");
    } finally {
      setBusy(null);
    }
  };

  const tabs = data?.tabs ?? [];
  return (
    <div className="flex h-full min-h-[22rem] flex-col">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <button onClick={() => void load()} className={cn(pill, "bg-card-2")}>
          {loading ? "Loading…" : "Refresh tabs"}
        </button>
        <span className="font-mono text-[11px] text-muted-foreground">
          {data?.available
            ? `${tabs.length} tab(s) via CDP port ${data.port}`
            : "CDP not connected"}
        </span>
      </div>
      {msg && (
        <div className="mb-2 border border-border bg-background p-2 font-mono text-xs text-muted-foreground">
          {msg}
        </div>
      )}
      {!data?.available ? (
        <div className="grid flex-1 place-items-center border border-dashed border-border p-6 text-center">
          <div>
            <div className="font-semibold">Browser remote debugging not detected</div>
            <p className="mt-2 max-w-xl text-sm text-muted-foreground">
              To list and close specific Chrome/Edge tabs, start the browser with remote debugging
              enabled, then refresh:
            </p>
            <pre className="mt-3 overflow-x-auto border border-border bg-background p-3 text-left font-mono text-xs">
              chrome.exe --remote-debugging-port=9222 msedge.exe --remote-debugging-port=9222
            </pre>
            {data?.hint && (
              <p className="mt-2 font-mono text-[11px] text-muted-foreground">{data.hint}</p>
            )}
          </div>
        </div>
      ) : (
        <div className="min-h-0 flex-1 space-y-2 overflow-auto">
          {tabs.map((t) => (
            <div key={t.id} className="flex items-center gap-3 border border-border p-3">
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{t.title || "(untitled tab)"}</div>
                <div className="truncate font-mono text-[11px] text-muted-foreground">{t.url}</div>
              </div>
              <button
                disabled={busy === t.id}
                onClick={() => void closeTab(t.id)}
                className={cn(
                  "h-10 rounded-full border border-destructive/50 px-4 font-mono text-[11px] uppercase text-destructive hover:bg-destructive hover:text-destructive-foreground disabled:opacity-40",
                )}
              >
                {busy === t.id ? "Closing…" : "Close tab"}
              </button>
            </div>
          ))}
          {!tabs.length && (
            <div className="border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
              No open page tabs found.
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function WorkspaceView({ machineId }: { machineId: string }) {
  const [data, setData] = useState<WorkspaceItems | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      const response = await fetch(`${API}/api/machines/${machineId}/workspace`);
      const next = await response.json();
      if (!response.ok) throw new Error(next?.detail || "Workspace state is unavailable");
      setData(next);
      setMessage(null);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Workspace state is unavailable");
    }
  }, [machineId]);
  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 5000);
    return () => clearInterval(timer);
  }, [load]);
  if (message)
    return (
      <div className="border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive">
        {message}
      </div>
    );
  if (!data)
    return (
      <div className="grid h-48 place-items-center text-sm text-muted-foreground">
        Reading Windows workspace state…
      </div>
    );
  return (
    <div className="space-y-5 overflow-auto">
      <section>
        <div className="mb-2 font-mono text-[11px] tracking-widest text-muted-foreground">
          OPEN BROWSER TABS · {data.tabs.length}
        </div>
        {data.tabs.length ? (
          <div className="space-y-2">
            {data.tabs.map((tab) => (
              <div key={tab.id} className="border border-border p-3">
                <div className="truncate font-medium">{tab.title || "(untitled tab)"}</div>
                <div className="truncate font-mono text-[11px] text-muted-foreground">
                  {tab.url}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="border border-dashed border-border p-4 text-sm text-muted-foreground">
            {data.browser_available
              ? "No page tabs were reported."
              : "No browser CDP session is connected."}
          </div>
        )}
      </section>
      <section>
        <div className="mb-2 font-mono text-[11px] tracking-widest text-muted-foreground">
          VS CODE WORKSPACES · {data.projects.length}
        </div>
        {data.projects.length ? (
          <div className="space-y-2">
            {data.projects.map((project) => (
              <div key={project.id} className="border border-border p-3">
                <div className="font-medium">{project.name}</div>
                <div className="truncate font-mono text-[11px] text-muted-foreground">
                  {project.path} · {project.client} · PID {project.pid ?? "—"}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="border border-dashed border-border p-4 text-sm text-muted-foreground">
            No VS Code workspace process was detected.
          </div>
        )}
      </section>
      <section>
        <div className="mb-2 font-mono text-[11px] tracking-widest text-muted-foreground">
          LIVE COMMAND CENTRE PANES · {data.panes.length}
        </div>
        {data.panes.length ? (
          <div className="space-y-2">
            {data.panes.map((pane) => (
              <div key={pane.id} className="flex items-center gap-3 border border-border p-3">
                <span className="h-2 w-2 rounded-full bg-primary" />
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{pane.label}</div>
                  <div className="font-mono text-[11px] text-muted-foreground">
                    {pane.agent} · {pane.status} · {pane.client}
                  </div>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="border border-dashed border-border p-4 text-sm text-muted-foreground">
            No active task panes.
          </div>
        )}
      </section>
      <div className="font-mono text-[10px] text-muted-foreground">
        Windows equivalent of the reference workspace view: browser CDP tabs, detected VS Code
        folders, and live backend task sessions.
      </div>
    </div>
  );
}

function ScreenView({ machineId }: { machineId: string }) {
  const [img, setImg] = useState<string | null>(null);
  const [status, setStatus] = useState<"connecting" | "live" | "error" | "stopped">("connecting");
  const [err, setErr] = useState<string | null>(null);
  const [remoteDesktop, setRemoteDesktop] = useState<{
    state: "preview" | "interactive" | "unconfigured" | "offline";
    kind?: string;
    url?: string | null;
    message?: string;
  } | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const [running, setRunning] = useState(true);
  const [remoteToken, setRemoteToken] = useState(() => {
    if (typeof window === "undefined") return "";
    const saved =
      window.localStorage.getItem("command-centre-remote-token") ??
      window.sessionStorage.getItem("command-centre-remote-token") ??
      "";
    if (saved) window.localStorage.setItem("command-centre-remote-token", saved);
    return saved;
  });
  const [paired, setPaired] = useState(() => {
    if (typeof window === "undefined") return false;
    return Boolean(
      window.localStorage.getItem("command-centre-remote-token") ??
      window.sessionStorage.getItem("command-centre-remote-token"),
    );
  });
  const [inputMessage, setInputMessage] = useState<string | null>(null);
  const [pairing, setPairing] = useState<{
    request_id: string;
    code: string;
    state: string;
  } | null>(null);
  const [virtualText, setVirtualText] = useState("");

  const startPairing = async () => {
    try {
      const response = await fetch(`${API}/api/remote/pair/start`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({
          device_name: /iPad/i.test(navigator.userAgent) ? "iPad" : "Browser device",
        }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data?.detail || "Could not start pairing");
      setPairing(data);
      setInputMessage(`Pairing code ${data.code} — approve it on the Windows host.`);
    } catch (e) {
      setInputMessage(e instanceof Error ? e.message : "Could not start pairing");
    }
  };

  useEffect(() => {
    if (!pairing) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const response = await fetch(`${API}/api/remote/pair/poll`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "include",
          body: JSON.stringify({ request_id: pairing.request_id, code: pairing.code }),
        });
        const data = await response.json().catch(() => ({}));
        if (cancelled) return;
        if (data.state === "paired" && data.token) {
          setRemoteToken(data.token);
          window.localStorage.setItem("command-centre-remote-token", data.token);
          setPaired(true);
          setPairing(null);
          setInputMessage("This device is paired. Virtual input is enabled.");
        } else if (data.state === "not_found") {
          setPairing(null);
          setInputMessage("Pairing request expired or was not found.");
        }
      } catch (e) {
        if (!cancelled) setInputMessage(e instanceof Error ? e.message : "Pairing check failed");
      }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), 2000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [pairing]);

  useEffect(() => {
    let alive = true;
    fetch(`${API}/api/remote/access/status`, { credentials: "include" })
      .then((response) => response.json())
      .then((data) => {
        if (alive && data?.paired) setPaired(true);
      })
      .catch(() => {
        /* Pairing controls remain available if the status check is offline. */
      });
    return () => {
      alive = false;
    };
  }, []);

  const sendInput = async (payload: Record<string, unknown>) => {
    try {
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (remoteToken.trim()) headers["Authorization"] = `Bearer ${remoteToken.trim()}`;
      const response = await fetch(`${API}/api/machines/${machineId}/input`, {
        method: "POST",
        headers,
        credentials: "include",
        body: JSON.stringify(payload),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        if (response.status === 401) {
          setPaired(false);
          setRemoteToken("");
          window.localStorage.removeItem("command-centre-remote-token");
        }
        throw new Error(
          response.status === 401
            ? "This device is no longer paired. Pair it once on the Windows host."
            : data?.detail || "Virtual input was rejected",
        );
      }
      setInputMessage(`Virtual ${String(payload["action"])} sent`);
    } catch (e) {
      setInputMessage(e instanceof Error ? e.message : "Virtual input failed");
    }
  };

  const clickScreen = (event: React.MouseEvent<HTMLImageElement>) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    const naturalWidth = event.currentTarget.naturalWidth || bounds.width;
    const naturalHeight = event.currentTarget.naturalHeight || bounds.height;
    void sendInput({
      action: "click",
      x: Math.round(((event.clientX - bounds.left) * naturalWidth) / bounds.width),
      y: Math.round(((event.clientY - bounds.top) * naturalHeight) / bounds.height),
      button: event.button === 2 ? "right" : "left",
    });
  };

  const sendVirtualText = async () => {
    const text = virtualText;
    if (!text) return;
    await sendInput({ action: "text", key: text });
    setVirtualText("");
  };

  useEffect(() => {
    let alive = true;
    fetch(`${API}/api/machines/${machineId}/remote-desktop`)
      .then((r) => r.json())
      .then((d) => {
        if (alive) setRemoteDesktop(d);
      })
      .catch(() => {
        if (alive)
          setRemoteDesktop({
            state: "offline",
            message: "Could not read remote desktop bridge status.",
          });
      });
    return () => {
      alive = false;
    };
  }, [machineId]);

  useEffect(() => {
    if (!running) {
      wsRef.current?.close();
      wsRef.current = null;
      setStatus("stopped");
      return;
    }
    let disposed = false;
    let retryTimer: number | undefined;
    const connect = () => {
      if (disposed) return;
      setStatus("connecting");
      setErr(null);
      const ws = new WebSocket(`${WS}/ws/machines/${machineId}/screen?quality=78&width=1920&fps=4`);
      wsRef.current = ws;
      ws.onopen = () => setStatus("live");
      ws.onmessage = (ev) => {
        try {
          const d = JSON.parse(String(ev.data));
          if (d?.type === "frame" && d.jpeg_b64) {
            setImg(`data:image/jpeg;base64,${d.jpeg_b64}`);
            setStatus("live");
          } else if (d?.type === "error") setErr(d.error || "Stream error");
        } catch {
          /* ignore malformed frames */
        }
      };
      ws.onerror = () => {
        setStatus("error");
        setErr("Screen stream connection failed; retrying…");
      };
      ws.onclose = () => {
        if (!disposed && running) retryTimer = window.setTimeout(connect, 1500);
      };
    };
    connect();
    return () => {
      disposed = true;
      if (retryTimer) window.clearTimeout(retryTimer);
      try {
        wsRef.current?.close();
      } catch {
        /* ignore */
      }
    };
  }, [machineId, running]);

  return (
    <div className="flex h-full min-h-[22rem] flex-col">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span
          className={cn(
            "font-mono text-[11px] uppercase",
            status === "live"
              ? "text-green-500"
              : status === "connecting"
                ? "text-primary"
                : "text-muted-foreground",
          )}
        >
          {status === "live" ? "● live" : status}
        </span>
        <button onClick={() => setRunning((r) => !r)} className={cn(pill, "bg-card-2")}>
          {running ? "Stop stream" : "Start stream"}
        </button>
        {remoteDesktop?.state === "interactive" && remoteDesktop.url && (
          <a
            href={remoteDesktop.url}
            target="_blank"
            rel="noreferrer"
            className={cn(pill, "bg-primary text-primary-foreground")}
          >
            Open interactive desktop
          </a>
        )}
        {err && <span className="font-mono text-[11px] text-destructive">{err}</span>}
      </div>
      <div className="mb-3 flex flex-wrap items-center gap-2 border border-border bg-card p-2">
        <span className="font-mono text-[10px] uppercase text-muted-foreground">Virtual input</span>
        {paired ? (
          <span className="flex h-9 items-center border border-green-500/40 bg-green-500/10 px-3 font-mono text-xs text-green-400">
            ● This device is paired
          </span>
        ) : (
          <input
            type="password"
            value={remoteToken}
            onChange={(event) => {
              setRemoteToken(event.target.value);
              window.localStorage.setItem("command-centre-remote-token", event.target.value);
            }}
            placeholder="Remote access token (optional)"
            className="h-9 min-w-48 flex-1 border border-border bg-background px-3 font-mono text-xs outline-none focus:border-primary"
          />
        )}
        {!paired && (
          <button
            onClick={() => void startPairing()}
            disabled={Boolean(pairing)}
            className={cn(pill, "bg-primary text-primary-foreground disabled:opacity-50")}
          >
            {pairing ? `Code ${pairing.code}` : "Pair this device"}
          </button>
        )}
        <span className="w-full font-mono text-[10px] text-muted-foreground">
          Pairing is remembered on this device. Preview clicks and the controls below are injected
          virtually on Windows; your iPad never becomes the physical input device.
        </span>
        {paired && (
          <div className="flex w-full flex-wrap gap-2">
            <input
              value={virtualText}
              onChange={(event) => setVirtualText(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  void sendVirtualText();
                }
              }}
              placeholder="Type text into the focused Windows app"
              className="h-10 min-w-56 flex-1 border border-border bg-background px-3 text-sm outline-none focus:border-primary"
            />
            <button
              onClick={() => void sendVirtualText()}
              disabled={!virtualText}
              className={cn(pill, "bg-card-2 disabled:opacity-40")}
            >
              Send text
            </button>
            <button
              onClick={() => void sendInput({ action: "key", key: "enter" })}
              className={cn(pill, "bg-card-2")}
            >
              Enter
            </button>
            <button
              onClick={() => void sendInput({ action: "hotkey", keys: ["ctrl", "l"] })}
              className={cn(pill, "bg-card-2")}
            >
              Ctrl+L
            </button>
            <button
              onClick={() => void sendInput({ action: "hotkey", keys: ["alt", "tab"] })}
              className={cn(pill, "bg-card-2")}
            >
              Alt+Tab
            </button>
          </div>
        )}
      </div>
      <div className="relative grid min-h-0 flex-1 place-items-center overflow-hidden border border-border bg-black/40">
        {img ? (
          <img
            src={img}
            alt="Live screen preview"
            onClick={clickScreen}
            onContextMenu={(event) => event.preventDefault()}
            className={cn("max-h-[70vh] w-full object-contain", paired && "cursor-crosshair")}
          />
        ) : (
          <div className="p-8 text-center font-mono text-sm text-muted-foreground">
            {status === "connecting"
              ? "Connecting to screen stream…"
              : status === "stopped"
                ? "Stream stopped."
                : "Waiting for frames…"}
          </div>
        )}
      </div>
      <div className="mt-2 space-y-1 font-mono text-[10px] text-muted-foreground">
        <div>
          Preview: high-quality JPEG frames over WebSocket, up to 4 fps. Virtual input is
          token-protected.
        </div>
        <div>
          Interactive bridge: {remoteDesktop?.state ?? "checking"}
          {remoteDesktop?.message ? ` · ${remoteDesktop.message}` : ""}
        </div>
        {inputMessage && <div className="text-primary">{inputMessage}</div>}
      </div>
    </div>
  );
}
