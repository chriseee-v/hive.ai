import { DeckButton } from "@/components/deck/deck-button";
import { useCallback, useEffect, useState } from "react";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : (import.meta.env["VITE_COMMAND_CENTRE_API"] ?? "http://127.0.0.1:8001");

type Machine = {
  id: string;
  name: string;
  host?: string;
  kind?: string;
  source?: string;
  online?: boolean;
  capabilities?: string[];
  cpu_percent?: number;
  memory_percent?: number;
  memory_used_mb?: number;
  memory_total_mb?: number;
  last_seen_at?: string;
};

type AudioState = {
  available: boolean;
  device?: string;
  volume_percent?: number;
  muted?: boolean;
  error?: string;
};

type DockerStatus = {
  docker_running: boolean;
  containers: Array<Record<string, unknown>>;
  error?: string;
};

const cell = "border border-border bg-card p-4";
const tiny = "font-mono text-[11px] tracking-widest text-muted-foreground";

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return (await response.json()) as T;
}

/** Live machine registry + Docker + per-machine audio, for the Today/control centre screen. */
export function ControlCentrePanel() {
  const [machines, setMachines] = useState<Machine[]>([]);
  const [docker, setDocker] = useState<DockerStatus | null>(null);
  const [audio, setAudio] = useState<Record<string, AudioState>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [m, d] = await Promise.all([
        json<{ machines: Machine[] }>("/api/machines"),
        json<DockerStatus>("/api/docker/status").catch(() => ({
          docker_running: false,
          containers: [],
          error: "Docker status unavailable",
        })),
      ]);
      const list = Array.isArray(m.machines) ? m.machines : [];
      setMachines(list);
      setDocker(d);
      setError(null);
      const entries = await Promise.all(
        list.map(async (machine) => {
          try {
            const state = await json<AudioState>(
              `/api/machines/${encodeURIComponent(machine.id)}/audio`,
            );
            return [machine.id, state] as const;
          } catch {
            return [machine.id, null] as const;
          }
        }),
      );
      setAudio(
        Object.fromEntries(entries.filter((entry) => entry[1] !== null)) as Record<
          string,
          AudioState
        >,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load machines");
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 10_000);
    return () => clearInterval(timer);
  }, [load]);

  const setVolume = async (machine: Machine, value: number) => {
    const id = machine.id;
    setAudio((prev) => ({
      ...prev,
      [id]: { ...(prev[id] ?? { available: true }), volume_percent: value },
    }));
    setBusy(id);
    try {
      await json(`/api/machines/${encodeURIComponent(id)}/audio`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ volume: value }),
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not change volume");
    } finally {
      setBusy(null);
    }
  };

  const toggleMute = async (machine: Machine) => {
    const id = machine.id;
    const current = audio[id];
    if (!current) return;
    setAudio((prev) => ({
      ...prev,
      [id]: { ...current, muted: !current.muted },
    }));
    setBusy(id);
    try {
      await json(`/api/machines/${encodeURIComponent(id)}/audio`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ muted: !current.muted }),
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not change mute");
    } finally {
      setBusy(null);
    }
  };

  const containers = docker?.containers ?? [];
  const running = containers.filter((c) => {
    const state = String(c["state"] ?? c["status"] ?? "").toLowerCase();
    return state.includes("up") || state === "running";
  }).length;

  return (
    <section className="grid gap-4 lg:grid-cols-2">
      <div className={cell}>
        <div className="mb-3 flex items-center">
          <span className={tiny}>CONNECTED MACHINES · {machines.length}</span>
          <DeckButton
            type="button"
            onClick={() => void load()}
            className="ml-auto h-9 border border-border px-3 font-mono text-[11px] uppercase text-muted-foreground active:bg-foreground active:text-background"
          >
            Refresh
          </DeckButton>
        </div>
        {error && <p className="mb-3 font-mono text-[11px] text-destructive">{error}</p>}
        {machines.length === 0 && (
          <p className="font-mono text-xs text-muted-foreground">No machines connected.</p>
        )}
        <div className="space-y-3">
          {machines.map((machine) => {
            const a = audio[machine.id];
            return (
              <div key={machine.id} className="border border-border bg-background p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`h-2 w-2 rounded-full ${machine.online ? "bg-success" : "bg-muted-foreground"}`}
                  />
                  <span className="font-semibold">{machine.name}</span>
                  <span className="ml-auto font-mono text-[10px] uppercase text-muted-foreground">
                    {machine.source ?? machine.kind ?? "machine"}
                  </span>
                </div>
                {(machine.cpu_percent !== undefined || machine.memory_percent !== undefined) && (
                  <div className="mt-2 font-mono text-[11px] text-muted-foreground">
                    {machine.cpu_percent !== undefined && `CPU ${Math.round(machine.cpu_percent)}%`}
                    {machine.cpu_percent !== undefined && machine.memory_percent !== undefined && " · "}
                    {machine.memory_percent !== undefined && `MEM ${Math.round(machine.memory_percent)}%`}
                  </div>
                )}
                {a?.available ? (
                  <div className="mt-3 flex items-center gap-3">
                    <span className="w-10 font-mono text-[11px] text-muted-foreground">AUDIO</span>
                    <input
                      aria-label={`Volume for ${machine.name}`}
                      type="range"
                      min={0}
                      max={100}
                      value={Math.round(a.volume_percent ?? 0)}
                      disabled={busy === machine.id}
                      onChange={(event) => void setVolume(machine, Number(event.target.value))}
                      className="h-2 flex-1 accent-primary transition-[filter] duration-150"
                    />
                    <span className="w-8 text-right font-mono text-[11px]">
                      {Math.round(a.volume_percent ?? 0)}
                    </span>
                    <DeckButton
                      type="button"
                      onClick={() => void toggleMute(machine)}
                      className="h-9 border border-border px-3 font-mono text-[11px] uppercase"
                    >
                      {a.muted ? "Unmute" : "Mute"}
                    </DeckButton>
                  </div>
                ) : (
                  <p className="mt-2 font-mono text-[10px] text-muted-foreground">
                    {a?.error ?? "Audio control not available on this machine"}
                  </p>
                )}
              </div>
            );
          })}
        </div>
      </div>

      <div className={cell}>
        <div className="mb-3 flex items-center">
          <span className={tiny}>
            DOCKER CONTAINERS · {running}/{containers.length} UP
          </span>
        </div>
        {docker && !docker.docker_running && (
          <p className="font-mono text-[11px] text-foreground">{docker.error ?? "Docker is not running"}</p>
        )}
        {containers.length === 0 && docker?.docker_running && (
          <p className="font-mono text-xs text-muted-foreground">No containers on this system.</p>
        )}
        <div className="mt-3 space-y-2">
          {containers.map((container) => {
            const name = String(container["name"] ?? container["Names"] ?? container["id"] ?? "container");
            const status = String(container["state"] ?? container["Status"] ?? container["status"] ?? "unknown");
            const image = String(container["image"] ?? container["Image"] ?? "");
            const online = status.toLowerCase().includes("up") || status.toLowerCase() === "running";
            return (
              <div key={name} className="flex items-center gap-3 border border-border bg-background p-3">
                <span className={`h-2 w-2 rounded-full ${online ? "bg-success" : "bg-muted-foreground"}`} />
                <div className="min-w-0 flex-1">
                  <div className="truncate font-mono text-xs">{name}</div>
                  {image && <div className="truncate font-mono text-[10px] text-muted-foreground">{image}</div>}
                </div>
                <span className="font-mono text-[10px] uppercase text-muted-foreground">{status}</span>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
