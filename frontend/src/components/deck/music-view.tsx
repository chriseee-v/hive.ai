import { DeckButton } from "@/components/deck/deck-button";
import { Slider } from "@/components/ui/slider";
import { Volume2, Speaker as SpeakerIcon, Music2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { cn } from "@/lib/utils";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : (import.meta.env["VITE_COMMAND_CENTRE_API"] ?? "http://127.0.0.1:8001");

type Track = { id: string; url?: string; title?: string; duration?: number };
type Speaker = {
  id: string;
  name: string;
  connected?: boolean;
  on?: boolean;
  level?: number;
  trim?: number;
  host?: string;
  os?: string;
  ip?: string;
  version?: string;
};
type MusicState = {
  available: boolean;
  error?: string;
  snapweb?: string;
  server_addr?: string;
  status?: string;
  current?: (Track & { pos?: number }) | undefined;
  queue?: Track[];
  master?: number;
  has_prev?: boolean;
  server?: { ok?: boolean; version?: string };
  speakers?: Speaker[];
};
type DeviceStatus = {
  installed: boolean;
  devices: { id: string; name: string }[];
  device: string;
  running: boolean;
  stream_port: number;
};

const fmt = (seconds?: number) => {
  if (seconds == null || !Number.isFinite(seconds)) return "";
  const value = Math.max(0, Math.round(seconds));
  const h = Math.floor(value / 3600);
  const m = Math.floor((value % 3600) / 60);
  const s = String(value % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
};

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  const data = (await response.json().catch(() => ({}))) as { detail?: string; error?: string };
  if (!response.ok)
    throw new Error(data?.detail || data?.error || `Request failed (${response.status})`);
  return data as T;
}

const post = (body: unknown) =>
  call("/api/music", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

/** Optimistic local update: buttons flip on click, the next poll reconciles. */
function optimistic(prev: MusicState, op: Record<string, unknown>): MusicState {
  const next: MusicState = { ...prev };
  switch (op["op"]) {
    case "play":
      return { ...next, status: "playing" };
    case "pause":
      return { ...next, status: "paused" };
    case "stop":
      return { ...next, status: "stopped", current: undefined };
    case "next":
    case "prev":
    case "jump":
    case "seek":
      return { ...next, status: "loading" };
    case "move": {
      const rows = [...(next.queue ?? [])];
      const from = rows.findIndex((track) => track.id === op["id"]);
      const to = Math.max(0, Math.min(rows.length - 1, Number(op["to"])));
      if (from >= 0 && to !== from) {
        const moved = rows[from];
        if (moved) {
          rows.splice(from, 1);
          rows.splice(to, 0, moved);
        }
      }
      return { ...next, queue: rows };
    }
    case "master":
      return { ...next, master: Number(op["value"]) };
    case "level":
      return {
        ...next,
        speakers: (next.speakers ?? []).map((s) =>
          s.id === op["id"] ? { ...s, level: Number(op["value"]) } : s,
        ),
      };
    case "on":
      return {
        ...next,
        speakers: (next.speakers ?? []).map((s) =>
          s.id === op["id"] ? { ...s, on: Boolean(op["value"]) } : s,
        ),
      };
    default:
      return next;
  }
}

export function MusicView() {
  const [state, setState] = useState<MusicState | null>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [seek, setSeek] = useState<number | null>(null);
  // Interpolate the playhead between server polls so the bar glides instead of
  // jumping every 600ms. The server position re-syncs it on each poll.
  const [smoothPos, setSmoothPos] = useState<number | null>(null);
  const [deviceInfo, setDeviceInfo] = useState<DeviceStatus | null>(null);
  const [target, setTarget] = useState(() =>
    typeof window === "undefined" ? "all" : (window.localStorage.getItem("hivedeck.musicTarget") || "all"));
  const [searchText, setSearchText] = useState("");
  const [results, setResults] = useState<Track[]>([]);
  const [searching, setSearching] = useState(false);

  const loadDevices = useCallback(async () => {
    try {
      setDeviceInfo(await call<DeviceStatus>("/api/music/devices"));
    } catch {
      // device choice is optional when the snapclient is not installed
    }
  }, []);

  const load = useCallback(async () => {
    try {
      const data = await call<MusicState>("/api/music");
      setState(data);
      setSmoothPos(data.current?.pos ?? null);
      if (data.available) setMessage(null);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not read the music player");
    }
  }, []);

  useEffect(() => {
    void load();
    void loadDevices();
    const timer = setInterval(() => void load(), 600);
    return () => clearInterval(timer);
  }, [load, loadDevices]);

  const chooseTarget = async (value: string) => {
    setTarget(value);
    window.localStorage.setItem("hivedeck.musicTarget", value);
    const list = state?.speakers ?? [];
    if (!list.length) return;
    try {
      for (const speaker of list) {
        await post({ op: "on", id: speaker.id, value: value === "all" || speaker.id === value });
      }
      await load();
      const label = value === "all"
        ? "all devices"
        : (list.find((speaker) => speaker.id === value)?.name ?? value);
      setMessage(`Playing on ${label}.`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not change playback target.");
    }
  };

  useEffect(() => {
    if (state?.status !== "playing" || seek !== null) return;
    const duration = Math.max(0, Math.round(state.current?.duration ?? 0));
    const timer = setInterval(() => {
      setSmoothPos((pos) => {
        if (pos == null) return pos;
        const next = Math.min(duration || Number.MAX_SAFE_INTEGER, pos + 0.2);
        return next;
      });
    }, 200);
    return () => clearInterval(timer);
  }, [state?.status, state?.current?.duration, seek]);

  const act = async (body: Record<string, unknown>, note?: string) => {
    setState((prev) => (prev ? optimistic(prev, body) : prev));
    setBusy(true);
    try {
      await post(body);
      if (note) setMessage(note);
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "That action failed");
    } finally {
      setBusy(false);
    }
  };

  const runSearch = async () => {
    const term = searchText.trim();
    if (!term) return;
    setSearching(true);
    try {
      const data = await call<{ results: Track[] }>(
        `/api/music/search?q=${encodeURIComponent(term)}`,
      );
      setResults(Array.isArray(data.results) ? data.results : []);
      if (!data.results?.length) setMessage(`No results for “${term}”`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Search failed");
    } finally {
      setSearching(false);
    }
  };

  const chooseDevice = async (id: string) => {
    setDeviceInfo((prev) => (prev ? { ...prev, device: id } : prev));
    setMessage("Switching the PC's audio output…");
    try {
      const result = await call<{ name?: string }>("/api/music/device", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ device: id }),
      });
      setMessage(`Playing this PC's sound on ${result.name ?? id}`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not switch the output");
    } finally {
      await loadDevices();
    }
  };

  const add = (now: boolean) => {
    const link = url.trim();
    if (!link) return;
    setUrl("");
    void act({ op: "add", url: link, now }, now ? "Playing that link now" : "Added to the queue");
  };

  // A range input fires onChange continuously while dragging. Sending a `seek`
  // each time restarts ffmpeg and looks like the player is doing nothing, so
  // hold the value locally and commit only when the drag/key press ends.
  const current = state?.current;
  const queue = state?.queue ?? [];
  const speakers = state?.speakers ?? [];

  return (
    <section className="grid min-h-0 flex-1 gap-4 overflow-y-auto @5xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
      <div className="flex min-w-0 flex-col gap-4">
        {!state?.available && (
          <div className="border border-foreground/40 bg-secondary/10 p-4 text-sm text-foreground">
            {state?.error ?? "The music player is not set up yet."}
            <div className="mt-1 font-mono text-[10px] text-foreground/80">
              Run the stack with: docker compose -f deploy/music/docker-compose.yml up -d --build
            </div>
          </div>
        )}

        {state?.available && !speakers.some((speaker) => speaker.connected) && (
          <div className="border border-foreground/40 bg-secondary/10 p-4 text-sm text-foreground">
            No speaker is connected. Sound comes from the Windows snapclient (this-pc), not this browser — start the Windows agent to hear playback.
          </div>
        )}

        <div className="border border-border bg-card p-4">
          <div className="flex items-center gap-2 font-mono text-[11px] text-muted-foreground">
            <Music2 className="h-4 w-4" />
            {state?.server?.ok ? `SNAPSERVER ${state.server.version ?? ""}`.trim() : "NOW PLAYING"}
          </div>
          <div className="mt-2 min-h-6 truncate text-lg font-semibold">
            {current?.title ?? "Nothing playing"}
          </div>
          <div className="mt-2 flex items-center gap-3 font-mono text-xs text-muted-foreground">
            <span className="w-12">{fmt(smoothPos ?? current?.pos)}</span>
            <Slider
              aria-label="Position in the song"
              min={0}
              max={Math.max(1, Math.round(current?.duration ?? 0))}
              value={[seek ?? Math.round(smoothPos ?? current?.pos ?? 0)]}
              disabled={!current}
              onValueChange={(values) => setSeek(values[0] ?? null)}
              onValueCommit={(values) => { const value = values[0]; setSeek(null); if (value !== undefined && current && Math.abs(value - Math.round(current.pos ?? 0)) >= 1) void act({ op: "seek", pos: value }); }}
              className="min-w-0 flex-1"
            />
            <span className="w-12 text-right">{fmt(current?.duration)}</span>
          </div>
          {state?.status === "loading" && (
            <div className="mt-1 font-mono text-[10px] text-muted-foreground">
              Resolving the link — play starts as soon as the stream is ready.
            </div>
          )}
          {state?.error && <p className="mt-2 text-xs text-destructive">{state.error}</p>}
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <DeckButton
              type="button"
              disabled={busy || !state?.has_prev}
              onClick={() => void act({ op: "prev" })}
              className="h-11 rounded-full border border-border px-4 font-mono text-[11px] uppercase disabled:opacity-40"
            >
              Previous
            </DeckButton>
            <DeckButton
              type="button"
              disabled={busy || !state?.available || state?.status === "loading" || (!current && !queue.length)}
              title={state?.status === "loading" ? "The link is still being resolved" : !current && !queue.length ? "Add a song first" : undefined}
              onClick={() => void act({ op: state?.status === "playing" ? "pause" : "play" })}
              className="h-11 rounded-full bg-foreground px-5 font-mono text-[11px] uppercase text-background disabled:opacity-40"
            >
              {state?.status === "loading"
                ? "Loading…"
                : state?.status === "playing"
                  ? "Pause"
                  : "Play"}
            </DeckButton>
            <DeckButton
              type="button"
              disabled={busy || !state?.available}
              onClick={() => void act({ op: "next" })}
              className="h-11 rounded-full border border-border px-4 font-mono text-[11px] uppercase disabled:opacity-40"
            >
              Next
            </DeckButton>
            <DeckButton
              type="button"
              disabled={busy || !state?.available}
              onClick={() => void act({ op: "stop" })}
              className="h-11 rounded-full border border-border px-4 font-mono text-[11px] uppercase disabled:opacity-40"
            >
              Stop
            </DeckButton>
            <span className="ml-auto font-mono text-xs text-muted-foreground">
              {state?.status ?? "—"}
            </span>
          </div>

          <form
            className="mt-4 flex flex-wrap gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              add(true);
            }}
          >
            <input
              value={url}
              onChange={(event) => setUrl(event.target.value)}
              placeholder="YouTube link or song name"
              inputMode="text"
              className="h-11 min-w-0 flex-1 border border-border bg-background px-3 text-sm outline-none focus:border-primary"
            />
            <DeckButton
              type="submit"
              disabled={busy || !url.trim()}
              className="h-11 rounded-full bg-primary px-4 font-mono text-[11px] uppercase text-primary-foreground disabled:opacity-40"
            >
              Play now
            </DeckButton>
            <DeckButton
              type="button"
              disabled={busy || !url.trim()}
              onClick={() => add(false)}
              className="h-11 rounded-full border border-border px-4 font-mono text-[11px] uppercase disabled:opacity-40"
            >
              Add to queue
            </DeckButton>
          </form>
          {message && <div className="mt-2 font-mono text-xs text-muted-foreground">{message}</div>}

          <form
            className="mt-4 flex flex-wrap gap-2 border-t border-border pt-4"
            onSubmit={(event) => {
              event.preventDefault();
              void runSearch();
            }}
          >
            <input
              value={searchText}
              onChange={(event) => setSearchText(event.target.value)}
              placeholder="Search a song name"
              className="h-11 min-w-0 flex-1 border border-border bg-background px-3 text-sm outline-none focus:border-primary"
            />
            <DeckButton
              type="submit"
              disabled={searching || !searchText.trim()}
              className="h-11 rounded-full border border-primary/50 px-5 font-mono text-[11px] uppercase text-primary disabled:opacity-40"
            >
              {searching ? "Searching…" : "Search"}
            </DeckButton>
          </form>
          {results.length > 0 && (
            <div className="mt-2 max-h-56 space-y-1 overflow-y-auto">
              {results.map((track) => (
                <div
                  key={track.id}
                  className="flex items-center gap-2 border border-border bg-background p-2"
                >
                  <span className="min-w-0 flex-1 truncate text-xs" title={track.url}>
                    {track.title}
                  </span>
                  <DeckButton
                    type="button"
                    onClick={() =>
                      void act({ op: "add", url: track.url, now: true }, `Playing ${track.title}`)
                    }
                    className="shrink-0 font-mono text-[10px] uppercase text-primary"
                  >
                    Play
                  </DeckButton>
                  <DeckButton
                    type="button"
                    onClick={() =>
                      void act({ op: "add", url: track.url, now: false }, `Queued ${track.title}`)
                    }
                    className="shrink-0 font-mono text-[10px] uppercase text-muted-foreground"
                  >
                    Queue
                  </DeckButton>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="border border-border bg-card p-4">
          <div className="flex items-center justify-between">
            <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
              QUEUE · {queue.length}
            </div>
            <DeckButton
              type="button"
              disabled={busy || !queue.length}
              onClick={() => void act({ op: "clear" }, "Queue cleared")}
              className="font-mono text-[10px] uppercase text-muted-foreground disabled:opacity-40"
            >
              Clear
            </DeckButton>
          </div>
          <div className="mt-2 max-h-72 space-y-1 overflow-y-auto">
            {queue.map((track, index) => (
              <div
                key={track.id}
                className="flex items-center gap-2 border border-border bg-background p-2"
              >
                <span className="w-6 shrink-0 font-mono text-[10px] text-muted-foreground">
                  {index + 1}
                </span>
                <DeckButton
                  type="button"
                  onClick={() => void act({ op: "jump", id: track.id })}
                  className="min-w-0 flex-1 truncate text-left text-sm"
                  title={track.title}
                >
                  {track.title || track.url || "Untitled"}
                </DeckButton>
                <DeckButton
                  type="button"
                  disabled={busy || index === 0}
                  onClick={() => void act({ op: "move", id: track.id, to: index - 1 })}
                  className="shrink-0 font-mono text-[11px] text-muted-foreground hover:text-primary disabled:opacity-30"
                  aria-label={`Move ${track.title || "track"} up`}
                >
                  ↑
                </DeckButton>
                <DeckButton
                  type="button"
                  disabled={busy || index === queue.length - 1}
                  onClick={() => void act({ op: "move", id: track.id, to: index + 1 })}
                  className="shrink-0 font-mono text-[11px] text-muted-foreground hover:text-primary disabled:opacity-30"
                  aria-label={`Move ${track.title || "track"} down`}
                >
                  ↓
                </DeckButton>
                <DeckButton
                  type="button"
                  onClick={() => void act({ op: "remove", id: track.id })}
                  className="shrink-0 font-mono text-[10px] uppercase text-muted-foreground hover:text-destructive"
                  aria-label={`Remove ${track.title || "track"}`}
                >
                  Remove
                </DeckButton>
              </div>
            ))}
            {!queue.length && (
              <div className="p-3 text-sm text-muted-foreground">
                The queue is empty. Paste a link above.
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="flex min-w-0 flex-col gap-4">
        <div className="border border-border bg-card p-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-mono text-[11px] text-muted-foreground">
              <Volume2 className="h-4 w-4" />MASTER VOLUME
            </div>
            <span className="font-mono text-sm">{state?.master ?? 0}%</span>
          </div>
          <Slider
            aria-label="Master volume"
            min={0}
            max={100}
            value={[state?.master ?? 0]}
            disabled={!state?.available}
            onValueChange={(values) => setState((previous) => previous ? { ...previous, master: values[0] ?? 0 } : previous)}
            onValueCommit={(values) => void act({ op: "master", value: values[0] ?? 0 })}
            className="mt-3 w-full"
          />
          {state?.snapweb && (
            <a
              href={state.snapweb}
              target="_blank"
              rel="noreferrer"
              className="mt-3 block border border-primary/40 p-2 text-center font-mono text-[10px] uppercase text-primary"
            >
              Open the browser player
            </a>
          )}
          <div className="mt-2 font-mono text-[10px] text-muted-foreground">
            {state?.server_addr
              ? `Snapclients join at tcp://${state.server_addr}:1704`
              : "The snapcast stream is on this host's port 1704."}
          </div>

          {deviceInfo?.installed && (
            <div className="mt-3 border-t border-border pt-3">
              <label
                htmlFor="music-output"
                className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground"
              >
                Play this PC&apos;s sound on
              </label>
              <select
                id="music-output"
                value={deviceInfo.device || "default"}
                onChange={(event) => void chooseDevice(event.target.value)}
                className="mt-2 h-10 w-full border border-border bg-background px-2 text-sm outline-none focus:border-primary"
              >
                {deviceInfo.devices.map((device) => (
                  <option key={device.id} value={device.id}>
                    {device.name}
                  </option>
                ))}
                {!deviceInfo.devices.length && <option value="default">default</option>}
              </select>
              <div className="mt-1 font-mono text-[9px] text-muted-foreground">
                {deviceInfo.running
                  ? "The Windows snapclient is joined."
                  : "The snapclient is restarting…"}
              </div>
            </div>
          )}
        </div>

        <div className="border border-border bg-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-mono text-[11px] text-muted-foreground">
              <SpeakerIcon className="h-4 w-4" />PLAYBACK TARGET · {speakers.length} device(s)
            </div>
            <select
              aria-label="Playback target"
              value={target}
              onChange={(event) => void chooseTarget(event.target.value)}
              className="h-9 border border-border bg-background px-2 text-xs outline-none focus:border-primary"
            >
              <option value="all">All connected devices</option>
              {speakers.map((speaker) => (
                <option key={speaker.id} value={speaker.id}>
                  {speaker.name}{speaker.connected ? "" : " (away)"}
                </option>
              ))}
            </select>
          </div>
          <div className="mt-2 space-y-2">
            {speakers.map((speaker) => (
              <div key={speaker.id} className="border border-border bg-background p-3">
                <div className="flex items-center gap-2">
                  <span
                    className={cn(
                      "h-2 w-2 shrink-0 rounded-full",
                      speaker.connected ? "bg-success" : "bg-muted-foreground",
                    )}
                  />
                  <span className="min-w-0 flex-1 truncate text-sm font-medium">
                    {speaker.name}
                  </span>
                  <DeckButton
                    type="button"
                    disabled={busy}
                    onClick={() => void act({ op: "on", id: speaker.id, value: !speaker.on })}
                    className={cn(
                      "h-8 rounded-full border px-3 font-mono text-[10px] uppercase",
                      speaker.on
                        ? "border-primary text-primary"
                        : "border-border text-muted-foreground",
                    )}
                  >
                    {speaker.on ? "On" : "Off"}
                  </DeckButton>
                </div>
                <div className="mt-1 font-mono text-[10px] text-muted-foreground">
                  {[speaker.host, speaker.os, speaker.connected ? "connected" : "away"]
                    .filter(Boolean)
                    .join(" · ")}
                </div>
                <div className="mt-2 flex items-center gap-2">
                  <Slider
                    aria-label={`Volume for ${speaker.name}`}
                    min={0}
                    max={100}
                    value={[speaker.level ?? 0]}
                    disabled={busy}
                    onValueChange={(values) => setState((previous) => previous ? optimistic(previous, { op: "level", id: speaker.id, value: values[0] ?? 0 }) : previous)}
                    onValueCommit={(values) => void act({ op: "level", id: speaker.id, value: values[0] ?? 0 })}
                    className="min-w-0 flex-1"
                  />
                  <span className="w-10 text-right font-mono text-[10px] text-muted-foreground">
                    {speaker.level ?? 0}%
                  </span>
                </div>
              </div>
            ))}
            {!speakers.length && (
              <div className="p-3 text-sm text-muted-foreground">
                No snapclients have joined yet. Point one at this host's port 1704.
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
