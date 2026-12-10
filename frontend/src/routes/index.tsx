import { DeckButton } from "@/components/deck/deck-button";
import { createFileRoute, useNavigate, redirect } from "@tanstack/react-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { ConsoleShell } from "@/components/deck/console-shell";
import { T3ChatPanel } from "@/components/chat/t3-chat-panel";
import { MachinesMap } from "@/components/deck/machines-map";
import { MoneyView, HoursView, DevicesView } from "@/components/deck/admin-views";
import { InboxView, ServersView } from "@/components/deck/inbox-servers-views";
import { AuditView, ChangesView } from "@/components/deck/audit-changes-views";
import { useVisitTrail } from "@/components/deck/visit-trail";
import { BlueprintsView } from "@/components/deck/blueprints-view";
import { MusicView } from "@/components/deck/music-view";
import { Ps5View } from "@/components/deck/ps5-view";
import { LightsView } from "@/components/deck/lights-view";
import { ReposView } from "@/components/deck/repos-view";
import { ConnectView } from "@/components/deck/connect-view";
import { AutomationsView } from "@/components/deck/automations-view";
import { ComputeView } from "@/components/deck/compute-view";
import { TestTabsView } from "@/components/deck/test-tabs-view";
import { BrowserView } from "@/components/deck/browser-view";
import { BrainView } from "@/components/deck/brain-view";
import { JobsView } from "@/components/deck/jobs-view";
import { PlaygroundView } from "@/components/deck/playground-view";
import { SwarmTerminal } from "@/components/deck/swarm-terminal";
import { WorkTasks } from "@/components/deck/work-tasks";
import { useHive, TABS, type Tab } from "@/components/deck/hive-provider";
import { toast } from "sonner";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetDescription,
} from "@/components/ui/sheet";
import { liveCount, type Agent, type Container, type State, type Action } from "@/lib/hive";
import { HistoryChart, HealthBadge, ContainerLog } from "@/components/deck/history";
import {
  Corner,
  DotBar,
  Ring,
  Spark,
  StatusBadge,
  Terminal,
  isLive,
  pill,
} from "@/components/deck/parts";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { AgentBuilder } from "@/components/deck/agent-builder";
import { DashboardFrame } from "@/components/deck/dashboard-frame";
import { useWorkspace } from "@/components/deck/workspace-provider";
import { SECTION_META } from "@/components/deck/navigation-data";
import { AgentStatus } from "@/components/deck/agent-status";
import { AgentDetails } from "@/components/deck/agent-details";
import { AgentAvatarEditor } from "@/components/deck/agent-avatar-editor";
import { commandCentreApi } from "@/lib/command-centre-api";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Bot, Cpu, LoaderCircle, Pause, Play, Plus, SkipBack, SkipForward, Square, Volume2, VolumeX, X, Columns2, Rows2, LayoutGrid, Pencil, ScrollText } from "lucide-react";

const API = commandCentreApi();

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "Hivedeck // Control Center" },
      {
        name: "description",
        content:
          "Touch-first command deck for your AI agent swarm, GPU/CPU telemetry and Docker containers.",
      },
      { property: "og:title", content: "Hivedeck // Control Center" },
      {
        property: "og:description",
        content:
          "Touch-first command deck for your AI agent swarm, GPU/CPU telemetry and Docker containers.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  validateSearch: (q: Record<string, unknown>): { tab?: Tab; thread?: string } => ({
    ...(TABS.includes(q["tab"] as Tab) ? { tab: q["tab"] as Tab } : {}),
    ...(typeof q["thread"] === "string" && /^[0-9a-f-]{36}$/.test(q["thread"])
      ? { thread: q["thread"] }
      : {}),
  }),
  beforeLoad: ({ search }) => {
    if (!search.tab) throw redirect({ to: "/today" });
  },
  component: Deck,
});

type D = React.Dispatch<Action>;
type BackendAgent = {
  id: string;
  name: string;
  kind: string;
  description: string;
  state: "stopped" | "idle" | "running" | "blocked";
  enabled: boolean;
  requires_approval: boolean;
};
type T3State = {
  providers?: Record<string, { installed: boolean; ready?: boolean; version?: string | null }>;
  url?: string;
  enabled?: boolean;
  telemetry_available?: boolean;
  telemetry_counts?: {
    threads: number;
    runs: number;
    subagents: number;
    provider_sessions: number;
  };
  telemetry_error?: string;
};
type T3Telemetry = {
  available: boolean;
  threads?: { thread_id: string; title?: string; updated_at?: string }[];
  runs?: {
    run_id: string;
    thread_id?: string;
    provider: string;
    status: string;
    requested_at: string;
    completed_at?: string | null;
  }[];
  subagents?: {
    subagent_id: string;
    thread_id?: string;
    provider: string;
    status: string;
    origin?: string;
    updated_at: string;
  }[];
  provider_sessions?: {
    provider_session_id: string;
    provider: string;
    status: string;
    model?: string | null;
    updated_at: string;
  }[];
};

const T3_ACTIVE = new Set(["preparing", "queued", "starting", "running", "waiting", "in_progress", "pending"]);

/** Swarm shows only live T3 Code runs and delegated subagents. */
function liveT3Agents(telemetry: T3Telemetry | null): BackendAgent[] {
  if (!telemetry?.available) return [];
  const title = (id?: string) =>
    telemetry.threads?.find((thread) => thread.thread_id === id)?.title || id?.slice(0, 8) || "thread";
  const runs = (telemetry.runs ?? [])
    .filter((run) => T3_ACTIVE.has(run.status.toLowerCase()))
    .map<BackendAgent>((run) => ({
      id: `t3-run-${run.run_id}`,
      name: `T3 run · ${run.provider}`,
      kind: "t3-code",
      description: `${run.status} · ${title(run.thread_id)} · ${run.requested_at}`,
      state: "running",
      enabled: true,
      requires_approval: false,
    }));
  const subagents = (telemetry.subagents ?? [])
    .filter((agent) => T3_ACTIVE.has(agent.status.toLowerCase()))
    .map<BackendAgent>((agent) => ({
      id: `t3-sub-${agent.subagent_id}`,
      name: `T3 subagent · ${agent.provider}`,
      kind: "t3-code",
      description: `${agent.status} · ${agent.origin ?? "delegated"} · ${title(agent.thread_id)}`,
      state: "running",
      enabled: true,
      requires_approval: false,
    }));
  return [...runs, ...subagents];
}

function Deck() {
  const { state, dispatch } = useWorkspace();
  const search = Route.useSearch();
  const tab = search.tab ?? "Hardware";
  const navigate = useNavigate();
  const opened = state.enabled && state.tabs.length ? state.tabs : [tab];
  const focus = (next: Tab) => { dispatch({ type: "open", tab: next, current: tab }); void navigate({ to: "/", search: (previous) => ({ ...previous, tab: next }), replace: true }); };
  return <DashboardFrame active={tab} contained={state.enabled || tab === "Chat"}>
    {state.enabled ? <>
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-2">
        <span className="font-mono text-[11px] text-muted-foreground">MULTI-VIEW · {opened.length} OPEN</span>
        <div className="flex items-center gap-2">
          <Select value="" onValueChange={(value) => { if (TABS.includes(value as Tab)) focus(value as Tab); }}>
            <SelectTrigger className="h-11 w-36" aria-label="Add view"><SelectValue placeholder="Add view" /></SelectTrigger>
            <SelectContent>{TABS.filter((item) => !opened.includes(item)).map((item) => <SelectItem key={item} value={item}>{SECTION_META[item].label}</SelectItem>)}</SelectContent>
          </Select>
          {([{ layout: "columns", icon: Columns2, label: "Side-by-side layout" }, { layout: "rows", icon: Rows2, label: "Stacked layout" }, { layout: "grid", icon: LayoutGrid, label: "Grid layout" }] as const).map(({ layout, icon: Icon, label }) => <Button key={layout} size="icon" variant={state.layout === layout ? "secondary" : "ghost"} className="h-11 w-11" aria-label={label} title={label} aria-pressed={state.layout === layout} onClick={() => dispatch({ type: "layout", layout })}><Icon /></Button>)}
        </div>
      </div>
      <div className={cn("grid min-h-0 flex-1 overflow-auto", state.layout === "columns" ? "auto-cols-[minmax(340px,1fr)] grid-flow-col max-sm:auto-cols-[85vw]" : state.layout === "grid" ? "grid-cols-1 @3xl:grid-cols-2 auto-rows-[minmax(460px,1fr)]" : "grid-cols-1 auto-rows-[minmax(420px,1fr)]")} aria-label="Multi-view workspace">
        {opened.map((item) => { const Icon = SECTION_META[item].icon; return <section key={item} aria-label={`${SECTION_META[item].label} pane`} className="flex min-h-0 min-w-0 flex-col border-r border-b border-border bg-background">
          <div className={cn("flex shrink-0 items-center justify-between gap-2 border-b border-border px-3", tab === item && "bg-secondary")}>
            <Button variant="ghost" className="h-12 min-w-0 justify-start" aria-label={`Focus ${SECTION_META[item].label}`} onClick={() => focus(item)}><Icon /><span className="truncate">{SECTION_META[item].label}</span></Button>
            <Button variant="ghost" size="icon" className="h-11 w-11 shrink-0" aria-label={`Close ${SECTION_META[item].label} view`} title={`Close ${SECTION_META[item].label} view`} disabled={opened.length === 1} onClick={() => { dispatch({ type: "close", tab: item }); if (item === tab) { const next = opened.find((candidate) => candidate !== item); if (next) void navigate({ to: "/", search: { tab: next }, replace: true }); } }}><X /></Button>
          </div>
          <div className={cn("min-h-0 flex-1 overflow-auto", item === "Chat" && "flex flex-col overflow-hidden")}><DeckPane paneTab={item} /></div>
        </section>; })}
      </div>
    </> : <DeckPane paneTab={tab} />}
  </DashboardFrame>;
}

function DeckPane({ paneTab }: { paneTab: Tab }) {
  const workspace = useWorkspace();
  const { s, dispatch, sel, setSel, lastTab, setLastTab, seen, dockerStatus } = useHive();
  const search = Route.useSearch();
  const navigate = useNavigate();
  const tab = paneTab;
  useVisitTrail(tab);
  const setTab = (t: Tab) => {
    workspace.dispatch({ type: "open", current: paneTab, tab: t });
    setLastTab(t);
    void navigate({ to: "/", search: (p) => ({ ...p, tab: t }), replace: true });
  };
  useEffect(() => {
    if (search.tab) setLastTab(search.tab);
  }, [search.tab, setLastTab]);
  const [dispatchOpen, setDispatchOpen] = useState(false);
  const [buildOpen, setBuildOpen] = useState(false);
  const [inputFor, setInputFor] = useState<string | null>(null);
  const [box, setBox] = useState<string | null>(null);
  const [stoppingAll, setStoppingAll] = useState(false);
  const [swarmPaused, setSwarmPaused] = useState(false);
  const [swarmView, setSwarmView] = useState<"playground" | "live" | "roundtable">("playground");
  const [backendAgents, setBackendAgents] = useState<BackendAgent[]>([]);
  const [t3State, setT3State] = useState<T3State | null>(null);
  const [t3Telemetry, setT3Telemetry] = useState<T3Telemetry | null>(null);
  const toggleSwarmPause = async () => {
    setStoppingAll(true);
    try {
      const response = await fetch(`${API}/api/swarm/${swarmPaused ? "resume" : "pause"}`, {
        method: "POST",
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data?.detail || "Could not toggle swarm pause");
      setSwarmPaused(!swarmPaused);
      toast(swarmPaused ? "Swarm resumed" : `Swarm paused · ${data.cancelled ?? 0} tasks stopped`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not toggle swarm pause");
    } finally {
      setStoppingAll(false);
    }
  };
  const stopAllTasks = async () => {
    setStoppingAll(true);
    try {
      const response = await fetch(`${API}/api/tasks`);
      const tasks = await response.json();
      if (!response.ok) throw new Error(tasks?.detail || "Could not read running tasks");
      const active = (Array.isArray(tasks) ? tasks : []).filter(
        (task: { status?: string }) =>
          !["completed", "failed", "rejected", "cancelled"].includes(task.status ?? ""),
      );
      await Promise.all(
        active.map((task: { id: string }) =>
          fetch(`${API}/api/tasks/${task.id}/cancel`, { method: "POST" }),
        ),
      );
      toast(
        active.length
          ? `Stopped ${active.length} running task${active.length === 1 ? "" : "s"}`
          : "No running tasks",
      );
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not stop running tasks");
    } finally {
      setStoppingAll(false);
    }
  };

  const reloadAgents = async () => {
    try {
      const r = await fetch(`${API}/api/agents`, { credentials: "include" });
      const data = await r.json().catch(() => []);
      setBackendAgents(Array.isArray(data) ? data : []);
    } catch {
      /* polling will retry */
    }
  };

  const startAgent = async (id: string) => {
    try {
      const r = await fetch(`${API}/api/agents/${encodeURIComponent(id)}/start`, { method: "POST", credentials: "include" });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Could not start agent");
      toast.success("Agent started");
      await reloadAgents();
    } catch (e) { toast.error(e instanceof Error ? e.message : "Could not start agent"); }
  };
  const stopAgent = async (id: string) => {
    try {
      const r = await fetch(`${API}/api/agents/${encodeURIComponent(id)}/stop`, { method: "POST", credentials: "include" });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Could not stop agent");
      toast.success("Agent stopped");
      await reloadAgents();
    } catch (e) { toast.error(e instanceof Error ? e.message : "Could not stop agent"); }
  };
  const deleteAgent = async (id: string) => {
    if (!window.confirm("Delete this agent?")) return;
    try {
      const r = await fetch(`${API}/api/agents/${encodeURIComponent(id)}`, { method: "DELETE", credentials: "include" });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Could not delete agent");
      toast.success("Agent deleted");
      await reloadAgents();
    } catch (e) { toast.error(e instanceof Error ? e.message : "Could not delete agent"); }
  };

  useEffect(() => {
    let alive = true;
    const load = () =>
      fetch(`${API}/api/agents`, { credentials: "include" })
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
        .then((data) => {
          if (alive && Array.isArray(data)) setBackendAgents(data);
        })
        .catch(() => {
          /* keep last known agents on transient/auth errors */
        });
    void load();
    const timer = setInterval(load, 2000);
    window.addEventListener("hivedeck:agents-changed", load);
    return () => {
      alive = false;
      clearInterval(timer);
      window.removeEventListener("hivedeck:agents-changed", load);
    };
  }, []);

  useEffect(() => {
    let alive = true;
    const loadT3 = async () => {
      try {
        const telemetryInit: RequestInit = { credentials: "include" };
        const [statusResponse, telemetryResponse] = await Promise.all([
          fetch(`${API}/api/t3/status`),
          fetch(`${API}/api/t3/telemetry`, telemetryInit),
        ]);
        const status = await statusResponse.json();
        const telemetry = telemetryResponse.ok
          ? await telemetryResponse.json()
          : status.telemetry_available
            ? { available: true, runs: [], subagents: [], provider_sessions: [] }
            : null;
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

  useEffect(() => {
    for (const a of s.alerts) {
      if (seen.current.has(a.id)) continue;
      seen.current.add(a.id);
      const agent = s.agents.find((g) => a.text.startsWith(g.name));
      const open = agent
        ? {
            label: a.kind === "input" ? "Reply" : "View",
            onClick: () => {
              setSel(agent.id);
              setTab("Swarm");
              if (a.kind === "input") setInputFor(agent.id);
            },
          }
        : undefined;
      if (a.containerId) {
        const cid = a.containerId;
        toast.error(a.text, {
          description: `Health check failed at ${new Date(a.at ?? Date.now()).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })} — the container is up but unhealthy.`,
          duration: Infinity,
          closeButton: true,
          action: {
            label: "Inspect",
            onClick: () => {
              setTab("Containers");
              setBox(cid);
            },
          },
        });
      } else
        (a.kind === "error" ? toast.error : a.kind === "done" ? toast.success : toast)(a.text, {
          action: open,
        });
      dispatch({ type: "dismiss", id: a.id });
    }
  }, [s.alerts, s.agents, seen, dispatch, setSel]); // eslint-disable-line react-hooks/exhaustive-deps
  const agent = s.agents.find((g) => g.id === sel) ?? null;
  const container = s.containers.find((c) => c.id === box) ?? null;
  const live = liveCount(s);
  const ask = (id: string) => {
    setSel(id);
    setInputFor(id);
  };

  return (
    <ConsoleShell
      embedded
      s={s}
      tab={tab}
      setTab={setTab}
      sel={sel}
      onDispatch={() => setDispatchOpen(true)}
      onStopAll={() => void toggleSwarmPause()}
      swarmPaused={swarmPaused}
      dockerStatus={dockerStatus}
      backendAgents={backendAgents}
    >
      {tab !== "Chat" && tab !== "Inbox" && tab !== "Automations" && tab !== "Brain" && (
        <div className="flex justify-end gap-2">
          <Button className="h-11" onClick={() => setDispatchOpen(true)}><Plus />Dispatch task</Button>
          {tab === "Swarm" && (
            <Button variant="secondary" className="h-11" title="Build a new agent" onClick={() => setBuildOpen(true)}><Bot />Build agent</Button>
          )}
          <Button variant="secondary" size="icon" title={swarmPaused ? "Resume all tasks" : "Pause all running tasks"} aria-label={swarmPaused ? "Resume all tasks" : "Pause all running tasks"} onClick={() => void toggleSwarmPause()} disabled={stoppingAll} className="flex h-11 w-11 items-center justify-center rounded-md">
            {stoppingAll ? <LoaderCircle className="animate-spin" /> : swarmPaused ? <Play /> : <Pause />}
          </Button>
        </div>
      )}
      {tab === "Swarm" && (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
          <div className="flex shrink-0 items-center gap-1 border-b border-border px-2 py-1.5" role="tablist" aria-label="Swarm views">
            {([["playground", "Playground"], ["live", "Live"], ["roundtable", "Roundtable"]] as const).map(([value, label]) => (
              <button
                key={value}
                type="button"
                role="tab"
                aria-selected={swarmView === value}
                onClick={() => setSwarmView(value)}
                className={`rounded-md px-3 py-1.5 font-mono text-[11px] uppercase tracking-widest ${swarmView === value ? "bg-primary/15 text-foreground" : "text-muted-foreground hover:bg-background/60 hover:text-foreground"}`}
              >
                {label}
              </button>
            ))}
          </div>
          {swarmView === "playground" && <PlaygroundView onBuild={() => setBuildOpen(true)} />}
          {swarmView === "live" && (
            <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto p-4">
              <LiveSwarmOverview agents={backendAgents} dockerStatus={dockerStatus} t3State={t3State} t3Telemetry={t3Telemetry} />
              <T3ProviderCards state={t3State} telemetry={t3Telemetry} />
              <section className="grid grid-cols-1 gap-4 @xl:grid-cols-2 @4xl:grid-cols-3">
                {backendAgents.map((a) => (
                  <BackendAgentCard key={a.id} agent={a} onStart={() => void startAgent(a.id)} onStop={() => void stopAgent(a.id)} onDelete={() => void deleteAgent(a.id)} />
                ))}
                {backendAgents.length === 0 && <p className="text-sm text-muted-foreground">No agents registered yet. Build one from the Playground.</p>}
              </section>
            </div>
          )}
          {swarmView === "roundtable" && <SwarmTerminal />}
        </div>
      )}
      {tab === "Hardware" && <Hardware s={s} />}
      {tab === "Containers" && (
        <Containers s={s} pick={setBox} d={dispatch} dockerStatus={dockerStatus} />
      )}
      {tab === "Logs" && <Logs s={s} ask={ask} />}
      {tab === "Map" && <MachinesMap />}
      {tab === "Work" && <JobsView />}
      {tab === "Brain" && <BrainView />}
      {tab === "Hours" && <HoursView />}
      {tab === "Money" && <MoneyView />}
      {tab === "Devices" && <DevicesView />}
      {tab === "PlayStation" && <Ps5View />}
      {tab === "Inbox" && <InboxView />}
      {tab === "Servers" && <ServersView />}
      {tab === "Audit" && <AuditView />}
      {tab === "Changes" && <ChangesView />}
      {tab === "Review" && <ReviewView />}
      {tab === "Blueprints" && <BlueprintsView />}
      {tab === "Music" && <MusicView />}
      {tab === "Lights" && <LightsView />}
      {tab === "Repos" && <ReposView />}
      {tab === "Connect" && <ConnectView />}
      {tab === "Automations" && <AutomationsView />}
      {tab === "Compute" && <ComputeView />}
      {tab === "Browser" && <BrowserView />}
      {tab === "TestTabs" && <TestTabsView />}
      {tab === "Chat" && <T3ChatPanel />}

      <AgentBuilder api={API} open={buildOpen} onOpenChange={setBuildOpen} />
      <DispatchDialog
        open={dispatchOpen}
        onOpenChange={setDispatchOpen}
        agents={backendAgents}
        def={
          sel && backendAgents.some((g) => g.id === sel) ? sel : (backendAgents[0]?.id ?? "ollama")
        }
        go={async (id, task) => {
          try {
            const response = await fetch(`${API}/api/orchestrate`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ prompt: task, agent_id: id }),
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(data?.detail || "Could not dispatch task");
            setSel(id);
            setTab("Swarm");
            toast.success(`Task sent to ${backendAgents.find((g) => g.id === id)?.name ?? id}`);
          } catch (error) {
            toast.error(error instanceof Error ? error.message : "Could not dispatch task");
          }
        }}
      />
      <InputDialog
        agent={s.agents.find((g) => g.id === inputFor) ?? null}
        close={() => setInputFor(null)}
        send={(id, text) => {
          dispatch({ type: "input", id, text });
          setInputFor(null);
        }}
      />
      <ContainerDialog c={container} close={() => setBox(null)} d={dispatch} tick={s.tick} />
    </ConsoleShell>
  );
}

function LiveSwarmOverview({
  agents,
  dockerStatus,
  t3State,
  t3Telemetry,
}: {
  agents: BackendAgent[];
  dockerStatus: { containers?: unknown[] } | null;
  t3State: T3State | null;
  t3Telemetry: T3Telemetry | null;
}) {
  const running = agents.filter((agent) => agent.state === "running").length;
  const providers = Object.entries(t3State?.providers ?? {});
  const activeRuns = (t3Telemetry?.runs ?? []).filter(
    (run) => !["completed", "failed", "cancelled", "settled"].includes(run.status.toLowerCase()),
  ).length;
  return (
    <>
      <section className="grid grid-cols-2 gap-3 @xl:grid-cols-4">
        <div className="border border-border bg-card p-5">
          <div className="font-mono text-[11px] text-muted-foreground">T3 CODE AGENTS</div>
          <div className="mt-2 font-mono text-4xl">{agents.length}</div>
        </div>
        <div className="border border-border bg-card p-5">
          <div className="font-mono text-[11px] text-muted-foreground">RUNNING NOW</div>
          <div className="mt-2 font-mono text-4xl text-success">{running}</div>
        </div>
        <div className="border border-border bg-card p-5">
          <div className="font-mono text-[11px] text-muted-foreground">T3 ACTIVE RUNS</div>
          <div className="mt-2 font-mono text-4xl">{activeRuns}</div>
        </div>
        <div className="border border-border bg-card p-5">
          <div className="font-mono text-[11px] text-muted-foreground">DOCKER CONTAINERS</div>
          <div className="mt-2 font-mono text-4xl">{dockerStatus?.containers?.length ?? 0}</div>
        </div>
      </section>
      <section className="border border-border bg-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="font-mono text-[11px] text-muted-foreground">
              T3 CODE · THIS WINDOWS MACHINE
            </div>
            <div className="mt-1 text-sm text-muted-foreground">
              Live provider sessions and delegated subagents from T3’s local projection.
            </div>
          </div>
          <span className="font-mono text-xs text-muted-foreground">
            {t3Telemetry?.available || t3State?.telemetry_available ? "connected" : "not connected"}
          </span>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          {providers.length ? (
            providers.map(([name, provider]) => (
              <span
                key={name}
                className={cn(
                  "rounded-full border px-3 py-1.5 font-mono text-xs",
                  provider.installed
                    ? "border-success/50 text-success"
                    : "border-border text-muted-foreground",
                )}
              >
                {name} · {provider.installed ? "installed" : "not found"}
              </span>
            ))
          ) : (
            <span className="text-sm text-muted-foreground">
              T3 provider status is unavailable.
            </span>
          )}
          <span className="rounded-full border border-border px-3 py-1.5 font-mono text-xs text-muted-foreground">
            {t3Telemetry?.subagents?.length ?? t3State?.telemetry_counts?.subagents ?? 0} delegated
            agents
          </span>
        </div>
      </section>
    </>
  );
}

function BackendAgentCard({ agent, onStart, onStop, onDelete }: { agent: BackendAgent; onStart?: () => void; onStop?: () => void; onDelete?: () => void }) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const [pictureOpen, setPictureOpen] = useState(false);
  const stateClass =
    agent.state === "running"
      ? "text-success"
      : agent.state === "blocked"
        ? "text-destructive"
        : "text-muted-foreground";
  const isBuilt = agent.id.startsWith("built-");
  return (
    <>
    <article className="relative rounded-md border border-border bg-card p-5">
      <Button variant="ghost" className="h-auto w-full justify-start px-0 py-2 text-left" aria-label={`Open logs for ${agent.name}`} onClick={() => setDetailsOpen(true)}>
        <AgentStatus agentId={agent.id} state={agent.state} />
        <div className="min-w-0">
          <h3 className="truncate text-xl font-semibold">{agent.name}</h3>
          <p className="truncate font-mono text-[11px] text-muted-foreground">
            {agent.kind} · {agent.id}
          </p>
        </div>
      </Button>
      <div className={cn("mt-5 font-mono text-xs uppercase", stateClass)}>{agent.state}</div>
      <p className="mt-3 text-sm text-muted-foreground">{agent.description}</p>
      <div className="mt-5 border-t border-border pt-3 font-mono text-[11px] text-muted-foreground">
        {agent.enabled ? "enabled" : "disabled"}
        {agent.requires_approval ? " · approval required" : ""}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {isBuilt && (
          <>
            <Button variant="secondary" className="h-11 flex-1" onClick={onStart}><Play />Start</Button>
            <Button variant="outline" className="h-11 flex-1" onClick={onStop}><Pause />Stop</Button>
            <Button variant="destructive" size="icon" className="h-11 w-11" title="Delete agent" aria-label={`Delete ${agent.name}`} onClick={onDelete}><X /></Button>
          </>
        )}
        <Button variant="outline" className="h-11 flex-1" onClick={() => setDetailsOpen(true)}><ScrollText />View task logs</Button>
        <Button variant="ghost" size="icon" className="h-11 w-11" title="Change agent picture" aria-label={`Change picture for ${agent.name}`} onClick={() => setPictureOpen(true)}><Pencil /></Button>
      </div>
    </article>
    <AgentDetails agent={detailsOpen ? agent : null} onClose={() => setDetailsOpen(false)} />
    <AgentAvatarEditor agent={pictureOpen ? agent : null} onClose={() => setPictureOpen(false)} />
    </>
  );
}

function T3ProviderCards({
  state,
  telemetry,
}: {
  state: T3State | null;
  telemetry: T3Telemetry | null;
}) {
  const providers = Object.entries(state?.providers ?? {});
  const t3Url = state?.url;
  if (!providers.length) return null;
  return (
    <section className="grid grid-cols-1 gap-4 @xl:grid-cols-3">
      {providers.map(([name, provider]) => {
        const sessions = (telemetry?.provider_sessions ?? []).filter((item) =>
          item.provider.toLowerCase().includes(name),
        );
        const active = sessions.find(
          (item) => !["completed", "failed", "settled", "idle"].includes(item.status.toLowerCase()),
        );
        return (
          <article key={name} className="border border-border bg-card p-5">
            <div className="flex items-center gap-3">
              <span
                className={cn(
                  "h-2.5 w-2.5 rounded-full",
                  active ? "bg-success" : provider.installed ? "bg-primary" : "bg-muted-foreground",
                )}
              />
              <h3 className="text-lg font-semibold capitalize">T3 · {name}</h3>
            </div>
            <p className="mt-3 font-mono text-xs uppercase text-muted-foreground">
              {active ? active.status : provider.installed ? "ready" : "not installed"}
            </p>
            <p className="mt-2 text-sm text-muted-foreground">
              {active?.model ?? (provider.version || "Provider session is managed by T3 Code.")}
            </p>
            <DeckButton
              type="button"
              onClick={() => t3Url && window.open(t3Url, "_blank", "noopener,noreferrer")}
              className={cn(pill, "mt-4 h-10 bg-card-2")}
            >
              Open in T3
            </DeckButton>
          </article>
        );
      })}
    </section>
  );
}

function Shelf({
  s,
  go,
  pick,
  dockerStatus,
}: {
  s: State;
  go: (t: Tab) => void;
  pick: (id: string) => void;
  dockerStatus: { containers: import("@/components/deck/hive-provider").DockerContainer[] } | null;
}) {
  const containers = dockerStatus?.containers ?? [];
  const online = containers.filter((c) => c.running ?? c.state === "running").length;
  const restarting = containers.filter((c) =>
    String(c.status ?? "")
      .toLowerCase()
      .includes("restart"),
  ).length;
  return (
    <section className="grid grid-cols-1 gap-4 @xl:grid-cols-2 @5xl:grid-cols-[1fr_1fr_1.15fr]">
      <div className="relative border border-border flex items-center gap-5 bg-card p-5">
        <Corner label="Open hardware" onClick={() => go("Hardware")}>
          ↗
        </Corner>
        <Ring value={s.cpu} />
        <div>
          <div className="font-mono text-[11px] tracking-widest text-muted-foreground">CPU</div>
          <div className="mt-1 text-lg font-semibold">Ryzen 9 · 16c</div>
          <div className="font-mono text-sm text-muted-foreground">{s.cpuTemp}°C</div>
        </div>
      </div>
      <div className="relative border border-border bg-card p-5">
        <Corner label="Open hardware" onClick={() => go("Hardware")}>
          ↗
        </Corner>
        <div className="font-mono text-[11px] tracking-widest text-muted-foreground">GPU</div>
        <div className="font-mono text-4xl font-medium">
          {s.gpu}
          <span className="text-base text-muted-foreground">%</span>
        </div>
        <div className="mt-1 px-8">
          <Spark data={s.gpuHist.slice(-10)} h={50} />
        </div>
      </div>
      <div className="relative border border-border bg-card p-5 @xl:col-span-2 @5xl:col-span-1">
        <Corner label="Open containers" onClick={() => go("Containers")}>
          ↗
        </Corner>
        <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
          DOCKER CLUSTER
        </div>
        <div className="mt-1 flex items-center gap-3">
          <span className="font-mono text-4xl font-medium">{online}</span>
          <span className="text-sm text-muted-foreground">online</span>
          {restarting > 0 && (
            <span className="ml-auto rounded-full border border-primary px-3 py-1 font-mono text-xs text-primary">
              {restarting} restarting
            </span>
          )}
        </div>
        <div className="mt-4">
          {containers.length ? (
            <div className="space-y-2">
              {containers.slice(0, 4).map((c) => (
                <DeckButton
                  key={c.id ?? c.name}
                  onClick={() => pick(c.id ?? c.name ?? "")}
                  className="flex w-full items-center justify-between border border-border p-3 text-left text-sm"
                >
                  <span>{c.name ?? c.id}</span>
                  <span className="font-mono text-[11px] text-muted-foreground">
                    {c.status ?? "unknown"}
                  </span>
                </DeckButton>
              ))}
            </div>
          ) : (
            <div className="border border-dashed border-border p-4 text-sm text-muted-foreground">
              No Docker containers are currently running.
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

function AgentCard({
  g,
  active,
  d,
  open,
  stop,
}: {
  g: Agent;
  active: boolean;
  d: D;
  open: () => void;
  stop: () => void;
}) {
  const sub = active ? "bg-primary-foreground/15" : "bg-card-2";
  return (
    <article
      onClick={open}
      className={cn(
        "relative border border-border flex min-h-64 cursor-pointer flex-col p-5 transition",
        active ? "bg-primary text-primary-foreground" : "bg-card",
      )}
    >
      <span
        className={cn(
          "absolute right-1 top-0 grid h-9 min-w-11 place-items-center rounded-full px-3 font-mono text-[11px]",
          active ? "bg-primary-foreground text-primary" : "bg-card-2 text-muted-foreground",
        )}
      >
        {g.code}
      </span>
      <img
        src={g.avatar}
        alt={g.name}
        width={48}
        height={48}
        className="h-12 w-12 rounded-full object-cover"
      />
      <h3 className="mt-5 text-xl font-semibold">{g.name}</h3>
      <p className={cn("text-sm", active ? "opacity-80" : "text-muted-foreground")}>
        {g.specialty}
      </p>
      <div className="mt-4">
        <StatusBadge g={g} inverted={active} />
      </div>
      <p
        className={cn("mt-3 line-clamp-2 text-xs", active ? "opacity-70" : "text-muted-foreground")}
      >
        {g.task}
      </p>
      <div className="mt-auto grid grid-cols-2 gap-2 pt-5" onClick={(e) => e.stopPropagation()}>
        {g.status === "IDLE" ? (
          <DeckButton
            onClick={() => {
              d({ type: "restart", id: g.id, at: Date.now() });
              open();
            }}
            className={cn(pill, "col-span-2 h-12 px-2", sub)}
          >
            Re-run last task
          </DeckButton>
        ) : (
          <>
            <DeckButton
              onClick={() => d({ type: "toggle", id: g.id, at: Date.now() })}
              className={cn(pill, "h-12 px-2", sub)}
            >
              {g.status === "PAUSED" ? "▶ Resume" : "❚❚ Pause"}
            </DeckButton>
            <DeckButton
              onClick={stop}
              className={cn(
                pill,
                "h-12 px-2",
                active ? "bg-primary-foreground/15" : "bg-card-2 text-destructive",
              )}
            >
              ■ Stop
            </DeckButton>
          </>
        )}
        <DeckButton
          onClick={open}
          className={cn(
            pill,
            "col-span-2 h-12",
            active ? "bg-primary-foreground text-primary" : "bg-foreground text-background",
          )}
        >
          Open task details
        </DeckButton>
      </div>
    </article>
  );
}

function Inspector({
  g,
  s,
  close,
  ask,
  className,
}: {
  g: Agent;
  s: State;
  close: () => void;
  ask: () => void;
  className?: string;
}) {
  const live = isLive(g, s);
  const [view, setView] = useState<"Log" | "Activity">("Log");
  return (
    <aside
      className={cn("flex min-h-80 flex-col border border-border bg-background p-4", className)}
    >
      <div className="flex items-center gap-2">
        <span
          className={cn(
            "h-2 w-2 rounded-full",
            live ? "bg-primary animate-pulse" : "bg-muted-foreground",
          )}
        />
        <span className="font-semibold">
          {g.name} ·{" "}
          {s.paused
            ? "paused"
            : g.status === "IDLE"
              ? "idle"
              : g.status === "PAUSED"
                ? "paused"
                : "live"}
        </span>
        <DeckButton
          aria-label="Close inspector"
          onClick={close}
          className="ml-auto grid h-11 w-11 place-items-center rounded-full bg-card-2"
        >
          ✕
        </DeckButton>
      </div>
      <div className="mt-2 truncate font-mono text-[11px] text-muted-foreground">
        TASK › {g.task}
      </div>
      <div className="mt-3 flex gap-1 rounded-full bg-card p-1">
        {(["Log", "Activity"] as const).map((v) => (
          <DeckButton
            key={v}
            onClick={() => setView(v)}
            className={cn(
              "h-11 flex-1 rounded-full text-sm",
              view === v ? "bg-foreground font-semibold text-background" : "text-muted-foreground",
            )}
          >
            {v}
            {v === "Activity" && g.history.length ? ` · ${g.history.length}` : ""}
          </DeckButton>
        ))}
      </div>
      {view === "Log" ? (
        <Terminal logs={g.logs} live={live} className="mt-3 min-h-40 flex-1" />
      ) : (
        <ActivityList g={g} />
      )}
      {g.prompt && (
        <div className="mt-3 rounded-2xl border border-primary p-3 font-mono text-xs text-primary">
          ? {g.prompt}
        </div>
      )}
      <DeckButton
        onClick={ask}
        className={cn(
          pill,
          "mt-3 h-12 w-full border",
          g.prompt ? "border-primary bg-primary text-primary-foreground" : "border-border",
        )}
      >
        Send input
      </DeckButton>
    </aside>
  );
}

function ActivityList({ g }: { g: Agent }) {
  if (!g.history.length)
    return (
      <div className="mt-3 grid min-h-40 flex-1 place-items-center text-center text-sm text-muted-foreground">
        No pause, resume or stop actions yet.
      </div>
    );
  const icon = { pause: "❚❚", resume: "▶", stop: "■", restart: "↻" };
  return (
    <ol className="mt-3 min-h-40 flex-1 space-y-2 overflow-y-auto">
      {g.history.map((h, i) => (
        <li key={i} className="flex gap-3 rounded-2xl bg-card p-3">
          <span
            className={cn(
              "grid h-8 w-8 shrink-0 place-items-center rounded-full text-xs",
              h.action === "stop" ? "bg-destructive/20 text-destructive" : "bg-card-2 text-primary",
            )}
          >
            {icon[h.action]}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex items-baseline gap-2">
              <span className="text-sm font-semibold capitalize">{h.action}</span>
              <span
                className={cn(
                  "font-mono text-[10px]",
                  h.ok ? "text-success" : "text-muted-foreground",
                )}
              >
                {h.ok ? "OK" : "SKIPPED"}
              </span>
              <time className="ml-auto font-mono text-[11px] text-muted-foreground">
                {new Date(h.at).toLocaleTimeString([], {
                  hour: "2-digit",
                  minute: "2-digit",
                  second: "2-digit",
                })}
              </time>
            </div>
            <p className="truncate font-mono text-[11px] text-muted-foreground">{h.outcome}</p>
          </div>
        </li>
      ))}
    </ol>
  );
}

const STEPS = ["Stopping", "Starting", "Health check", "Healthy"];
function restartStep(c: Container) {
  if (c.state === "restarting") return 0;
  if (c.state === "running" && c.health === "starting") return c.uptime > 1 ? 2 : 1;
  return 3;
}

type HardwareSystem = {
  id: string;
  name: string;
  host: string;
  online: boolean | null;
  os?: string;
  cpu?: {
    usage_percent: number;
    physical_cores: number;
    logical_cores: number;
    frequency_mhz?: number | null;
  };
  memory?: { used_bytes: number; total_bytes: number; usage_percent: number };
  disk?: { used_bytes: number; total_bytes: number; usage_percent: number };
  gpu?: {
    available: boolean;
    name?: string | null;
    utilization_percent?: number | null;
    memory_used_mb?: number | null;
    memory_total_mb?: number | null;
    temperature_c?: number | null;
    power_w?: number | null;
  };
  error?: string;
};
type WindowsAudio = {
  available: boolean;
  device?: string;
  volume_percent?: number;
  muted?: boolean;
  error?: string;
};
type HardwareConnection = { state?: string; last_success_at?: string; source?: string };
function Hardware({ s }: { s: State }) {
  const [systems, setSystems] = useState<HardwareSystem[]>([]);
  const [audio, setAudio] = useState<WindowsAudio | null>(null);
  const [hardwareConnection, setHardwareConnection] = useState<HardwareConnection | null>(null);
  const [hardwareError, setHardwareError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    const loadHardware = () =>
      fetch(`${API}/api/hardware/status`)
        .then(async (response) => {
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          return response.json();
        })
        .then((data) => {
          if (alive) {
            setSystems(data.systems ?? []);
            setHardwareConnection(data.connection ?? null);
            setHardwareError(null);
          }
        })
        .catch((e) => {
          if (alive) {
            setHardwareConnection({ state: "disconnected" });
            setHardwareError(e instanceof Error ? e.message : "Hardware telemetry unavailable");
          }
        });
    const loadAudio = () =>
      fetch(`${API}/api/windows/audio`)
        .then((response) => response.json())
        .then((data) => {
          if (alive) setAudio(data);
        })
        .catch(() => {
          if (alive) setAudio({ available: false, error: "Windows audio telemetry unavailable" });
        });
    const load = () => {
      void loadHardware();
      void loadAudio();
    };
    void load();
    const timer = setInterval(load, 2000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);
  const local = systems.find((x) => x.host === "local") ?? systems[0];
  const cpu = local?.cpu?.usage_percent ?? 0;
  const gpu = local?.gpu?.utilization_percent ?? 0;
  const cores = Array.from({ length: local?.cpu?.logical_cores ?? 0 }, () => cpu);
  const bytes = (n?: number) => (n == null ? "—" : `${(n / 1024 ** 3).toFixed(1)} GB`);
  return (
    <section className="grid flex-1 auto-rows-min grid-cols-1 gap-4 overflow-y-auto @3xl:grid-cols-2">
      <div className="@3xl:col-span-2 flex flex-wrap items-center justify-between gap-4 border-b border-border pb-5">
        <div>
          <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
            LIVE HARDWARE TELEMETRY
          </div>
          <div className="mt-1 text-sm text-muted-foreground">
            Updated every 2 seconds from the connected systems.
          </div>
        </div>
        <span
          className={cn(
            "font-mono text-xs",
            hardwareError || hardwareConnection?.state === "disconnected"
              ? "text-destructive"
              : "text-success",
          )}
        >
          {hardwareError ??
            (hardwareConnection?.state === "connected"
              ? `${systems.length} system${systems.length === 1 ? "" : "s"} connected · live`
              : "Connecting…")}
        </span>
      </div>
      <div className="border border-border bg-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
              WINDOWS AUDIO
            </div>
            <div className="mt-1 text-sm text-muted-foreground">
              Default Core Audio endpoint · {audio?.device ?? audio?.error ?? "unavailable"}
            </div>
          </div>
          <div className="flex items-center gap-4 font-mono text-xl">
            <span>{audio?.available ? `${Math.round(audio.volume_percent ?? 0)}%` : "—"}</span>
            <Button variant="outline" size="icon" aria-label={audio?.muted ? "Unmute Windows audio" : "Mute Windows audio"} title={audio?.muted ? "Unmute" : "Mute"} disabled={!audio?.available} className="h-11 w-11" onClick={async () => {
              try { const r = await fetch(`${API}/api/windows/audio/mute`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ muted: !audio?.muted }) }); if (!r.ok) throw new Error("Audio action failed"); setAudio(await r.json()); } catch { toast.error("Could not change mute state."); }
            }}>{audio?.muted ? <VolumeX /> : <Volume2 />}</Button>
          </div>
        </div>
        <div className="mt-6 flex items-center gap-3"><Volume2 className="h-4 w-4 shrink-0 text-muted-foreground" /><Slider aria-label="Windows volume" min={0} max={100} value={[audio?.volume_percent ?? 0]} disabled={!audio?.available} onValueChange={(values) => { const value = values[0]; if (value !== undefined) setAudio((old) => old ? { ...old, volume_percent: value } : old); }} onValueCommit={async (values) => { const value = values[0]; if (value === undefined) return; try { const r = await fetch(`${API}/api/windows/audio/volume`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ value }) }); if (!r.ok) throw new Error(); setAudio(await r.json()); } catch { toast.error("Could not change volume."); } }} /></div>

      </div>
      <div className="border border-border bg-card p-5">
        <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
          WINDOWS MEDIA
        </div>
        <div className="mt-1 text-sm text-muted-foreground">
          Controls the active Windows media session without taking over the mouse or screen.
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          {(
            [
              ["previous", "Previous"],
              ["play_pause", "Play / pause"],
              ["next", "Next"],
              ["stop", "Stop"],
            ] as const
          ).map(([action, label]) => (
            <Button key={action} variant="outline" size="icon" aria-label={label} title={label} className="h-12 w-12" disabled={!audio?.available} onClick={async () => { try { const r = await fetch(`${API}/api/windows/media`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action }) }); if (!r.ok) throw new Error(); } catch { toast.error("Media command failed."); } }}>
              {action === "previous" ? <SkipBack /> : action === "next" ? <SkipForward /> : action === "stop" ? <Square /> : <Play />}
            </Button>
          ))}
        </div>
      </div>
      {systems.map((system) => (
        <div key={system.id} className="@3xl:col-span-2 border border-border bg-card p-5">
          <div className="flex items-center gap-3">
            <span
              className={cn(
                "h-2.5 w-2.5 rounded-full",
                system.online === true
                  ? "bg-success"
                  : system.online === false
                    ? "bg-destructive"
                    : "bg-muted-foreground",
              )}
            />
            <div>
              <div className="font-semibold">{system.name}</div>
              <div className="font-mono text-[11px] text-muted-foreground">
                {system.host} · {system.os ?? system.error ?? "remote telemetry"}
              </div>
            </div>
          </div>
          <div className="mt-4 grid grid-cols-2 gap-4 text-sm @xl:grid-cols-4">
            <div>
              <div className="text-xs text-muted-foreground">CPU</div>
              <div className="font-mono text-xl">
                {system.cpu ? `${Math.round(system.cpu.usage_percent)}%` : "—"}
              </div>
            </div>
            <div>
              <div className="text-xs text-muted-foreground">MEMORY</div>
              <div className="font-mono text-xl">
                {system.memory ? `${Math.round(system.memory.usage_percent)}%` : "—"}
              </div>
            </div>
            <div>
              <div className="text-xs text-muted-foreground">DISK</div>
              <div className="font-mono text-xl">
                {system.disk ? `${Math.round(system.disk.usage_percent)}%` : "—"}
              </div>
            </div>
            <div>
              <div className="text-xs text-muted-foreground">GPU</div>
              <div className="font-mono text-xl">
                {system.gpu?.available
                  ? `${Math.round(system.gpu.utilization_percent ?? 0)}%`
                  : "—"}
              </div>
            </div>
          </div>
        </div>
      ))}
      {!systems.length && (
        <div className="@3xl:col-span-2 border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
          No hardware telemetry is available.
        </div>
      )}
      <HistoryChart
        s={{
          ...s,
          cpu,
          gpu,
          cpuHist: [...s.cpuHist, cpu].slice(-120),
          gpuHist: [...s.gpuHist, gpu].slice(-120),
        }}
        className="@3xl:col-span-2"
      />
      <div className="border border-border bg-card p-6">
        <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
          01 CPU · {local?.cpu?.physical_cores ?? "—"}C / {local?.cpu?.logical_cores ?? "—"}T
        </div>
        <div className="mt-4 flex items-center gap-6">
          <Ring value={cpu} size={150} />
          <div className="grid grid-cols-2 gap-x-6 gap-y-2 font-mono text-sm">
            <span className="text-muted-foreground">USAGE</span>
            <span>{Math.round(cpu)}%</span>
            <span className="text-muted-foreground">CLOCK</span>
            <span>
              {local?.cpu?.frequency_mhz
                ? `${(local.cpu.frequency_mhz / 1000).toFixed(2)}GHz`
                : "—"}
            </span>
            <span className="text-muted-foreground">THREADS</span>
            <span>{local?.cpu?.logical_cores ?? "—"}</span>
          </div>
        </div>
        <div className="mt-6 font-mono text-[11px] tracking-widest text-muted-foreground">
          PER CORE
        </div>
        <div className="mt-2 grid grid-cols-8 gap-2">
          {cores.map((c, i) => (
            <div key={i} className="rounded-xl bg-card-2 p-2 text-center font-mono text-xs">
              <div className="text-muted-foreground">c{i}</div>
              {Math.round(c)}
            </div>
          ))}
        </div>
        <div className="mt-6">
          <Spark data={[...s.cpuHist, cpu].slice(-120)} h={60} />
        </div>
      </div>
      <div className="border border-border bg-card p-6">
        <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
          02 GPU · {local?.gpu?.name ?? "NOT DETECTED"}
        </div>
        <div className="mt-2 font-mono text-6xl font-medium">
          {Math.round(gpu)}
          <span className="text-xl text-muted-foreground">%</span>
        </div>
        <div className="mt-4">
          <DotBar value={gpu} />
        </div>
        <div className="mt-6 grid grid-cols-3 gap-3 font-mono">
          <div>
            <div className="text-[11px] text-muted-foreground">VRAM</div>
            <div className="text-xl">
              {bytes((local?.gpu?.memory_used_mb ?? 0) * 1024 ** 2)}
              <span className="text-xs text-muted-foreground">
                /{bytes((local?.gpu?.memory_total_mb ?? 0) * 1024 ** 2)}
              </span>
            </div>
          </div>
          <div>
            <div className="text-[11px] text-muted-foreground">TEMP</div>
            <div className="text-xl">
              {local?.gpu?.temperature_c != null ? `${Math.round(local.gpu.temperature_c)}°C` : "—"}
            </div>
          </div>
          <div>
            <div className="text-[11px] text-muted-foreground">POWER</div>
            <div className="text-xl">
              {local?.gpu?.power_w != null ? `${Math.round(local.gpu.power_w)}W` : "—"}
            </div>
          </div>
        </div>
        <div className="mt-4">
          <DotBar
            value={
              local?.gpu?.memory_total_mb
                ? ((local.gpu.memory_used_mb ?? 0) / local.gpu.memory_total_mb) * 100
                : 0
            }
            rows={2}
          />
        </div>
        <div className="mt-6">
          <Spark data={[...s.gpuHist, gpu].slice(-120)} h={60} />
        </div>
      </div>
    </section>
  );
}

function Containers({
  s,
  pick,
  d,
  dockerStatus,
}: {
  s: State;
  pick: (id: string) => void;
  d: D;
  dockerStatus: { docker_running: boolean; containers: any[]; error?: string } | null;
}) {
  const [confirm, setConfirm] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  // Docker containers from API
  const dockerContainers = dockerStatus?.containers || [];
  const dockerRunning = dockerStatus?.docker_running || false;
  const target = dockerContainers.find((c: any) => (c.id || c.name) === confirm);

  const restart = async () => {
    if (!target) return;
    const id = target.id || target.name;
    setBusy(id);
    setMessage(null);
    try {
      const response = await fetch(`${API}/api/docker/action`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action: "restart", container_id: id }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data?.detail || "Docker restart failed");
      setMessage(`Restarted ${target.name || id}`);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Docker restart failed");
    } finally {
      setBusy(null);
      setConfirm(null);
    }
  };

  return (
    <>
      <AlertDialog open={!!target} onOpenChange={(o) => !o && setConfirm(null)}>
        <AlertDialogContent className="rounded-none border-border bg-card">
          <AlertDialogHeader>
            <AlertDialogTitle>Restart {target?.name}?</AlertDialogTitle>
            <AlertDialogDescription>
              Docker will restart this real container on the Windows host. The container may be
              unavailable briefly while it comes back up.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter className="gap-2">
            <AlertDialogCancel className="h-12 rounded-full border-border bg-card-2 px-6">
              Cancel
            </AlertDialogCancel>
            <AlertDialogAction
              className="h-12 rounded-full bg-primary px-6 text-primary-foreground hover:bg-primary/90"
              onClick={(event) => {
                event.preventDefault();
                void restart();
              }}
            >
              Restart container
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      {message && (
        <div className="mb-3 border border-border bg-background p-3 text-sm text-muted-foreground">
          {message}
        </div>
      )}
      <section className="grid flex-1 auto-rows-min grid-cols-1 gap-3 overflow-y-auto @xl:grid-cols-2 @5xl:grid-cols-3">
        {/* Docker containers */}
        {dockerContainers.map((c: any) => (
          <article
            key={c.id || c.name}
            onClick={() => pick(c.id || c.name)}
            className="relative border border-border cursor-pointer bg-card p-5 text-left"
          >
            <div className="flex items-center gap-2">
              <span
                className={cn(
                  "h-2.5 w-2.5 rounded-full",
                  c.state === "running"
                    ? "bg-success"
                    : c.status === "running"
                      ? "bg-success"
                      : c.status === "paused"
                        ? "bg-warning"
                        : "bg-muted-foreground",
                )}
              />
              <span className="font-semibold">{c.name || c.id || "unknown"}</span>
              <span className="ml-auto mr-12 font-mono text-[11px] text-muted-foreground">
                {c.status || "unknown"}
              </span>
            </div>
            <div className="mt-1 font-mono text-xs text-muted-foreground">
              {c.image || "unknown"}
            </div>
            <div className="mt-3 flex items-center gap-2">
              <span
                className={cn(
                  "rounded-full border px-2.5 py-1 font-mono text-[11px]",
                  c.health === "unhealthy"
                    ? "border-destructive text-destructive"
                    : c.health === "healthy"
                      ? "border-success text-success"
                      : "border-border text-muted-foreground",
                )}
              >
                {c.health ? c.health.toUpperCase() : "HEALTH UNKNOWN"}
              </span>
              {c.restarts != null && (
                <span className="font-mono text-[11px] text-muted-foreground">
                  ↻ {c.restarts} restart{c.restarts === 1 ? "" : "s"}
                </span>
              )}
            </div>
            <div className="mt-4 grid grid-cols-[3rem_1fr_3rem] items-center gap-2 font-mono text-[11px]">
              <span className="text-muted-foreground">CPU</span>
              <DotBar value={c.cpu_percent ?? 0} cols={20} rows={1} />
              <span className="text-right">
                {c.cpu_percent != null ? `${c.cpu_percent.toFixed(1)}%` : "—"}
              </span>
              <span className="text-muted-foreground">MEM</span>
              <DotBar value={c.memory_percent ?? 0} cols={20} rows={1} />
              <span className="text-right">{c.memory_usage ?? "—"}</span>
            </div>
            <div className="mt-4 grid grid-cols-2 gap-2" onClick={(e) => e.stopPropagation()}>
              <DeckButton onClick={() => pick(c.id || c.name)} className={cn(pill, "h-12 bg-card-2")}>
                View logs
              </DeckButton>
              <DeckButton
                disabled={
                  busy === (c.id || c.name) ||
                  !dockerRunning ||
                  String(c.status || "")
                    .toLowerCase()
                    .startsWith("exited")
                }
                onClick={() => setConfirm(c.id || c.name)}
                className={cn(pill, "h-12 border border-primary text-primary")}
              >
                {busy === (c.id || c.name) ? "Restarting…" : "↻ Restart"}
              </DeckButton>
            </div>
          </article>
        ))}
        {!dockerContainers.length && (
          <div className="col-span-full border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
            No Docker containers are currently running.
          </div>
        )}
      </section>
    </>
  );
}

function Logs({ s, ask }: { s: State; ask: (id: string) => void }) {
  const [f, setF] = useState<string>("all");
  type RemoteTask = {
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
  type AuditEvent = {
    id: string;
    sequence?: number;
    type: string;
    task_id: string;
    payload?: Record<string, unknown>;
    created_at: string;
  };
  type RemoteTaskEvent = {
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
  type T3Subagent = { subagent_id: string; provider: string; status: string; updated_at: string };
  type UserAction = {
    id: string;
    category: string;
    action: string;
    user_email?: string;
    role?: string;
    target?: string;
    detail?: Record<string, unknown>;
    outcome?: string;
    ip?: string;
    user_agent?: string;
    source?: string;
    created_at: string;
  };
  const [remoteTasks, setRemoteTasks] = useState<RemoteTask[]>([]);
  const [remoteTaskEvents, setRemoteTaskEvents] = useState<RemoteTaskEvent[]>([]);
  const taskEventCursors = useRef(new Map<string, number>());
  const [remoteAgents, setRemoteAgents] = useState<
    { id: string; name: string; state: string; kind: string }[]
  >([]);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [t3Runs, setT3Runs] = useState<T3Run[]>([]);
  const [t3Subagents, setT3Subagents] = useState<T3Subagent[]>([]);
  const [auditMessage, setAuditMessage] = useState<string | null>(null);
  const [userActions, setUserActions] = useState<UserAction[]>([]);
  const [actionCategory, setActionCategory] = useState("all");
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const telemetryInit: RequestInit = { credentials: "include" };
        const [tasksResponse, agentsResponse, t3Response] = await Promise.all([
          fetch(`${API}/api/tasks`),
          fetch(`${API}/api/agents`),
          fetch(`${API}/api/t3/telemetry`, telemetryInit),
        ]);
        const tasks = await tasksResponse.json();
        const agents = await agentsResponse.json();
        if (!alive) return;
        const taskRows: RemoteTask[] = Array.isArray(tasks) ? tasks : [];
        setRemoteTasks(taskRows);
        setRemoteAgents(Array.isArray(agents) ? agents : []);
        const recentTasks = [...taskRows]
          .sort((a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime())
          .slice(0, 12);
        const taskEventGroups = await Promise.all(recentTasks.map(async (task) => {
          try {
            const after = taskEventCursors.current.get(task.id) ?? 0;
            const response = await fetch(`${API}/api/tasks/${encodeURIComponent(task.id)}/events?after=${after}`, telemetryInit);
            if (!response.ok) return [];
            const data = await response.json();
            const rows = Array.isArray(data?.events) ? data.events as RemoteTaskEvent[] : [];
            const lastSequence = rows.reduce((max, event) => Math.max(max, event.sequence ?? 0), after);
            taskEventCursors.current.set(task.id, lastSequence);
            return rows;
          } catch {
            return [];
          }
        }));
        const newTaskEvents = taskEventGroups.flat();
        if (alive && newTaskEvents.length) setRemoteTaskEvents((previous) => {
          const known = new Set(previous.map((event) => event.id ?? `${event.task_id}:${event.sequence}:${event.type}`));
          const fresh = newTaskEvents.filter((event) => {
            const key = event.id ?? `${event.task_id}:${event.sequence}:${event.type}`;
            if (known.has(key)) return false;
            known.add(key);
            return true;
          });
          return [...previous, ...fresh].slice(-3000);
        });
        if (t3Response.ok) {
          const t3 = await t3Response.json();
          setT3Runs(Array.isArray(t3?.runs) ? t3.runs : []);
          setT3Subagents(Array.isArray(t3?.subagents) ? t3.subagents : []);
        }
        const auditResponse = await fetch(`${API}/api/audit?limit=500`, {
          credentials: "include",
        });
        const auditData = await auditResponse.json().catch(() => ({}));
        if (!auditResponse.ok)
          throw new Error(
            auditData?.detail || "Pair this browser to view the persisted host event feed.",
          );
        if (alive) {
          setAuditEvents(Array.isArray(auditData?.events) ? auditData.events : []);
          setAuditMessage(null);
        }
      } catch (e) {
        if (alive)
          setAuditMessage(
            e instanceof Error ? e.message : "The persisted host event feed is unavailable",
          );
      }
    };
    void load();
    const timer = setInterval(() => void load(), 2000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);
  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const response = await fetch(`${API}/api/activity/actions?limit=300`, {
          credentials: "include",
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok)
          throw new Error(data?.detail || "The user / device log is unavailable");
        if (alive) {
          setUserActions(Array.isArray(data?.actions) ? data.actions : []);
          setActionMessage(null);
        }
      } catch (e) {
        if (alive)
          setActionMessage(
            e instanceof Error ? e.message : "The user / device log is unavailable",
          );
      }
    };
    void load();
    const timer = setInterval(() => void load(), 5000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);
  const selectedTasks = remoteTasks.filter((task) => f === "all" || task.agent_id === f);
  const taskLines = selectedTasks.flatMap((task, taskIndex) => {
    const agent = remoteAgents.find((item) => item.id === task.agent_id);
    const prefix = `[${agent?.name ?? task.agent_id}]`;
    const entries: { id: number; kind: "info" | "ok" | "err" | "step"; text: string; t: number }[] =
      [
        {
          id: taskIndex * 100 + 1,
          kind: "info",
          text: `${prefix} ${task.status.toUpperCase()} · ${task.prompt}`,
          t: new Date(task.created_at).getTime(),
        },
      ];
    for (const [i, step] of (task.plan ?? []).entries())
      entries.push({
        id: taskIndex * 100 + 2 + i,
        kind: "step",
        text: `${prefix} plan ${i + 1}: ${step}`,
        t: new Date(task.created_at).getTime(),
      });
    if (task.result)
      entries.push({
        id: taskIndex * 100 + 50,
        kind: "ok",
        text: `${prefix} result: ${task.result}`,
        t: new Date(task.updated_at).getTime(),
      });
    if (task.error)
      entries.push({
        id: taskIndex * 100 + 51,
        kind: "err",
        text: `${prefix} error: ${task.error}`,
        t: new Date(task.updated_at).getTime(),
      });
    return entries;
  });
  const lines = [
    ...taskLines,
    ...t3Runs.map((run, index) => ({
      id: 10000 + index,
      kind: run.status.toLowerCase() === "completed" ? ("ok" as const) : ("info" as const),
      text: `[T3/${run.provider}] ${run.status} · coding-agent run ${run.run_id}`,
      t: new Date(run.completed_at ?? run.requested_at).getTime(),
    })),
    ...t3Subagents.map((agent, index) => ({
      id: 20000 + index,
      kind: "step" as const,
      text: `[T3/${agent.provider}] delegated agent ${agent.status} · ${agent.subagent_id}`,
      t: new Date(agent.updated_at).getTime(),
    })),
  ].sort((a, b) => a.t - b.t);
  const [mode, setMode] = useState<"Output" | "Events" | "UserDevice">("Output");
  const MODE_LABELS: Record<typeof mode, string> = {
    Output: "Output",
    Events: "Events",
    UserDevice: "User / Device",
  };
  const ACTION_CATEGORIES = ["all", "access", "auth", "agents", "tasks", "tools", "invites", "devices", "settings", "data"];
  const shownActions = userActions.filter(
    (item) => actionCategory === "all" || item.category === actionCategory,
  );
  const selectedTaskIds = new Set(selectedTasks.map((task) => task.id));
  const activityEvents = remoteTaskEvents
    .filter((event) => event.task_id && selectedTaskIds.has(event.task_id))
    .map((event, index) => {
      const task = selectedTasks.find((item) => item.id === event.task_id);
      const agent = remoteAgents.find((item) => item.id === task?.agent_id);
      const payload = event.payload ?? {};
      const type = event.type.replace(/^task\./, "").replaceAll(".", " ");
      const value = payload["text"] ?? payload["error"] ?? payload["result"] ?? payload["message"];
      const detail = typeof value === "string" ? value : value === undefined ? type : JSON.stringify(value, null, 2);
      const status = event.type === "task.progress" ? "model output" : event.type === "task.thinking" ? "model activity" : type;
      const kind = /failed|error|cancelled|rejected/.test(event.type) ? "err" as const : /completed/.test(event.type) ? "ok" as const : event.type === "task.thinking" ? "step" as const : "info" as const;
      return {
        id: event.id ?? `${event.task_id}-${event.sequence ?? index}-${event.type}`,
        kind,
        text: detail,
        t: event.created_at ? new Date(event.created_at).getTime() : new Date(task?.updated_at ?? Date.now()).getTime(),
        agent: typeof payload["agent"] === "string" ? payload["agent"] : agent?.name ?? task?.agent_id ?? "Agent",
        status,
        taskId: event.task_id ?? "",
      };
    })
    .sort((a, b) => b.t - a.t);
  const tasksWithEvents = new Set(activityEvents.map((event) => event.taskId));
  const events = [
    ...activityEvents,
    ...selectedTasks.filter((task) => !tasksWithEvents.has(task.id)).map((task) => ({
      id: `${task.id}-status-fallback`,
      kind: task.status === "failed" ? "err" as const : task.status === "completed" ? "ok" as const : "info" as const,
      text: task.status === "running"
        ? "The task is running, but no model progress event has arrived yet."
        : `Current task state: ${task.status}. No streamed detail is available yet.`,
      t: new Date(task.updated_at ?? task.created_at).getTime(),
      agent: remoteAgents.find((item) => item.id === task.agent_id)?.name ?? task.agent_id,
      status: task.status,
      taskId: task.id,
    })),
  ].sort((a, b) => b.t - a.t);
  const activeTask = selectedTasks.find((task) => ["running", "routing", "queued", "awaiting_approval"].includes(task.status));
  const activeTaskEvent = activeTask ? events.find((event) => event.taskId === activeTask.id) : undefined;
  const activeSeconds = activeTask ? Math.max(0, Math.floor((Date.now() - new Date(activeTask.created_at).getTime()) / 1000)) : 0;
  const activeDuration = activeSeconds >= 3600
    ? `${Math.floor(activeSeconds / 3600)}h ${Math.floor((activeSeconds % 3600) / 60)}m`
    : activeSeconds >= 60 ? `${Math.floor(activeSeconds / 60)}m ${activeSeconds % 60}s` : `${activeSeconds}s`;
  return (
    <section className="flex min-h-0 flex-1 flex-col border border-border p-4">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex gap-1 rounded-full bg-card p-1">
          {(["Output", "Events", "UserDevice"] as const).map((m) => (
            <DeckButton
              key={m}
              onClick={() => setMode(m)}
              className={cn(
                "h-11 rounded-full px-5 text-sm",
                mode === m
                  ? "bg-foreground font-semibold text-background"
                  : "text-muted-foreground",
              )}
            >
              {MODE_LABELS[m]}
            </DeckButton>
          ))}
        </div>
        {mode === "Events" && (
          <span className="font-mono text-[11px] text-muted-foreground">
            TASK LIFECYCLE · LIVE BACKEND STATE
          </span>
        )}
        {mode === "UserDevice" && (
          <span className="font-mono text-[11px] text-muted-foreground">
            SIGN-INS · AGENT BUILDS · SWARM · TASKS · TOOLS · INVITES · NO CLICKS
          </span>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        {mode === "UserDevice"
          ? ACTION_CATEGORIES.map((category) => (
              <DeckButton
                key={category}
                onClick={() => setActionCategory(category)}
                className={cn(
                  pill,
                  "capitalize",
                  actionCategory === category ? "bg-foreground text-background" : "bg-card-2",
                )}
              >
                {category}
              </DeckButton>
            ))
          : ["all", ...remoteAgents.map((g) => g.id)].map((id) => (
              <DeckButton
                key={id}
                onClick={() => setF(id)}
                className={cn(
                  pill,
                  "capitalize",
                  f === id ? "bg-foreground text-background" : "bg-card-2",
                )}
              >
                {id}
              </DeckButton>
            ))}
        <span className="ml-auto self-center font-mono text-[11px] text-muted-foreground">
          {mode === "UserDevice"
            ? `${shownActions.length} actions · tenant-scoped`
            : `${remoteTasks.length} tasks · ${t3Runs.length} T3 runs · ${auditEvents.length} persisted events`}
        </span>
      </div>
      {mode === "Output" ? (
        <Terminal logs={lines} live={!s.paused} className="mt-4 min-h-96 flex-1" />
      ) : mode === "UserDevice" ? (
        <div className="mt-4 min-h-96 flex-1 overflow-y-auto">
          <div className="mb-2 font-mono text-[11px] text-muted-foreground">
            USER / DEVICE LOGS · meaningful actions only · newest first
          </div>
          {actionMessage && (
            <div className="mb-3 border border-border bg-background p-3 text-sm text-muted-foreground">
              {actionMessage}
            </div>
          )}
          {!shownActions.length ? (
            <div className="grid h-60 place-items-center text-sm text-muted-foreground">
              No user or device actions recorded yet.
            </div>
          ) : (
            <div className="space-y-1">
              {shownActions.map((item) => (
                <details key={item.id} className="border-b border-border/70 py-1">
                  <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-3 gap-y-1 py-2 text-xs">
                    <span className="shrink-0 font-mono text-[10px] uppercase text-muted-foreground">
                      {item.category}
                    </span>
                    <span className="font-sans font-semibold">{item.action}</span>
                    {item.target && <span className="max-w-[35%] truncate text-muted-foreground">{item.target}</span>}
                    {item.outcome && item.outcome !== "ok" && (
                      <span className="shrink-0 uppercase text-destructive">{item.outcome}</span>
                    )}
                    <span className="ml-auto shrink-0 text-[10px] text-muted-foreground">
                      {new Date(item.created_at).toLocaleString([], { month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" })}
                    </span>
                    <span className="basis-full truncate text-muted-foreground">
                      {item.user_email || "local owner"} · {item.user_agent ? item.user_agent.slice(0, 60) : "unknown device"}
                    </span>
                  </summary>
                  <div className="space-y-1 pb-3 pl-2 font-mono text-[11px] text-muted-foreground">
                    <p>tenant: {item.detail?.["tenant"] ? String(item.detail["tenant"]) : "current"}</p>
                    <p>ip: {item.ip || "hidden"} · source: {item.source || "api"} · role: {item.role || "user"}</p>
                    <pre className="whitespace-pre-wrap break-words text-foreground">{JSON.stringify(item.detail ?? {}, null, 2)}</pre>
                  </div>
                </details>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="mt-4 min-h-96 flex-1 overflow-y-auto">
          {activeTask && <div className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1 border border-primary/30 bg-primary/5 px-3 py-2 font-mono text-xs" role="status" aria-live="polite">
            <span className="font-semibold text-primary">{activeTask.status === "awaiting_approval" ? "WAITING FOR APPROVAL" : `WORKING · ${activeDuration}`}</span>
            <span className="font-sans">{remoteAgents.find((item) => item.id === activeTask.agent_id)?.name ?? activeTask.agent_id}</span>
            <span className="text-muted-foreground">{activeTaskEvent?.status ?? "waiting for first activity update"}</span>
          </div>}
          <div className="mb-2 font-mono text-[11px] text-muted-foreground">
            LIVE TASK ACTIVITY · {events.length} updates · newest first · tap an update for details
          </div>
          {events.length === 0 ? (
            <div className="grid h-60 place-items-center text-sm text-muted-foreground">
              No backend task events are available for this filter.
            </div>
          ) : (
            <div className="space-y-1">
              {events.map((e) => {
                const task = selectedTasks.find((item) => item.id === e.taskId);
                const preview = e.text.replace(/\s+/g, " ").trim();
                return <details key={e.id} className="border-b border-border/70 py-1">
                  <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-3 gap-y-1 py-2 text-xs">
                    <span className="max-w-[45%] truncate font-sans font-semibold">{e.agent}</span>
                    <span className={cn("shrink-0 uppercase", e.kind === "err" ? "text-destructive" : e.kind === "ok" ? "text-success" : "text-primary")}>{e.status}</span>
                    <span className="ml-auto shrink-0 text-[10px] text-muted-foreground">{new Date(e.t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</span>
                    <span className="basis-full truncate text-muted-foreground">{preview}</span>
                  </summary>
                  <div className="space-y-1 pb-3 pl-2 text-xs">
                    {task && <p className="font-sans text-muted-foreground">Task: {task.prompt}</p>}
                    <p className="whitespace-pre-wrap break-words text-foreground">{e.text}</p>
                  </div>
                </details>;
              })}
            </div>
          )}
          <div className="mt-6 border-t border-border pt-4">
            <div className="mb-2 font-mono text-[11px] text-muted-foreground">
              PERSISTED WINDOWS-HOST EVENTS · {auditEvents.length} shown
            </div>
            {auditMessage && (
              <div className="mb-3 border border-border bg-background p-3 text-sm text-muted-foreground">
                {auditMessage}
              </div>
            )}
            {auditEvents.length > 0 && (
              <table className="w-full font-mono text-xs">
                <tbody>
                  {auditEvents.map((event) => (
                    <tr key={event.id} className="border-b border-border">
                      <td className="py-3 pr-3 text-muted-foreground">
                        {new Date(event.created_at).toLocaleString([], {
                          month: "short",
                          day: "2-digit",
                          hour: "2-digit",
                          minute: "2-digit",
                          second: "2-digit",
                        })}
                      </td>
                      <td className="pr-3 font-sans font-semibold">{event.type}</td>
                      <td className="pr-3 text-muted-foreground">{event.task_id}</td>
                      <td className="text-muted-foreground">
                        {String(
                          event.payload?.["text"] ??
                            event.payload?.["error"] ??
                            event.payload?.["result"] ??
                            "event recorded",
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

type WorkProject = { id: string; name: string; root: string; active: number; created_at: string };
type WorkEntry = {
  id: string;
  project_id: string;
  note: string;
  started_at: string;
  ended_at: string | null;
  minutes: number | null;
};

function WorkView() {
  const [projects, setProjects] = useState<WorkProject[]>([]);
  const [entries, setEntries] = useState<WorkEntry[]>([]);
  const [name, setName] = useState("");
  const [root, setRoot] = useState("");
  const [note, setNote] = useState("");
  const [selected, setSelected] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [p, e] = await Promise.all([
        fetch(`${API}/api/work/projects`),
        fetch(`${API}/api/work/entries`),
      ]);
      const pd = await p.json();
      const ed = await e.json();
      if (!p.ok || !e.ok) throw new Error(pd?.detail || ed?.detail || "Work data is unavailable");
      const next = Array.isArray(pd?.projects) ? pd.projects : [];
      setProjects(next);
      setEntries(Array.isArray(ed?.entries) ? ed.entries : []);
      if (!selected && next[0]) setSelected(next[0].id);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Work data is unavailable");
    }
  }, [selected]);
  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 5000);
    return () => clearInterval(timer);
  }, [load]);

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    try {
      const r = await fetch(`${API}/api/work/projects`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, root }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "Could not create project");
      setName("");
      setRoot("");
      setSelected(d.id);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not create project");
    } finally {
      setBusy(false);
    }
  };

  const active = entries.find((entry) => !entry.ended_at) ?? null;
  const timerProject = projects.find((project) => project.id === selected) ?? projects[0] ?? null;
  const toggleTimer = async () => {
    setBusy(true);
    try {
      const r = active
        ? await fetch(`${API}/api/work/entries/${active.id}/stop`, { method: "POST" })
        : timerProject
          ? await fetch(`${API}/api/work/projects/${timerProject.id}/timer`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ note }),
            })
          : null;
      if (!r) throw new Error("Create a project before starting a timer");
      const d = await r.json();
      if (!r.ok) throw new Error(d?.detail || "Timer action failed");
      setNote("");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Timer action failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
      {error && (
        <div className="border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">
          {error}
        </div>
      )}
      <WorkTasks />
      <div className="grid gap-4 @5xl:grid-cols-[minmax(0,1fr)_minmax(20rem,28rem)]">
        <div className="border border-border bg-card p-5">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
                PROJECTS
              </div>
              <div className="mt-1 text-sm text-muted-foreground">
                Persistent projects stored on this Windows host.
              </div>
            </div>
            <span className="font-mono text-xs text-muted-foreground">{projects.length} real</span>
          </div>
          <div className="space-y-2">
            {projects.map((project) => (
              <DeckButton
                key={project.id}
                onClick={() => setSelected(project.id)}
                className={cn(
                  "flex w-full items-start justify-between border p-3 text-left",
                  selected === project.id
                    ? "border-primary bg-primary/10"
                    : "border-border bg-background",
                )}
              >
                <span>
                  <span className="block font-semibold">{project.name}</span>
                  <span className="mt-1 block truncate font-mono text-[11px] text-muted-foreground">
                    {project.root || "No root folder recorded"}
                  </span>
                </span>
                <span className="font-mono text-[10px] text-muted-foreground">
                  {project.active ? "ACTIVE" : "INACTIVE"}
                </span>
              </DeckButton>
            ))}
            {!projects.length && (
              <div className="border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
                No projects have been recorded yet.
              </div>
            )}
          </div>
        </div>
        <form onSubmit={create} className="border border-border bg-card p-5">
          <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
            ADD PROJECT
          </div>
          <div className="mt-4 space-y-3">
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Project name"
              className="h-11 w-full border border-border bg-background px-3 text-sm outline-none focus:border-primary"
            />
            <input
              value={root}
              onChange={(e) => setRoot(e.target.value)}
              placeholder="Windows root path (optional)"
              className="h-11 w-full border border-border bg-background px-3 font-mono text-xs outline-none focus:border-primary"
            />
            <DeckButton
              disabled={busy || !name.trim()}
              className={cn(pill, "w-full bg-primary text-primary-foreground")}
            >
              Create project
            </DeckButton>
          </div>
        </form>
      </div>
      <div className="border border-border bg-card p-5">
        <div className="flex flex-wrap items-center gap-3">
          <div>
            <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
              WORK TIMER
            </div>
            <div className="mt-1 text-sm text-muted-foreground">
              {active
                ? `Running on ${projects.find((p) => p.id === active.project_id)?.name ?? active.project_id}`
                : "No timer is running."}
            </div>
          </div>
          <select
            value={selected}
            onChange={(e) => setSelected(e.target.value)}
            className="ml-auto h-11 min-w-48 border border-border bg-background px-3 text-sm"
            disabled={!!active}
          >
            <option value="">Select project</option>
            {projects.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </select>
          <input
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="What are you working on?"
            className="h-11 min-w-56 flex-1 border border-border bg-background px-3 text-sm"
            disabled={!!active}
          />
          <DeckButton
            onClick={() => void toggleTimer()}
            disabled={busy || (!active && !timerProject)}
            className={cn(
              pill,
              active
                ? "bg-destructive text-destructive-foreground"
                : "bg-primary text-primary-foreground",
            )}
          >
            {active ? "Stop timer" : "Start timer"}
          </DeckButton>
        </div>
      </div>
      <div className="border border-border bg-card p-5">
        <div className="mb-3 font-mono text-[11px] tracking-widest text-muted-foreground">
          RECENT TIME ENTRIES
        </div>
        <div className="space-y-2">
          {entries.slice(0, 20).map((entry) => (
            <div
              key={entry.id}
              className="flex flex-wrap items-center gap-3 border-b border-border py-2 text-sm"
            >
              <span className="font-semibold">
                {projects.find((p) => p.id === entry.project_id)?.name ?? entry.project_id}
              </span>
              <span className="text-muted-foreground">{entry.note || "Unlabelled session"}</span>
              <span className="ml-auto font-mono text-xs text-muted-foreground">
                {entry.minutes != null ? `${entry.minutes} min` : "running"}
              </span>
            </div>
          ))}
          {!entries.length && (
            <div className="text-sm text-muted-foreground">No work entries recorded yet.</div>
          )}
        </div>
      </div>
    </section>
  );
}

type ReviewTask = {
  id: string;
  prompt: string;
  agent_id: string;
  status: string;
  reason?: string | null;
  plan?: string[];
  tool_proposal?: {
    tool?: string;
    arguments?: Record<string, unknown>;
    explanation?: string;
  } | null;
  created_at: string;
};

function ReviewView() {
  const [tasks, setTasks] = useState<ReviewTask[]>([]);
  const [agents, setAgents] = useState<{ id: string; name: string }[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      const [tasksResponse, agentsResponse] = await Promise.all([
        fetch(`${API}/api/tasks`),
        fetch(`${API}/api/agents`),
      ]);
      const taskData = await tasksResponse.json();
      const agentData = await agentsResponse.json();
      if (!tasksResponse.ok) throw new Error(taskData?.detail || "Could not load review tasks");
      setTasks(
        (Array.isArray(taskData) ? taskData : []).filter(
          (task: ReviewTask) => task.status === "awaiting_approval",
        ),
      );
      setAgents(Array.isArray(agentData) ? agentData : []);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load review tasks");
    }
  }, []);
  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 1500);
    return () => clearInterval(timer);
  }, [load]);
  const decide = async (task: ReviewTask, approved: boolean) => {
    setBusy(task.id);
    try {
      const response = await fetch(`${API}/api/tasks/${task.id}/approval`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approved }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || "Approval decision failed");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approval decision failed");
    } finally {
      setBusy(null);
    }
  };
  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
      {error && (
        <div className="border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">
          {error}
        </div>
      )}
      <div className="border border-border bg-card p-5">
        <div className="flex items-center justify-between">
          <div>
            <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
              PENDING REVIEW
            </div>
            <div className="mt-1 text-sm text-muted-foreground">
              Only live backend actions that require explicit approval appear here.
            </div>
          </div>
          <span className="font-mono text-xs text-muted-foreground">{tasks.length} pending</span>
        </div>
      </div>
      {!tasks.length ? (
        <div className="grid min-h-64 place-items-center border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
          No actions are waiting for approval.
        </div>
      ) : (
        <div className="space-y-3">
          {tasks.map((task) => {
            const proposal = task.tool_proposal;
            const agent = agents.find((item) => item.id === task.agent_id);
            return (
              <article key={task.id} className="border border-primary/50 bg-card p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="font-mono text-[11px] uppercase tracking-widest text-primary">
                      {proposal?.tool ?? "Action"}
                    </div>
                    <h2 className="mt-2 text-lg font-semibold">{task.prompt}</h2>
                    <p className="mt-1 text-sm text-muted-foreground">
                      {agent?.name ?? task.agent_id} ·{" "}
                      {task.reason ?? "This action changes the local system."}
                    </p>
                  </div>
                  <time className="font-mono text-[11px] text-muted-foreground">
                    {new Date(task.created_at).toLocaleString()}
                  </time>
                </div>
                {proposal?.explanation && (
                  <p className="mt-4 text-sm text-muted-foreground">{proposal.explanation}</p>
                )}
                {proposal?.arguments && (
                  <div className="mt-4 space-y-1 border border-border bg-background p-3 font-mono text-xs">
                    {Object.entries(proposal.arguments).map(([key, value]) => (
                      <div key={key}>
                        <span className="text-muted-foreground">{key}:</span>{" "}
                        {typeof value === "string" ? value : JSON.stringify(value)}
                      </div>
                    ))}
                  </div>
                )}
                {task.plan?.length ? (
                  <ol className="mt-4 list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
                    {task.plan.map((step) => (
                      <li key={step}>{step}</li>
                    ))}
                  </ol>
                ) : null}
                <div className="mt-5 flex flex-wrap gap-2">
                  <DeckButton
                    disabled={busy === task.id}
                    onClick={() => void decide(task, false)}
                    className={cn(pill, "border border-border bg-background")}
                  >
                    Reject
                  </DeckButton>
                  <DeckButton
                    disabled={busy === task.id}
                    onClick={() => void decide(task, true)}
                    className={cn(pill, "bg-primary text-primary-foreground")}
                  >
                    {busy === task.id ? "Working…" : "Approve action"}
                  </DeckButton>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}

function Constellation({
  s,
  d,
  ask,
  stop,
}: {
  s: State;
  d: D;
  ask: (id: string) => void;
  stop: (id: string) => void;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const W = 1000,
    H = 520,
    cx = W / 2,
    cy = H / 2;
  const nodes = s.agents.map((g, i) => {
    const a = -Math.PI / 2 + (i / s.agents.length) * Math.PI * 2;
    return { g, x: cx + Math.cos(a) * 330, y: cy + Math.sin(a) * 190 };
  });
  const g = s.agents.find((x) => x.id === open);
  return (
    <section className="dotgrid relative min-h-[28rem] flex-1 overflow-hidden border border-border bg-card/40">
      <div className="absolute left-5 top-4 font-mono text-[11px] tracking-widest text-muted-foreground">
        CONSTELLATION · {s.agents.length} SUB-AGENTS · TAP A NODE
      </div>
      <div className="absolute right-5 top-4 flex gap-4 font-mono text-[11px] text-muted-foreground">
        <span>
          <span className="text-cyan">━</span> dispatch
        </span>
        <span>
          <span className="text-primary">━</span> report
        </span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-full w-full">
        {nodes.map(({ g, x, y }) => {
          const live = isLive(g, s);
          const path = `M${cx},${cy} L${x},${y}`;
          return (
            <g key={g.id}>
              <path
                d={path}
                stroke={live ? "var(--cyan)" : "var(--border)"}
                strokeWidth="2"
                strokeDasharray="2 6"
                fill="none"
                opacity={live ? 0.9 : 0.6}
              />
              {live && (
                <>
                  <circle r="5" fill="var(--cyan)">
                    <animateMotion dur="2.4s" repeatCount="indefinite" path={path} />
                  </circle>
                  <circle r="4" fill="var(--primary)">
                    <animateMotion
                      dur="3.1s"
                      repeatCount="indefinite"
                      path={`M${x},${y} L${cx},${cy}`}
                    />
                  </circle>
                </>
              )}
              {g.prompt && (
                <circle cx={x} cy={y} r="52" fill="none" stroke="var(--primary)" strokeWidth="2">
                  <animate
                    attributeName="r"
                    values="44;60;44"
                    dur="1.6s"
                    repeatCount="indefinite"
                  />
                  <animate
                    attributeName="opacity"
                    values="1;0;1"
                    dur="1.6s"
                    repeatCount="indefinite"
                  />
                </circle>
              )}
              <g onClick={() => setOpen(g.id)} className="cursor-pointer">
                <circle
                  cx={x}
                  cy={y}
                  r="42"
                  fill="var(--card)"
                  stroke={open === g.id ? "var(--primary)" : "var(--border)"}
                  strokeWidth="3"
                />
                <clipPath id={`cp-${g.id}`}>
                  <circle cx={x} cy={y} r="34" />
                </clipPath>
                <image
                  href={g.avatar}
                  x={x - 34}
                  y={y - 34}
                  width="68"
                  height="68"
                  clipPath={`url(#cp-${g.id})`}
                  preserveAspectRatio="xMidYMid slice"
                />
                <text
                  x={x}
                  y={y + 64}
                  textAnchor="middle"
                  fill="var(--foreground)"
                  fontSize="16"
                  fontWeight="600"
                >
                  {g.name}
                </text>
                <text
                  x={x}
                  y={y + 82}
                  textAnchor="middle"
                  fill="var(--muted-foreground)"
                  fontSize="11"
                  fontFamily="JetBrains Mono"
                >
                  {g.status === "EXEC" ? `EXEC // ${g.tool}` : g.status}
                </text>
              </g>
            </g>
          );
        })}
        <circle
          cx={cx}
          cy={cy}
          r="58"
          fill="none"
          stroke="var(--primary)"
          strokeDasharray="2 5"
          strokeWidth="2"
        />
        <circle cx={cx} cy={cy} r="44" fill="var(--primary)" />
        <text
          x={cx}
          y={cy + 6}
          textAnchor="middle"
          fill="var(--primary-foreground)"
          fontSize="18"
          fontWeight="700"
        >
          ◐ Hive
        </text>
        <text
          x={cx}
          y={cy + 82}
          textAnchor="middle"
          fill="var(--muted-foreground)"
          fontSize="11"
          fontFamily="JetBrains Mono"
        >
          COORDINATOR
        </text>
      </svg>
      <Sheet open={!!g} onOpenChange={(o) => !o && setOpen(null)}>
        <SheetContent className="flex w-full flex-col border-border bg-background sm:max-w-md">
          {g && (
            <>
              <SheetHeader>
                <SheetTitle className="flex items-center gap-3">
                  <img src={g.avatar} alt="" className="h-10 w-10 rounded-full object-cover" />
                  {g.name} <StatusBadge g={g} />
                </SheetTitle>
                <SheetDescription className="font-mono text-xs">
                  hive → {g.id} · {g.task}
                </SheetDescription>
              </SheetHeader>
              <Terminal
                logs={g.logs}
                live={isLive(g, s)}
                className="min-h-0 flex-1 rounded-2xl bg-card p-3"
              />
              <div className="grid grid-cols-3 gap-2">
                <DeckButton
                  onClick={() => d({ type: "toggle", id: g.id, at: Date.now() })}
                  disabled={g.status === "IDLE"}
                  className={cn(pill, "h-12 bg-card-2 px-2")}
                >
                  {g.status === "PAUSED" ? "Resume" : "Pause"}
                </DeckButton>
                <DeckButton
                  onClick={() => stop(g.id)}
                  disabled={g.status === "IDLE"}
                  className={cn(pill, "h-12 bg-card-2 px-2 text-destructive")}
                >
                  ■ Stop
                </DeckButton>
                <DeckButton
                  onClick={() => ask(g.id)}
                  className={cn(
                    pill,
                    "h-12 px-2",
                    g.prompt ? "bg-primary text-primary-foreground" : "border border-border",
                  )}
                >
                  Send input
                </DeckButton>
              </div>
            </>
          )}
        </SheetContent>
      </Sheet>
    </section>
  );
}

function DispatchDialog({
  open,
  onOpenChange,
  agents,
  def,
  go,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  agents: BackendAgent[];
  def: string;
  go: (id: string, task: string) => void | Promise<void>;
}) {
  const [id, setId] = useState(def);
  const [task, setTask] = useState("");
  useEffect(() => {
    if (open) {
      setId(def);
      setTask("");
    }
  }, [open, def]);
  const busy = agents.find((g) => g.id === id)?.state === "running";
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="rounded-none border-border bg-card">
        <DialogHeader>
          <DialogTitle>Dispatch task</DialogTitle>
          <DialogDescription>Pick an agent and describe the job.</DialogDescription>
        </DialogHeader>
        <div className="grid grid-cols-3 gap-2">
          {agents.map((g) => (
            <DeckButton
              key={g.id}
              onClick={() => setId(g.id)}
              className={cn(
                "flex flex-col items-center gap-1 rounded-2xl p-3",
                id === g.id ? "bg-primary text-primary-foreground" : "bg-card-2",
              )}
            >
              <span className="grid h-10 w-10 place-items-center rounded-full border border-current font-mono text-xs">
                {g.name.slice(0, 2).toUpperCase()}
              </span>
              <span className="text-sm font-semibold">{g.name}</span>
              <span className="font-mono text-[10px] opacity-70">{g.state}</span>
            </DeckButton>
          ))}
        </div>
        <textarea
          autoFocus
          value={task}
          onChange={(e) => setTask(e.target.value)}
          placeholder="e.g. Rebuild the web container and run e2e tests"
          className="min-h-24 rounded-2xl border border-border bg-background p-3 font-mono text-sm outline-none focus:border-primary"
        />
        {busy && (
          <p className="text-xs text-primary">
            This agent is busy — dispatching will replace its current task.
          </p>
        )}
        <DeckButton
          disabled={!task.trim()}
          onClick={() => {
            go(id, task.trim());
            onOpenChange(false);
          }}
          className={cn(pill, "h-12 bg-primary text-primary-foreground")}
        >
          Dispatch
        </DeckButton>
      </DialogContent>
    </Dialog>
  );
}

function InputDialog({
  agent,
  close,
  send,
}: {
  agent: Agent | null;
  close: () => void;
  send: (id: string, t: string) => void;
}) {
  const [text, setText] = useState("");
  useEffect(() => setText(""), [agent?.id]);
  return (
    <Dialog open={!!agent} onOpenChange={(o) => !o && close()}>
      <DialogContent className="rounded-none border-border bg-card">
        <DialogHeader>
          <DialogTitle>Send input to {agent?.name}</DialogTitle>
          <DialogDescription className="font-mono text-xs">
            {agent?.prompt ??
              "Agent isn't asking for anything — your message is added to its context."}
          </DialogDescription>
        </DialogHeader>
        {agent?.prompt?.includes("yes / no") && (
          <div className="grid grid-cols-2 gap-2">
            <DeckButton
              onClick={() => send(agent.id, "yes")}
              className={cn(pill, "h-12 bg-primary text-primary-foreground")}
            >
              Yes
            </DeckButton>
            <DeckButton onClick={() => send(agent.id, "no")} className={cn(pill, "h-12 bg-card-2")}>
              No
            </DeckButton>
          </div>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (agent && text.trim()) send(agent.id, text.trim());
          }}
          className="flex gap-2"
        >
          <input
            autoFocus
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Type a reply…"
            className="h-12 flex-1 rounded-full border border-border bg-background px-4 font-mono text-sm outline-none focus:border-primary"
          />
          <DeckButton
            disabled={!text.trim()}
            className={cn(pill, "h-12 bg-foreground text-background")}
          >
            Send
          </DeckButton>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function RestartHistory({ c }: { c: Container }) {
  const pending = c.pendingSince !== null || c.state === "restarting" || c.health === "starting";
  return (
    <ol className="h-64 space-y-2 overflow-y-auto">
      {pending && (
        <li className="flex items-center gap-3 rounded-2xl border border-primary p-3 font-mono text-xs text-primary">
          <span className="animate-pulse">●</span>In progress
          {c.pendingSince ? ` · since ${new Date(c.pendingSince).toLocaleTimeString()}` : ""}
        </li>
      )}
      {c.restartLog.map((e, i) => (
        <li
          key={i}
          className="flex items-center gap-3 rounded-2xl bg-background p-3 font-mono text-xs"
        >
          <span
            className={cn(
              "rounded-full border px-2 py-0.5 text-[10px]",
              e.ok ? "border-success text-success" : "border-destructive text-destructive",
            )}
          >
            {e.ok ? "SUCCESS" : "FAILED"}
          </span>
          <span className="text-muted-foreground">{e.detail}</span>
          <time className="ml-auto text-muted-foreground">
            {new Date(e.at).toLocaleString([], {
              month: "short",
              day: "2-digit",
              hour: "2-digit",
              minute: "2-digit",
              second: "2-digit",
            })}
          </time>
        </li>
      ))}
      {!pending && c.restartLog.length === 0 && (
        <li className="grid h-full place-items-center text-sm text-muted-foreground">
          No restarts since this session started.
        </li>
      )}
    </ol>
  );
}

function ContainerDialog({
  c,
  close,
  d,
  tick,
}: {
  c: Container | null;
  close: () => void;
  d: D;
  tick: number;
}) {
  const [armed, setArmed] = useState(false);
  const [view, setView] = useState<"Logs" | "Restarts">("Logs");
  useEffect(() => setArmed(false), [c?.id]);
  return (
    <Dialog open={!!c} onOpenChange={(o) => !o && close()}>
      <DialogContent className="rounded-none border-border bg-card">
        {c && (
          <>
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                {c.name}
                <span
                  className={cn(
                    "rounded-full border px-2 py-0.5 font-mono text-[11px]",
                    c.state === "running"
                      ? "border-success text-success"
                      : c.state === "restarting"
                        ? "border-primary text-primary"
                        : "border-border text-muted-foreground",
                  )}
                >
                  {c.state}
                </span>
              </DialogTitle>
              <div className="flex flex-wrap items-center gap-2">
                <HealthBadge c={c} />
                <span className="font-mono text-[11px] text-muted-foreground">
                  ↻ {c.restarts} restarts ·{" "}
                  {c.lastRestart === null
                    ? "never restarted"
                    : `last restart ${Math.max(0, Math.round((tick - c.lastRestart) * 1.3))}s ago`}
                </span>
              </div>
              <DialogDescription className="font-mono text-xs">
                {c.image} · up {Math.floor(c.uptime / 3600)}h {Math.floor((c.uptime % 3600) / 60)}m
              </DialogDescription>
            </DialogHeader>
            <div className="grid grid-cols-3 gap-2 font-mono text-sm">
              <div className="rounded-2xl bg-card-2 p-3">
                <div className="text-[11px] text-muted-foreground">CPU</div>
                {c.cpu}%
              </div>
              <div className="rounded-2xl bg-card-2 p-3">
                <div className="text-[11px] text-muted-foreground">MEM</div>
                {c.mem}M
              </div>
              <div className="rounded-2xl bg-card-2 p-3">
                <div className="text-[11px] text-muted-foreground">PORTS</div>
                {c.ports.join(", ")}
              </div>
            </div>
            <div className="flex gap-1 rounded-full bg-background p-1">
              {(["Logs", "Restarts"] as const).map((v) => (
                <DeckButton
                  key={v}
                  onClick={() => setView(v)}
                  className={cn(
                    "h-11 flex-1 rounded-full text-sm",
                    view === v
                      ? "bg-foreground font-semibold text-background"
                      : "text-muted-foreground",
                  )}
                >
                  {v}
                  {v === "Restarts" ? ` · ${c.restartLog.length}` : ""}
                </DeckButton>
              ))}
            </div>
            {view === "Logs" ? <ContainerLog lines={c.logs} /> : <RestartHistory c={c} />}
            <div className="grid grid-cols-2 gap-2">
              <DeckButton
                disabled={c.state !== "running" || c.health === "starting"}
                onClick={() => {
                  if (!armed) return setArmed(true);
                  setArmed(false);
                  d({ type: "containerRestart", id: c.id, at: Date.now() });
                  toast(`Restarting ${c.name}…`);
                }}
                className={cn(
                  pill,
                  "h-12",
                  armed
                    ? "bg-destructive text-destructive-foreground"
                    : "bg-primary text-primary-foreground",
                )}
              >
                {c.state === "restarting" || c.health === "starting"
                  ? "Restarting…"
                  : armed
                    ? "Tap again to restart"
                    : "Restart"}
              </DeckButton>
              <DeckButton
                disabled={c.state === "restarting"}
                onClick={() => d({ type: "containerToggle", id: c.id })}
                className={cn(pill, "h-12 bg-card-2")}
              >
                {c.state === "stopped" ? "Start" : "Stop"}
              </DeckButton>
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
