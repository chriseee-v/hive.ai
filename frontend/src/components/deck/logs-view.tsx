import { useCallback, useEffect, useMemo, useState } from "react";
import { Activity, AlertTriangle, CheckCircle2, Clock3, Radio, Search } from "lucide-react";
import { commandCentreApi } from "@/lib/command-centre-api";
import { cn } from "@/lib/utils";

const API = commandCentreApi();

type Task = {
  id: string;
  prompt: string;
  agent_id: string;
  status: string;
  mode?: string | null;
  plan?: string[];
  result?: string | null;
  error?: string | null;
  created_at: string;
  updated_at: string;
};

type TaskEvent = {
  id?: string;
  sequence?: number;
  type: string;
  task_id?: string;
  payload?: Record<string, unknown>;
  created_at?: string;
};

type T3Run = {
  run_id: string;
  provider: string;
  status: string;
  requested_at: string;
  completed_at?: string | null;
};

type AuditEvent = {
  id: string;
  sequence?: number;
  type: string;
  task_id: string;
  payload?: Record<string, unknown>;
  created_at: string;
};

type Row = {
  id: string;
  kind: "task" | "t3";
  label: string;
  sub: string;
  status: string;
  start: number;
  end: number;
  taskId?: string;
};

const STATUS_STYLE: Record<string, string> = {
  completed: "bg-emerald-500/80 border-emerald-400",
  failed: "bg-destructive/80 border-destructive",
  cancelled: "bg-destructive/60 border-destructive",
  running: "bg-sky-500/80 border-sky-400",
  routing: "bg-amber-500/80 border-amber-400",
  queued: "bg-amber-500/60 border-amber-400",
  awaiting_approval: "bg-violet-500/80 border-violet-400",
};

const statusStyle = (status: string) =>
  STATUS_STYLE[status.toLowerCase()] ?? "bg-muted-foreground/60 border-border";

const time = (value?: string) => {
  const t = value ? new Date(value).getTime() : NaN;
  return Number.isFinite(t) ? t : Date.now();
};

const short = (value: string, max = 72) =>
  value.length > max ? `${value.slice(0, max)}…` : value;

async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API}${path}`, { credentials: "include", ...init });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((data as { detail?: string })?.detail || `Request failed (${res.status})`);
  return data as T;
}

export function LogsView() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [events, setEvents] = useState<TaskEvent[]>([]);
  const [agents, setAgents] = useState<{ id: string; name: string }[]>([]);
  const [runs, setRuns] = useState<T3Run[]>([]);
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [auditMessage, setAuditMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [agent, setAgent] = useState("all");
  const [status, setStatus] = useState("all");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [live, setLive] = useState(true);

  const load = useCallback(async () => {
    try {
      // Clerk session token is attached by AuthenticatedFetch (same-origin /api).
      const headers: Record<string, string> = {};
      const [taskRows, agentRows, t3] = await Promise.all([
        getJson<Task[]>("/api/tasks"),
        getJson<{ id: string; name: string }[]>("/api/agents"),
        getJson<{ runs?: T3Run[] }>("/api/t3/telemetry", { headers }),
      ]);
      setTasks(Array.isArray(taskRows) ? taskRows : []);
      setAgents(Array.isArray(agentRows) ? agentRows : []);
      setRuns(t3?.runs ?? []);
      setError(null);

      // The persisted host feed is token-gated; its failure must never hide
      // the task timeline and T3 telemetry.
      try {
        const auditRows = await getJson<{ events?: AuditEvent[] }>("/api/audit?limit=200", { headers });
        setAudit(auditRows?.events ?? []);
        setAuditMessage(null);
      } catch (e) {
        setAudit([]);
        setAuditMessage(e instanceof Error ? e.message : "Host event feed unavailable");
      }

      const recent = [...(Array.isArray(taskRows) ? taskRows : [])]
        .sort((a, b) => time(b.updated_at) - time(a.updated_at))
        .slice(0, 10);
      const groups = await Promise.all(recent.map(async (task) => {
        try {
          const data = await getJson<{ events?: TaskEvent[] }>(
            `/api/tasks/${encodeURIComponent(task.id)}/events`, { headers },
          );
          return data.events ?? [];
        } catch {
          return [];
        }
      }));
      const merged = new Map<string, TaskEvent>();
      groups.flat().forEach((event) => {
        const key = `${event.task_id}:${event.sequence ?? 0}:${event.type}`;
        merged.set(key, event);
      });
      setEvents([...merged.values()].slice(-1500));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load observability data");
    }
  }, []);

  useEffect(() => {
    void load();
    if (!live) return;
    const id = window.setInterval(() => void load(), 2500);
    return () => window.clearInterval(id);
  }, [load, live]);

  const rows = useMemo<Row[]>(() => {
    const out: Row[] = tasks.map((task) => {
      const agentName = agents.find((a) => a.id === task.agent_id)?.name ?? task.agent_id;
      return {
        id: task.id,
        kind: "task",
        label: agentName,
        sub: short(task.prompt),
        status: task.status,
        start: time(task.created_at),
        end: Math.max(time(task.updated_at), time(task.created_at) + 1000),
        taskId: task.id,
      };
    });
    runs.forEach((run) => out.push({
      id: run.run_id,
      kind: "t3",
      label: `T3/${run.provider}`,
      sub: short(run.run_id, 60),
      status: run.status,
      start: time(run.requested_at),
      end: Math.max(time(run.completed_at), time(run.requested_at) + 1000),
    }));
    return out.sort((a, b) => b.start - a.start).slice(0, 40);
  }, [tasks, agents, runs]);

  const filtered = rows.filter((row) => {
    if (agent !== "all" && row.kind === "task" && tasks.find((t) => t.id === row.id)?.agent_id !== agent) return false;
    if (status !== "all" && row.status !== status) return false;
    if (query && !`${row.label} ${row.sub} ${row.status}`.toLowerCase().includes(query.toLowerCase())) return false;
    return true;
  });

  const bounds = useMemo(() => {
    const values = [
      ...filtered.map((row) => row.start),
      ...filtered.map((row) => row.end),
      ...events.map((event) => time(event.created_at)),
    ];
    if (!values.length) return { min: Date.now() - 3_600_000, max: Date.now() };
    const min = Math.min(...values);
    const max = Math.max(...values, min + 60_000);
    return { min, max };
  }, [filtered, events]);

  const span = Math.max(1, bounds.max - bounds.min);
  const pct = (t: number) => Math.max(0, Math.min(100, ((t - bounds.min) / span) * 100));
  const ticks = Array.from({ length: 6 }, (_, i) => bounds.min + (span * i) / 5);

  const kpis = [
    { label: "Tasks", value: tasks.length, icon: Activity },
    { label: "Running", value: tasks.filter((t) => t.status === "running").length, icon: Radio },
    { label: "Completed", value: tasks.filter((t) => t.status === "completed").length, icon: CheckCircle2 },
    { label: "Failed", value: tasks.filter((t) => t.status === "failed").length, icon: AlertTriangle },
    { label: "Events", value: events.length, icon: Clock3 },
  ];

  const selectedTask = tasks.find((t) => t.id === selected);
  const selectedEvents = events
    .filter((event) => event.task_id === selected)
    .sort((a, b) => time(a.created_at) - time(b.created_at));
  const visibleAudit = audit.filter((event) =>
    !query || `${event.type} ${event.task_id} ${JSON.stringify(event.payload ?? {})}`.toLowerCase().includes(query.toLowerCase()),
  ).slice(0, 80);

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-3 overflow-hidden p-4">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {kpis.map(({ label, value, icon: Icon }) => (
          <div key={label} className="flex items-center gap-3 border border-border bg-card px-3 py-2">
            <Icon className="h-4 w-4 shrink-0 text-muted-foreground" />
            <div className="min-w-0">
              <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">{label}</div>
              <div className="truncate text-lg font-semibold">{value}</div>
            </div>
          </div>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-2 border border-border bg-card px-3 py-2">
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <Search className="h-4 w-4 shrink-0 text-muted-foreground" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter runs, agents, events…"
            className="min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
          />
        </div>
        <select value={agent} onChange={(e) => setAgent(e.target.value)} className="border border-border bg-background px-2 py-1 font-mono text-[11px]">
          <option value="all">all agents</option>
          {agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="border border-border bg-background px-2 py-1 font-mono text-[11px]">
          <option value="all">all statuses</option>
          {["running", "routing", "queued", "awaiting_approval", "completed", "failed"].map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <button
          onClick={() => setLive((v) => !v)}
          className={cn("border px-2 py-1 font-mono text-[11px]", live ? "border-emerald-500/40 text-emerald-400" : "border-border text-muted-foreground")}
        >
          {live ? "● LIVE" : "○ PAUSED"}
        </button>
      </div>
      {error && <div className="border border-destructive/40 bg-destructive/5 px-3 py-2 text-xs text-destructive">{error}</div>}

      <div className="grid min-h-0 flex-1 gap-3 @5xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="flex min-h-0 flex-col overflow-hidden border border-border bg-card">
          <div className="flex items-center justify-between border-b border-border px-3 py-2">
            <span className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Execution timeline</span>
            <span className="font-mono text-[10px] text-muted-foreground">{filtered.length} runs · {events.length} events</span>
          </div>
          <div className="flex border-b border-border px-3 py-1 pl-44 font-mono text-[9px] text-muted-foreground">
            {ticks.map((tick, i) => <span key={i} className="flex-1 text-center">{new Date(tick).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>)}
          </div>
          <div className="min-h-0 flex-1 overflow-auto">
            {filtered.length === 0 && <p className="p-6 text-sm text-muted-foreground">No runs match this filter.</p>}
            {filtered.map((row) => {
              const left = pct(row.start);
              const width = Math.max(1.2, pct(row.end) - left);
              const markers = events.filter((event) => event.task_id === row.id).slice(0, 30);
              const task = tasks.find((t) => t.id === row.id);
              return (
                <button
                  key={row.id}
                  onClick={() => row.taskId && setSelected(row.taskId)}
                  className={cn("flex w-full items-center gap-2 border-b border-border/60 px-3 py-2 text-left hover:bg-muted/40", selected === row.id && "bg-muted/50")}
                >
                  <div className="w-40 shrink-0">
                    <div className="truncate text-xs font-semibold">{row.label}</div>
                    <div className="truncate font-mono text-[10px] text-muted-foreground">{row.sub}</div>
                  </div>
                  <div className="relative h-7 flex-1 border border-border/60 bg-background/60">
                    <div
                      className={cn("absolute inset-y-1 flex items-center rounded-sm border px-1", statusStyle(row.status))}
                      style={{ left: `${left}%`, width: `${width}%` }}
                      title={`${row.status} · ${Math.round((row.end - row.start) / 1000)}s`}
                    >
                      <span className="truncate font-mono text-[9px] text-background mix-blend-luminosity">{row.status}</span>
                    </div>
                    {markers.map((event, i) => (
                      <span
                        key={event.id ?? i}
                        className={cn("absolute top-0 h-2 w-0.5", /failed|error|cancelled/.test(event.type) ? "bg-destructive" : "bg-foreground/60")}
                        style={{ left: `${pct(time(event.created_at))}%` }}
                        title={`${event.type} · ${new Date(time(event.created_at)).toLocaleTimeString()}`}
                      />
                    ))}
                  </div>
                  <span className="w-14 shrink-0 text-right font-mono text-[10px] text-muted-foreground">
                    {Math.round((row.end - row.start) / 1000)}s
                  </span>
                  {task?.plan?.length ? <span className="w-12 shrink-0 font-mono text-[10px] text-muted-foreground">{task.plan.length} steps</span> : null}
                </button>
              );
            })}
          </div>
        </div>

        <aside className="flex min-h-0 flex-col overflow-hidden border border-border bg-card">
          <div className="border-b border-border px-3 py-2">
            <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Run detail</div>
            <div className="mt-1 truncate text-sm font-semibold">{selectedTask ? short(selectedTask.prompt, 90) : "Select a run"}</div>
          </div>
          <div className="min-h-0 flex-1 overflow-auto p-3">
            {!selectedTask && <p className="text-xs text-muted-foreground">Click a timeline bar to inspect its status, plan and event stream.</p>}
            {selectedTask && (
              <div className="space-y-3">
                <div className="flex flex-wrap gap-2 font-mono text-[10px]">
                  <span className={cn("border px-2 py-0.5", statusStyle(selectedTask.status))}>{selectedTask.status}</span>
                  <span className="text-muted-foreground">{new Date(selectedTask.created_at).toLocaleString()}</span>
                  <span className="text-muted-foreground">agent: {selectedTask.agent_id}</span>
                </div>
                {!!selectedTask.plan?.length && (
                  <div>
                    <div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Plan</div>
                    <ol className="space-y-1 text-xs">
                      {selectedTask.plan.map((step, i) => <li key={i} className="flex gap-2"><span className="font-mono text-primary">{String(i + 1).padStart(2, "0")}</span><span>{step}</span></li>)}
                    </ol>
                  </div>
                )}
                <div>
                  <div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Events · {selectedEvents.length}</div>
                  <div className="space-y-1">
                    {selectedEvents.map((event, i) => {
                      const value = (event.payload?.text ?? event.payload?.error ?? event.payload?.result) as unknown;
                      return (
                        <details key={event.id ?? i} className="border-b border-border/60 py-1">
                          <summary className="cursor-pointer list-none text-[11px]">
                            <span className="font-mono text-muted-foreground">{new Date(time(event.created_at)).toLocaleTimeString()}</span>
                            <span className="ml-2">{event.type.replace(/^task\./, "").replaceAll(".", " ")}</span>
                          </summary>
                          <pre className="mt-1 whitespace-pre-wrap break-words font-mono text-[10px] text-muted-foreground">
                            {typeof value === "string" ? short(value, 900) : JSON.stringify(event.payload ?? {}, null, 2).slice(0, 900)}
                          </pre>
                        </details>
                      );
                    })}
                    {!selectedEvents.length && <p className="text-xs text-muted-foreground">No streamed events for this run.</p>}
                  </div>
                </div>
                {(selectedTask.result || selectedTask.error) && (
                  <div>
                    <div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Outcome</div>
                    <pre className="whitespace-pre-wrap break-words border border-border bg-background p-2 font-mono text-[10px]">{short(selectedTask.error || selectedTask.result || "", 1200)}</pre>
                  </div>
                )}
              </div>
            )}
          </div>
        </aside>
      </div>

      <div className="max-h-52 overflow-auto border border-border bg-card">
        <div className="sticky top-0 border-b border-border bg-card px-3 py-2 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">
          Persisted host events · {visibleAudit.length}
        </div>
        <table className="w-full font-mono text-[11px]">
          <thead className="sticky top-8 bg-card text-muted-foreground">
            <tr><th className="px-3 py-1 text-left font-normal">Time</th><th className="px-3 py-1 text-left font-normal">Type</th><th className="px-3 py-1 text-left font-normal">Task</th><th className="px-3 py-1 text-left font-normal">Detail</th></tr>
          </thead>
          <tbody>
            {auditMessage && <tr><td colSpan={4} className="px-3 py-3 text-muted-foreground">{auditMessage} — pair this browser to view persisted host events.</td></tr>}
            {visibleAudit.map((event) => (
              <tr key={event.id} className="border-t border-border/60">
                <td className="whitespace-nowrap px-3 py-1 text-muted-foreground">{new Date(event.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</td>
                <td className="whitespace-nowrap px-3 py-1">{event.type}</td>
                <td className="px-3 py-1 text-muted-foreground">{short(event.task_id, 12)}</td>
                <td className="px-3 py-1 text-muted-foreground">{short(String(event.payload?.text ?? event.payload?.error ?? "event recorded"), 160)}</td>
              </tr>
            ))}
            {!visibleAudit.length && !auditMessage && <tr><td colSpan={4} className="px-3 py-4 text-center text-muted-foreground">No persisted host events.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  );
}
