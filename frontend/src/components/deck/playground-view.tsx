import { useEffect, useMemo, useRef, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, LoaderCircle, Pause, Play, Plus, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { TraceNode } from "@/components/ui/ai-thinking-and-tool-calls";
import { Markdown } from "@/components/ui/markdown";
import { OrbComposer } from "@/components/ui/orb-composer";
import { commandCentreApi } from "@/lib/command-centre-api";
import { identityHeaders } from "@/lib/identity";
import { captureVoice } from "@/lib/voice-capture";
import { Mascot } from "@/components/ui/mascot";
import { BrowserView } from "@/components/deck/browser-view";
import { TraceGantt, type TimedTraceNode } from "@/components/deck/trace-gantt";
import { AGENTS as CREW } from "@/lib/mascot-agents";
import { deletePlaygroundChat, loadPlaygroundChat, savePlaygroundChat } from "@/lib/playground-persistence";

const API = commandCentreApi();
const LAST_AGENT_KEY = "hivedeck.playground.agent";
// Session-local transcript cache (7761 build): repaint instantly on revisit.
const messageCache = new Map<string, Msg[]>();

type Agent = { id: string; name: string; kind: string; description?: string; state?: string; enabled?: boolean };
type AgentConfig = { id: string; name: string; description: string; instructions: string; model: string; provider: string; kind?: string; models?: string[]; tools: string[]; enabled: boolean };
type Msg = { role: "user" | "assistant"; text: string; trace?: TraceNode[] };
type Conversation = { agent_id: string; count: number; updated_at: string; last_text: string };
type ProviderInfo = { models?: string[]; default_model?: string };

function mascotFor(agentId: string): string {
  let h = 0;
  for (const ch of agentId) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return CREW[h % CREW.length]?.id || "coder";
}

async function j(method: string, path: string, body?: any) {
  const init: RequestInit = { method, credentials: "include" };
  if (body !== undefined) { init.headers = { "Content-Type": "application/json" }; init.body = JSON.stringify(body); }
  const res = await fetch(`${API}${path}`, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((data as any)?.detail || (data as any)?.error || `Request failed (${res.status})`);
  return data;
}

function mapEvents(events: any[], prompt: string, agentName: string): TimedTraceNode[] {
  const nodes: TimedTraceNode[] = [
    { id: "prompt", type: "step", title: "Request", detail: prompt, status: "completed" },
    { id: "agent", type: "step", title: `Agent: ${agentName}`, status: "completed" },
  ];
  for (const [i, e] of events.entries()) {
    const p = (e && typeof e.payload === "object" && e.payload) || {};
    const snap = (p.snapshot && typeof p.snapshot === "object" && p.snapshot) || {};
    const type = String(e?.type || "task.step");
    const text = typeof p.text === "string" ? p.text : "";
    let node: TraceNode = { id: `e${i}-${type}`, type: "step", title: type.replace(/^task\./, "").replaceAll(".", " "), detail: text, status: "completed" };
    if (type === "task.routing") node = { ...node, type: "reasoning", title: "Routing the request", detail: text || snap.reason || "" };
    else if (type === "task.thinking") node = { ...node, type: "reasoning", title: "Model thinking", detail: text };
    else if (type === "task.route_selected") node = { ...node, title: text || "Agent selected", detail: snap.reason || "" };
    else if (type === "task.progress") node = { ...node, type: "output", title: p.agent ? `${p.agent} output` : "Agent output", detail: text };
    else if (type === "task.brain_context") node = { ...node, type: "reasoning", title: "Second Brain context attached", detail: typeof p.context === "string" ? p.context : text };
    else if (type === "task.brain_reuse") node = { ...node, type: "reasoning", title: "Reusing similar completed work", detail: typeof p.context === "string" ? p.context : text };
    else if (type === "task.trace") {
      const tr = (p.trace && typeof p.trace === "object" && p.trace) || {};
      node = { ...node, type: tr.kind === "tool" ? "tool" : tr.kind === "reasoning" ? "reasoning" : "step", title: String(tr.title || text || "T3 activity"), detail: String(tr.detail || text || ""), status: "completed" };
    }
    else if (type === "task.awaiting_approval") node = { ...node, title: "Waiting for approval", detail: text };
    else if (type === "task.completed") node = { ...node, type: "done", title: "Completed", detail: "" };
    else if (type === "task.failed" || type === "task.cancelled") node = { ...node, type: "error", title: type.replace("task.", ""), detail: String(p.error || text || "") };
    else node = { ...node, type: "tool", title: type.replace(/^task\./, "").replaceAll(".", " "), detail: text };
    if (type === "task.started" || type === "task.routing") node.status = "running";
    // Dedupe identical consecutive reasoning/tool nodes (T3 sometimes stores
    // the same item twice, which rendered as every step appearing twice).
    const prev = nodes[nodes.length - 1];
    if (prev && prev.type === node.type && prev.title === node.title && (prev.detail || "") === (node.detail || "")) {
      continue;
    }
    nodes.push(node);
  }
  // Attach real event timestamps (backend task_logs record created_at per
  // event) so the Gantt view positions bars by actual elapsed time.
  const times = events.map((e) => Date.parse(String(e?.created_at || "")));
  for (let i = 0; i < events.length; i++) {
    const node = nodes[i + 2];
    if (!node) continue;
    const start = times[i];
    if (Number.isFinite(start)) {
      node.start = start;
      const next = times[i + 1];
      node.end = Number.isFinite(next) && next > start ? next : start + 1000;
    }
  }
  const firstStart = times.find((t) => Number.isFinite(t));
  if (Number.isFinite(firstStart)) {
    for (const node of nodes.slice(0, 2)) {
      node.start = firstStart;
      node.end = firstStart + 1000;
    }
  }
  return nodes;
}

/** Minimal plain trace: one text line per step, no boxes/icons chrome. */
function MinimalTrace({ nodes, label, defaultOpen }: { nodes: TraceNode[]; label?: string; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(Boolean(defaultOpen));
  if (!nodes.length) return null;
  const last = nodes[nodes.length - 1];
  return (
    <div className="text-[11px] leading-5">
      <button type="button" onClick={() => setOpen((v) => !v)} className="text-muted-foreground hover:text-foreground">
        {open ? "▾" : "▸"} {label || "Thinking"} · {nodes.length} step{nodes.length === 1 ? "" : "s"}
        {!open && last?.title ? <span className="text-foreground/70"> — {last.title}</span> : null}
      </button>
      {open && (
        <div className="mt-1 space-y-1">
          {nodes.map((n, i) => (
            <div key={n.id || i}>
              <span className="text-muted-foreground">{n.type === "tool" ? "tool · " : n.type === "reasoning" ? "thinking · " : n.type === "error" ? "error · " : ""}</span>
              <span className="text-foreground/80">{n.title || n.type}</span>
              {n.status === "running" && <span className="text-muted-foreground"> · running</span>}
              {n.detail && <div className="whitespace-pre-wrap text-muted-foreground">{n.detail}</div>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** Map a subagent's T3 title back to a registered agent for its icon. */
function subagentIconAgentId(title: string, agents: { id: string; name: string }[]): string {
  const t = String(title || "").toLowerCase();
  const byName = (frag: string) => agents.find((a) => a.name.toLowerCase().includes(frag))?.id || "";
  if (/proofread/.test(t)) return byName("proofreader") || title;
  if (/design|html|carousel/.test(t)) return byName("carousel") || title;
  if (/research/.test(t)) return byName("researcher") || title;
  if (/write|copy|voice/.test(t)) return byName("voice") || title;
  if (/sentinel|security/.test(t)) return byName("sentinel") || title;
  if (/orchestrat/.test(t)) return byName("orchestrator") || title;
  const exact = agents.find((a) => t.includes(a.name.toLowerCase()) || a.name.toLowerCase().includes(t));
  return exact?.id || title;
}

/** One called subagent in the conversation: its icon + name + status,
 * output collapsed until expanded. */
function SubagentEntry({ sub, iconAgentId, onOpenThread }: { sub: any; iconAgentId: string; onOpenThread?: (threadId: string, title: string) => void }) {
  const [open, setOpen] = useState(false);
  const status = String(sub?.status || "");
  const running = !["completed", "failed", "cancelled", "canceled"].includes(status.toLowerCase());
  return (
    <div className="max-w-[92%] border border-border/60 bg-background/40 p-2 text-[11px]">
      <div className="flex items-center gap-2">
        <button
          type="button"
          className="flex min-w-0 flex-1 items-center gap-2 text-left"
          onClick={() => setOpen((v) => !v)}
          title={sub?.thread_id || ""}
        >
          <Mascot agentId={mascotFor(iconAgentId)} size={20} />
          <span className="truncate font-mono text-[10px] uppercase tracking-widest text-muted-foreground">
            Subagent · {sub?.title || "Subagent"} · {status || "running"}
          </span>
          {sub?.final_text && <span className="ml-auto text-muted-foreground">{open ? "▾" : "▸"}</span>}
        </button>
        {sub?.thread_id && onOpenThread && (
          <button
            type="button"
            className="shrink-0 rounded-md border border-border px-1.5 py-0.5 font-mono text-[9px] text-muted-foreground hover:text-foreground"
            onClick={() => onOpenThread(String(sub.thread_id), String(sub.title || "Subagent"))}
          >
            Open ↗
          </button>
        )}
      </div>
      {running && !sub?.final_text && <div className="mt-1 text-muted-foreground">Running in T3…</div>}
      {open && sub?.final_text && (
        <div className="mt-1 max-h-56 overflow-auto"><Markdown text={sub.final_text} /></div>
      )}
    </div>
  );
}

/** Renders an agent's T3 thread timeline (all runs, subagents, activity)
 * exactly as T3 holds it — the Swarm conversation's source of truth for
 * OpenCode agents, synced live while any run is active in T3. */
function T3TimelineView({ timeline, agentName, currentAgentId, agents, traceView, onOpenThread }: { timeline: any; agentName?: string; currentAgentId?: string; agents: { id: string; name: string }[]; traceView: "list" | "gantt"; onOpenThread?: (threadId: string, title: string) => void }) {
  const turns: any[] = timeline?.turns || [];
  return (
    <>
      {turns.map((turn: any) => {
        const nodes: TraceNode[] = (turn.trace || []).map((n: any) => ({
          id: String(n.id || `${turn.ordinal}-${n.title}`),
          type: n.kind === "tool" ? "tool" : n.kind === "reasoning" ? "reasoning" : "step",
          title: String(n.title || "Activity"),
          detail: String(n.detail || ""),
          status: n.status === "running" ? "running" : "completed",
        }));
        return (
          <div key={turn.ordinal} className="space-y-3">
            {(turn.messages || []).map((m: any, i: number) =>
              m.role === "user" ? (
                <div key={i} className="ml-auto max-w-[92%] px-1 py-1 text-right">
                  <div className="mb-0.5 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">You</div>
                  <div className="whitespace-pre-wrap text-xs">{m.text}</div>
                </div>
              ) : m.role === "system" ? (
                <div key={i} className="px-1 text-center font-mono text-[10px] text-muted-foreground" title={m.text}>{String(m.text).split("\n")[0].slice(0, 160)}</div>
              ) : (
                <div key={i} className="max-w-[92%] px-1 py-1">
                  <div className="mb-0.5 flex items-center gap-1.5">
                    <Mascot agentId={mascotFor(currentAgentId || agentName || "Agent")} size={16} />
                    <span className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">{agentName || "Agent"}</span>
                  </div>
                  <Markdown text={m.text} />
                </div>
              ),
            )}
            {nodes.length > 0 && (
              <div className="text-left">
                {traceView === "gantt" ? <TraceGantt nodes={nodes as TimedTraceNode[]} /> : <MinimalTrace nodes={nodes} label={agentName} defaultOpen={turn.status === "running"} />}
              </div>
            )}
            {(turn.subagents || []).map((s: any, i: number) => (
              <SubagentEntry key={i} sub={s} iconAgentId={subagentIconAgentId(String(s.title || ""), agents)} onOpenThread={onOpenThread} />
            ))}
            {turn.interrupted && <div className="text-center font-mono text-[10px] text-muted-foreground">Run interrupted · Stopped by user</div>}
            {turn.status === "running" && (
              <div className="font-mono text-[10px] text-muted-foreground">
                Working…{nodes.length ? ` ${nodes[nodes.length - 1]?.title || ""}` : ""}
              </div>
            )}
          </div>
        );
      })}
    </>
  );
}

export function PlaygroundView({ onBuild, onDispatch, paused = false, stoppingAll = false, onTogglePause }: {
  onBuild?: () => void;
  onDispatch?: () => void;
  paused?: boolean;
  stoppingAll?: boolean;
  onTogglePause?: () => void;
}) {
  const queryClient = useQueryClient();
  const agentsQuery = useQuery<Agent[]>({
    queryKey: ["playground-agents"],
    queryFn: async () => { const data = await j("GET", "/api/agents"); return Array.isArray(data) ? data : []; },
    staleTime: 30_000,
    placeholderData: keepPreviousData,
  });
  const configsQuery = useQuery<{ cfg: Record<string, AgentConfig>; providers: Record<string, ProviderInfo> }>({
    queryKey: ["playground-agent-configs"],
    queryFn: async () => {
      const data = await j("GET", "/api/agents/config");
      const cfg: Record<string, AgentConfig> = {};
      for (const row of (data?.agents || [])) cfg[row.id] = row;
      return { cfg, providers: (data?.providers && typeof data.providers === "object") ? data.providers : {} };
    },
    staleTime: 30_000,
    placeholderData: keepPreviousData,
  });
  const conversationsQuery = useQuery<Conversation[]>({
    queryKey: ["playground-conversations"],
    queryFn: async () => { const data = await j("GET", "/api/playground/conversations"); return Array.isArray(data?.conversations) ? data.conversations : []; },
    placeholderData: keepPreviousData,
  });
  const agents = useMemo(() => agentsQuery.data ?? [], [agentsQuery.data]);
  const configs = useMemo(() => configsQuery.data?.cfg ?? {}, [configsQuery.data]);
  const providers = useMemo(() => configsQuery.data?.providers ?? {}, [configsQuery.data]);
  const conversations = useMemo(() => conversationsQuery.data ?? [], [conversationsQuery.data]);
  const [modelOverrides, setModelOverrides] = useState<Record<string, string>>({});
  const [selected, setSelected] = useState("");
  const [prompt, setPrompt] = useState("");
  const [messages, setMessages] = useState<Msg[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ name: "", description: "", instructions: "", tools: "" });
  const [saved, setSaved] = useState(false);
  const [editing, setEditing] = useState(false);
  const [editingAuto, setEditingAuto] = useState(false);
  const [trace, setTrace] = useState<TraceNode[]>([]);
  const traceRef = useRef<TraceNode[]>([]);
  const updateTrace = (rows: TraceNode[]) => { traceRef.current = rows; setTrace(rows); };
  const [traceLabel, setTraceLabel] = useState("");
  const [traceView, setTraceView] = useState<"list" | "gantt">("list");
  const [t3Timeline, setT3Timeline] = useState<any>(null);
  const [liveThreads, setLiveThreads] = useState<any[]>([]);
  const [envId, setEnvId] = useState("");
  const [isOwner, setIsOwner] = useState(false);
  const [pairingUrl, setPairingUrl] = useState("");
  const [focusedThread, setFocusedThread] = useState<{ thread_id: string; title: string } | null>(null);
  const [focusedTimeline, setFocusedTimeline] = useState<any>(null);
  const [focusedLoadFailed, setFocusedLoadFailed] = useState(false);
  const [focusedRetry, setFocusedRetry] = useState(0);
  const [focusedLineage, setFocusedLineage] = useState<any>(null);
  const [focusedPane, setFocusedPane] = useState<"timeline" | "browser">("timeline");
  const [agentPane, setAgentPane] = useState<"chat" | "browser">("chat");
  const [skillsList, setSkillsList] = useState<any[]>([]);
  const t3Origin = typeof window !== "undefined" ? `${window.location.protocol}//${window.location.hostname}:3776` : "https://deck.hivedeck.online:3776";
  const threadUrl = (tid: string) => {
    const path = `/threads/${envId}/${encodeURIComponent(tid)}`;
    try {
      if (pairingUrl) { const u = new URL(pairingUrl); u.pathname = path; return u.toString(); }
    } catch { /* fall through to origin-relative */ }
    return `${t3Origin}${path}`;
  };
  const [micBusy, setMicBusy] = useState(false);
  const [deletedIds, setDeletedIds] = useState<Set<string>>(new Set());
  const [micNote, setMicNote] = useState("");
  const messagesRef = useRef<Msg[]>([]);
  const messagesAgentRef = useRef("");
  const busyRef = useRef(false);
  useEffect(() => { busyRef.current = busy; }, [busy]);

  const commitMessages = (next: Msg[], agentId: string = selected) => {
    messagesRef.current = next;
    messagesAgentRef.current = agentId;
    if (agentId) messageCache.set(agentId, next);
    setMessages(next);
    return next;
  };
  const pickAgent = (id: string) => {
    setSelected(id);
    setFocusedThread(null);
    try { localStorage.setItem(LAST_AGENT_KEY, id); } catch {}
  };

  const loadConversations = () => queryClient.invalidateQueries({ queryKey: ["playground-conversations"] });
  const load = () => Promise.all([
    queryClient.invalidateQueries({ queryKey: ["playground-agents"] }),
    queryClient.invalidateQueries({ queryKey: ["playground-agent-configs"] }),
  ]);

  useEffect(() => {
    const failure = agentsQuery.error ?? configsQuery.error;
    if (failure) setError(failure instanceof Error ? failure.message : "Failed to load agents");
  }, [agentsQuery.error, configsQuery.error]);

  // Default selection: OpenCode system agent (OpenCode-only roster for now).
  useEffect(() => {
    if (!agents.length || selected) return;
    const pool = agents.filter((x) => x.id === "opencode" || x.kind === "opencode" || x.id === "security" || x.kind === "security" || configs[x.id]?.provider === "opencode" || configs[x.id]?.kind === "opencode");
    const list = pool.length ? pool : agents;
    setSelected(list.find((x) => x.id === "built-orchestrator-001")?.id || list.find((x) => x.id === "opencode")?.id || list[0]?.id || "");
  }, [agents, configs, selected]);

  // OpenCode-only roster for the playground (system + built opencode agents).
  const visibleAgents = useMemo(() => {
    // Registry now only contains OpenCode (provider), Sentinel (security) and
    // built OpenCode agents — show all of them.
    const filtered = agents.filter((a) => a.id === "opencode" || a.kind === "opencode" || a.id === "security" || a.kind === "security" || configs[a.id]?.provider === "opencode" || configs[a.id]?.kind === "opencode");
    return filtered.length ? filtered : agents;
  }, [agents, configs]);
  const agent = useMemo(() => visibleAgents.find((a) => a.id === selected) || agents.find((a) => a.id === selected) || null, [visibleAgents, agents, selected]);
  const cfg = selected ? configs[selected] : undefined;
  const isBuilt = selected.startsWith("built-");
  const isOpenCode = selected === "opencode" || agent?.kind === "opencode" || cfg?.provider === "opencode";
  const providerModels = useMemo(() => {
    const base = Array.from(new Set(Object.values(configs).map((c) => c.model).filter(Boolean)));
    const cfgModels = (cfg?.models || []).filter(Boolean);
    if (isOpenCode) return Array.from(new Set([...(providers.opencode?.models || []), ...cfgModels, ...base].filter(Boolean)));
    return base;
  }, [configs, isOpenCode, providers]);
  const models = providerModels;
  const currentModel = modelOverrides[selected] || cfg?.model || (isOpenCode ? providers.opencode?.default_model || "" : "");

  // Restore the persisted conversation for the selected agent.
  useEffect(() => {
    if (!selected) return;
    let alive = true;
    const apply = (rows: Msg[]) => {
      if (!alive || busyRef.current) return;
      commitMessages(rows, selected);
      const last = [...rows].reverse().find((m) => m.role === "assistant" && Array.isArray(m.trace));
      updateTrace(last?.trace || []);
    };
    const cached = messageCache.get(selected);
    if (cached?.length) apply(cached);
    const title = agents.find((a) => a.id === selected)?.name || selected;
    void loadPlaygroundChat(selected, title)
      .then((rows) => { if (rows && rows.length) { apply(rows); return true; } return false; })
      .catch(() => false)
      .then((ok) => {
        if (ok) return;
        return j("GET", `/api/playground/conversations?agent_id=${encodeURIComponent(selected)}`)
          .then((d) => { if (Array.isArray(d?.messages)) apply(d.messages); })
          .catch(() => {});
      });
    return () => { alive = false; };
  }, [selected]);

  // Reattach to a still-running task for the selected agent (page reload or
  // navigation) instead of showing a stale snapshot while T3 runs invisibly.
  // Also repairs conversations saved by the old 3-minute polling cap, whose
  // last assistant message is the literal placeholder "Task running." even
  // though the backend task later finished (or was restart-interrupted).
  useEffect(() => {
    if (!selected || busyRef.current || activePollRef.current) return;
    let alive = true;
    const PLACEHOLDER = /^Task (running|queued|routing)\.?$/i;
    void (async () => {
      let engaged = false;
      try {
        const agentName = agents.find((a) => a.id === selected)?.name || selected;
        const agentKind = agents.find((a) => a.id === selected)?.kind || "opencode";
        const data = await j("GET", `/api/tasks?agent_id=${encodeURIComponent(selected)}`).catch(() => null);
        const list: any[] = Array.isArray(data) ? data : [];
        const byNewest = (a: any, b: any) => String(b.created_at || "").localeCompare(String(a.created_at || ""));
        const active = list.filter((t) => ACTIVE_TASK_STATUSES.includes(String(t.status))).sort(byNewest)[0];
        if (!alive) return;
        if (active) {
          if (busyRef.current || activePollRef.current) return;
          engaged = true;
          activePollRef.current = active.id;
          setBusy(true);
          setError("");
          const promptText = String(active.prompt || "");
          if (messagesAgentRef.current !== selected) {
            commitMessages([{ role: "user", text: promptText }], selected);
          }
          setTraceLabel(`${agentKind} • ${agentName} • working...`);
          const ev0 = await j("GET", `/api/tasks/${active.id}/events`).catch(() => null);
          if (ev0 && Array.isArray(ev0.events)) updateTrace(mapEvents(ev0.events, promptText, agentName));
          const current = await pollTaskToCompletion(active.id, promptText, agentName);
          if (!alive) return;
          setTraceLabel(`${agentKind} • ${agentName} • ${String(current?.status || "done")}`);
          const reply = String(taskReplyText(current) || "Done.");
          const rowsNow = messagesRef.current;
          const lastNow = rowsNow[rowsNow.length - 1];
          const assistantMsg: Msg = { role: "assistant", text: reply, trace: traceRef.current };
          if (lastNow?.role === "assistant" && PLACEHOLDER.test(String(lastNow.text || "").trim())) {
            commitMessages([...rowsNow.slice(0, -1), assistantMsg], selected);
          } else {
            commitMessages([...rowsNow, assistantMsg], selected);
          }
          try { await j("POST", "/api/playground/conversations", { agent_id: selected, messages: messagesRef.current }); } catch {}
          void loadConversations();
          return;
        }
        // No active task: repair a saved placeholder reply, if present.
        let rows: Msg[] = messageCache.get(selected) || [];
        if (!rows.length) {
          const loaded = await loadPlaygroundChat(selected, agentName).catch(() => null);
          if (Array.isArray(loaded) && loaded.length) rows = loaded;
        }
        if (!rows.length && !alive) return;
        if (!rows.length) {
          try {
            const d = await j("GET", `/api/playground/conversations?agent_id=${encodeURIComponent(selected)}`);
            if (Array.isArray(d?.messages) && d.messages.length) rows = d.messages;
          } catch { /* keep cache rows */ }
        }
        if (!alive || !rows.length || busyRef.current || activePollRef.current) return;
        const lastIdx = rows.length - 1;
        const last = rows[lastIdx];
        if (!last || last.role !== "assistant") return;
        const isPlaceholder = PLACEHOLDER.test(String(last.text || "").trim());
        const prevUser = [...rows.slice(0, lastIdx)].reverse().find((m) => m.role === "user");
        const promptText = String(prevUser?.text || "").trim();
        if (!promptText) return;
        const task = list.filter((t) => String(t.prompt || "").trim() === promptText).sort(byNewest)[0];
        if (!task) return;
        engaged = true;
        activePollRef.current = task.id;
        setBusy(true);
        const detail = await j("GET", `/api/tasks/${task.id}`).catch(() => task);
        const ev = await j("GET", `/api/tasks/${task.id}/events`).catch(() => null);
        if (!alive) return;
        const status = String(detail?.status || task.status || "");
        const recovered = status === "completed" && typeof detail?.result === "string" && detail.result.trim() ? detail.result : "";
        let text: string;
        if (recovered && (isPlaceholder || String(last.text || "").trim() !== recovered.trim())) text = recovered;
        else if (!isPlaceholder) return;
        else if (status === "cancelled" && String(detail?.error || "").includes("Backend restarted")) text = "This run was interrupted by a backend restart before its result was saved here. The full trace recorded for the run is below.";
        else if (status === "cancelled") text = "This task was cancelled before it finished.";
        else if (status === "failed" || status === "rejected") text = String(detail?.error || `Task ${status}.`);
        else return;
        const repairedTrace = ev && Array.isArray(ev.events) ? mapEvents(ev.events, promptText, agentName) : last.trace || [];
        const repaired = rows.map((m, i) => (i === lastIdx ? { ...m, text, trace: repairedTrace } : m));
        commitMessages(repaired, selected);
        updateTrace(repaired[lastIdx]?.trace || []);
        setTraceLabel(`${agentKind} • ${agentName} • ${status}`);
        try { await j("POST", "/api/playground/conversations", { agent_id: selected, messages: repaired }); } catch {}
        void loadConversations();
      } catch {
        // Resume/repair is best-effort; the restored conversation stays as-is.
      } finally {
        activePollRef.current = "";
        if (engaged && alive) setBusy(false);
      }
    })();
    return () => { alive = false; };
  }, [selected]);

  // Live T3 thread sync: for OpenCode agents the T3 thread is the
  // conversation source of truth (turns started from either side appear).
  useEffect(() => {
    if (!selected) return;
    const a = agents.find((x) => x.id === selected);
    const t3Agent = a?.kind === "opencode" || configs[selected]?.provider === "opencode";
    if (!t3Agent) { setT3Timeline(null); return; }
    let alive = true;
    let timer: number | undefined;
    const tick = async () => {
      const d = await j("GET", `/api/agents/${selected}/t3-thread?limit_turns=20`).catch(() => null);
      if (!alive) return;
      if (d && d.exists) setT3Timeline(d);
      else if (d && !d.exists) setT3Timeline(null);
      timer = window.setTimeout(tick, d?.active ? 1200 : 3500);
    };
    void tick();
    return () => { alive = false; if (timer) window.clearTimeout(timer); };
  }, [selected, agents, configs]);

  // HTML artifacts in agent output: mint a one-use preview URL and open it
  // in the deck Browser tab (which runs on the connected PC).
  useEffect(() => {
    const handler = async (e: Event) => {
      const path = String((e as CustomEvent)?.detail?.path || "");
      if (!path) return;
      try {
        const r = await j("POST", "/api/artifacts/file-url", { path });
        const url = String(r?.url || "");
        if (!url) throw new Error("Could not create a preview link for that file");
        const params = new URLSearchParams(window.location.search);
        params.set("tab", "Browser");
        params.set("browser_url", url);
        window.location.href = `${window.location.pathname}?${params.toString()}`;
      } catch (err: any) {
        setError(err?.message || "Could not preview that HTML file");
      }
    };
    window.addEventListener("hivedeck:preview-html", handler);
    return () => window.removeEventListener("hivedeck:preview-html", handler);
  }, []);

  // Live T3 threads (any thread running in T3, not just this agent's):
  // polled from T3's projection tables via the backend, scoped by
  // workspace. Clicking one wraps that thread in the deck's own UI.
  useEffect(() => {
    let alive = true;
    void j("GET", "/api/me").then((d) => { if (alive && d?.is_owner) setIsOwner(true); }).catch(() => {});
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (!isOwner) return;
    let alive = true;
    void (async () => {
      try {
        const headers = await identityHeaders();
        const r = await fetch(`${t3Origin}/__pairing-url`, { headers });
        const d = r.ok ? await r.json() : null;
        if (alive && d?.pairing_url) setPairingUrl(String(d.pairing_url));
      } catch { /* origin-relative deep links still work after pairing via UI */ }
    })();
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOwner]);

  useEffect(() => {
    let alive = true;
    let timer: number | undefined;
    const tick = async () => {
      const d = await j("GET", "/api/t3/threads?limit=30").catch(() => null);
      if (!alive) return;
      if (d && Array.isArray(d.threads)) {
        setLiveThreads(d.threads);
        if (d.environment_id) setEnvId(String(d.environment_id));
      }
      timer = window.setTimeout(tick, 3000);
    };
    void tick();
    return () => { alive = false; if (timer) window.clearTimeout(timer); };
  }, []);

  // Focused live-thread view: the deck wraps that T3 thread's timeline in
  // its own UI (no T3 iframe embed), refreshed while it is running.
  useEffect(() => {
    if (!focusedThread) { setFocusedTimeline(null); setFocusedLineage(null); return; }
    setFocusedPane("timeline");
    let alive = true;
    let timer: number | undefined;
    const tid = focusedThread.thread_id;
    const tick = async () => {
      const d = await j("GET", `/api/t3/threads/${encodeURIComponent(tid)}/timeline?limit_turns=20`).catch(() => null);
      if (!alive) return;
      if (d) { setFocusedTimeline(d); setFocusedLoadFailed(false); }
      else setFocusedLoadFailed(true);
      const lin = await j("GET", `/api/t3/threads/${encodeURIComponent(tid)}/lineage`).catch(() => null);
      if (!alive) return;
      if (lin) setFocusedLineage(lin);
      timer = window.setTimeout(tick, d?.active ? 1200 : 3500);
    };
    void tick();
    return () => { alive = false; if (timer) window.clearTimeout(timer); };
  }, [focusedThread?.thread_id, focusedRetry]);

  // Skills for the composer menus (T3-style: "/" slash menu + "$" skill token).
  useEffect(() => {
    if (!selected) return;
    let alive = true;
    void j("GET", `/api/skills?agent_id=${encodeURIComponent(selected)}`)
      .then((d) => { if (alive && Array.isArray(d?.skills)) setSkillsList(d.skills); })
      .catch(() => {});
    return () => { alive = false; };
  }, [selected]);

  const promptTrigger = (() => {
    const text = prompt;
    const start = Math.max(text.lastIndexOf("\n"), text.lastIndexOf(" ")) + 1;
    const tok = text.slice(start);
    if (tok.startsWith("/")) return { kind: "slash" as const, query: tok.slice(1), start };
    if (tok.startsWith("$")) return { kind: "skill" as const, query: tok.slice(1), start };
    return null;
  })();
  const slashMenuItems: any[] = (() => {
    if (!promptTrigger) return [];
    const q = promptTrigger.query.toLowerCase();
    if (promptTrigger.kind === "skill") {
      return skillsList
        .filter((s) => s.name.toLowerCase().includes(q))
        .map((s) => ({ kind: "skill", name: s.name, description: s.description, scope: s.scope }));
    }
    const skillItems = skillsList
      .filter((s) => q.startsWith("skill") || s.name.toLowerCase().includes(q) || `skill:${s.name}`.toLowerCase().includes(q))
      .map((s) => ({ kind: "skill", name: s.name, description: s.description, scope: s.scope }));
    if (q.startsWith("skill")) return skillItems;
    const cmds = [
      { kind: "cmd", id: "cmd:skills", label: "/skills", description: "Insert a skill" },
      { kind: "cmd", id: "cmd:new", label: "/new", description: "New conversation" },
    ].filter((c) => c.label.includes(q) || q === "");
    return [...cmds, ...skillItems];
  })();
  const applyMenuItem = (item: any) => {
    if (!promptTrigger) return;
    const before = prompt.slice(0, promptTrigger.start);
    if (item.kind === "cmd" && item.id === "cmd:skills") { setPrompt(`${before}$`); return; }
    if (item.kind === "cmd" && item.id === "cmd:new") { setPrompt(""); newConversation(); return; }
    setPrompt(`${before}$${item.name} `);
  };

  // Autosave after every change so a refresh never loses a chat.
  useEffect(() => {
    if (!selected || busyRef.current || messagesAgentRef.current !== selected || !messages.length) return;
    const timer = window.setTimeout(() => {
      const title = agents.find((a) => a.id === selected)?.name || selected;
      void j("POST", "/api/playground/conversations", { agent_id: selected, messages }).catch(() => {});
      void savePlaygroundChat(selected, title, messages).catch(() => {});
    }, 900);
    return () => window.clearTimeout(timer);
  }, [messages, selected, agents]);

  const openEditor = (a: Agent | null) => {
    if (!a) return;
    pickAgent(a.id);
    const c = configs[a.id];
    setForm({
      name: c?.name || a.name,
      description: c?.description || a.description || "",
      instructions: c?.instructions || "",
      tools: (c?.tools || []).join(", "),
    });
    setEditingAuto(Boolean(c?.enabled ?? a.enabled));
    setSaved(false);
    setEditing(true);
  };

  const save = async () => {
    if (!isBuilt) return;
    setSaved(false); setError("");
    try {
      await j("PATCH", `/api/agents/${selected}/settings`, {
        name: form.name,
        description: form.description,
        instructions: form.instructions,
        tools: form.tools.split(",").map((x) => x.trim()).filter(Boolean),
        enabled: editingAuto,
      });
      setSaved(true);
      await load();
    } catch (e: any) { setError(e?.message || "Could not save agent settings"); }
  };

  const setModel = async (model: string) => {
    setModelOverrides((m) => ({ ...m, [selected]: model }));
    queryClient.setQueryData<{ cfg: Record<string, AgentConfig>; providers: Record<string, ProviderInfo> }>(["playground-agent-configs"], (d) => d ? { ...d, cfg: { ...d.cfg, [selected]: { ...(d.cfg[selected] as AgentConfig), model } } } : d);
    if (!isBuilt) return;
    try { await j("PATCH", `/api/agents/${selected}/settings`, { model }); await load(); }
    catch (e: any) { setError(e?.message || "Could not change model"); }
  };

  const activePollRef = useRef<string>("");
  const ACTIVE_TASK_STATUSES = ["routing", "queued", "running", "awaiting_approval"];

  // Poll a Hivedeck task until it reaches a terminal state. No short
  // deadline: native subagent pipelines legitimately run 15+ minutes in T3
  // (the previous 3-minute cap abandoned them mid-run in this UI while T3
  // kept going invisibly). A 1-hour safety bound remains; the backend
  // worker timeout governs real runs.
  const pollTaskToCompletion = async (taskId: string, promptText: string, agentName: string) => {
    const deadline = Date.now() + 3600000;
    let current: any = { status: "running" };
    try { current = await j("GET", `/api/tasks/${taskId}`); } catch { /* keep polling */ }
    while (Date.now() < deadline && ACTIVE_TASK_STATUSES.includes(String(current?.status))) {
      await new Promise((r) => window.setTimeout(r, 1000));
      const [next, ev] = await Promise.all([
        j("GET", `/api/tasks/${taskId}`).catch(() => current),
        j("GET", `/api/tasks/${taskId}/events`).catch(() => null),
      ]);
      current = next || current;
      if (ev && Array.isArray(ev.events)) updateTrace(mapEvents(ev.events, promptText, agentName));
      if (current.status === "awaiting_approval") break;
    }
    const ev = await j("GET", `/api/tasks/${taskId}/events`).catch(() => null);
    if (ev && Array.isArray(ev.events)) updateTrace(mapEvents(ev.events, promptText, agentName));
    return current;
  };

  const taskReplyText = (current: any) => {
    if (current?.status === "completed") return typeof current.result === "string" && current.result ? current.result : "Completed.";
    if (current?.status === "awaiting_approval") return "This action is waiting for approval in Review.";
    if (ACTIVE_TASK_STATUSES.includes(String(current?.status))) return "This task is still running in T3. Reopen this agent's chat to reattach to the live run.";
    return current?.error || `Task ${current?.status || "finished"}.`;
  };

  const send = async () => {
    // Slash-menu shortcuts (T3-style): "/skills" opens the skill picker
    // by converting the token to a "$" skill trigger; "/new" rotates.
    if (promptTrigger?.kind === "slash") {
      const q = promptTrigger.query.toLowerCase();
      if (q.startsWith("skill")) { setPrompt(`${prompt.slice(0, promptTrigger.start)}$`); return; }
      if (q === "new") { setPrompt(""); newConversation(); return; }
    }
    const text = prompt.trim();
    if (!text || !agent || busy) return;
    setDeletedIds((prev) => { const next = new Set(prev); next.delete(agent.id); return next; });
    setBusy(true); setError(""); setPrompt("");
    commitMessages([...messagesRef.current, { role: "user", text }], agent.id);
    updateTrace(mapEvents([], text, agent.name));
    setTraceLabel(`${agent.kind || "opencode"} • ${agent.name} • working...`);
    try {
      const task = await j("POST", "/api/orchestrate", { prompt: text, agent_id: agent.id, ...(currentModel ? { model: currentModel } : {}) });
      activePollRef.current = task.id;
      const current = await pollTaskToCompletion(task.id, text, agent.name);
      setTraceLabel(`${agent.kind || "opencode"} • ${agent.name} • ${String(current?.status || "done")}`);
      const reply = taskReplyText(current);
      commitMessages([...messagesRef.current, { role: "assistant", text: String(reply || "Done."), trace: traceRef.current }], agent.id);
    } catch (e: any) {
      const msg = e?.message || "Agent run failed";
      setError(msg);
      commitMessages([...messagesRef.current, { role: "assistant", text: msg, trace: traceRef.current }], agent.id);
    } finally {
      activePollRef.current = "";
      setBusy(false);
      try { await savePlaygroundChat(agent.id, agent.name, messagesRef.current); } catch {}
      try { await j("POST", "/api/playground/conversations", { agent_id: agent.id, messages: messagesRef.current }); } catch {}
      await loadConversations();
    }
  };

  const newConversation = () => {
    if (agent) setDeletedIds((prev) => { const next = new Set(prev); next.delete(agent.id); return next; });
    // Rotate the agent's T3 thread: the Swarm pane renders from T3, so
    // clearing local messages alone would resurrect the old timeline on
    // the next poll.
    setT3Timeline(null);
    if (selected) void j("POST", `/api/agents/${selected}/t3-thread/rotate`).catch(() => null);
    commitMessages([]); updateTrace([]);
    if (agent) {
      void savePlaygroundChat(agent.id, agent.name, []).catch(() => {});
      void j("POST", "/api/playground/conversations", { agent_id: agent.id, messages: [] }).catch(() => {});
      void loadConversations();
    }
  };

  const deleteConversation = async (agentId: string) => {
    if (!window.confirm("Delete this conversation?")) return;
    // Optimistically hide the row (including when it's the selected agent —
    // convRows otherwise re-adds `selected` unconditionally).
    setDeletedIds((prev) => new Set(prev).add(agentId));
    queryClient.setQueryData<Conversation[]>(["playground-conversations"], (prev) => (prev ?? []).filter((c) => c.agent_id !== agentId));
    if (agentId === selected) { commitMessages([]); updateTrace([]); }
    let failed = "";
    try { await deletePlaygroundChat(agentId); } catch (e: any) { failed = e?.message || "cloud copy"; }
    try { await j("DELETE", `/api/playground/conversations?agent_id=${encodeURIComponent(agentId)}`); }
    catch (e: any) { failed = e?.message || "server copy"; }
    if (failed) {
      setDeletedIds((prev) => { const next = new Set(prev); next.delete(agentId); return next; });
      setError(`Could not delete conversation (${failed}). It has been restored.`);
    }
    await loadConversations();
  };

  const convByAgent = useMemo(() => new Map(conversations.map((c) => [c.agent_id, c])), [conversations]);
  const convRows = useMemo(() => {
    const ids = new Set<string>([...conversations.map((c) => c.agent_id), ...(selected ? [selected] : [])]);
    for (const id of deletedIds) ids.delete(id);
    // When the selected agent's conversation is rendered from its live T3
    // timeline, derive the sidebar summary from that timeline too — the
    // local snapshot may be empty/stale while T3 holds the real history.
    const timelineSummary = (() => {
      if (!selected || !t3Timeline?.exists) return null;
      const all: any[] = (t3Timeline.turns || []).flatMap((t: any) => t.messages || []);
      if (!all.length) return null;
      const lastAssistant = [...all].reverse().find((m: any) => m.role === "assistant");
      const lastText = String(lastAssistant?.text || all[all.length - 1]?.text || "").replace(/\s+/g, " ").slice(0, 120);
      return { count: all.length, last_text: lastText };
    })();
    return [...ids]
      .map((id) => {
        const conv = convByAgent.get(id);
        const effectiveConv = id === selected && timelineSummary
          ? { ...(conv || { agent_id: id, count: 0, updated_at: "", last_text: "" }), count: timelineSummary.count, last_text: timelineSummary.last_text }
          : conv;
        return { agent_id: id, agent: agents.find((a) => a.id === id), conv: effectiveConv };
      })
      .sort((a, b) => String(b.conv?.updated_at || "").localeCompare(String(a.conv?.updated_at || "")));
  }, [conversations, agents, selected, deletedIds, t3Timeline]);

  return (
    <>
      <div className="flex h-full min-h-0 flex-1 gap-3 overflow-hidden p-1">
        {/* LEFT: conversations */}
        <div className="flex w-[250px] shrink-0 flex-col overflow-hidden border border-border bg-card xl:w-[300px]">
          <div className="flex items-center justify-between border-b border-border p-3">
            <div className="font-mono text-[10px] tracking-widest text-muted-foreground">CONVERSATIONS</div>
            <Button variant="ghost" size="sm" className="h-7 px-2 text-xs" onClick={newConversation} disabled={!agent}>New</Button>
          </div>
          <div className="min-h-0 flex-1 overflow-auto p-2">
            {convRows.length === 0 && <div className="p-3 text-xs text-muted-foreground">No conversations yet. Pick an agent below and send a message.</div>}
            {convRows.map(({ agent_id, agent: a, conv }) => (
              <div
                key={agent_id}
                onClick={() => pickAgent(agent_id)}
                className={`group mb-1 flex cursor-pointer items-start gap-2 rounded-md border p-2 ${agent_id === selected ? "border-primary/60 bg-primary/10" : "border-border bg-background/40 hover:border-primary/30"}`}
              >
                <span className="mt-0.5 shrink-0"><Mascot agentId={mascotFor(agent_id)} size={20} /></span>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-xs font-medium">{a?.name || agent_id}</div>
                  <div className="truncate text-[10px] text-muted-foreground">{conv?.last_text || "Empty conversation"}</div>
                  <div className="mt-0.5 font-mono text-[9px] text-muted-foreground">{conv?.count || 0} messages{conv?.updated_at ? ` • ${new Date(conv.updated_at).toLocaleString()}` : ""}</div>
                </div>
                <button
                  type="button"
                  aria-label="Delete conversation"
                  onClick={(e) => { e.stopPropagation(); void deleteConversation(agent_id); }}
                  className="mt-0.5 shrink-0 text-muted-foreground opacity-60 hover:text-destructive group-hover:opacity-100"
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))}
          </div>
          <div className="shrink-0 border-t border-border p-2" style={{ maxHeight: "38%" }}>
            <div className="truncate px-1 pb-1 font-mono text-[10px] tracking-widest text-muted-foreground">
              LIVE IN T3 ({liveThreads.filter((t) => t.active).length} running)
            </div>
            <div className="overflow-y-auto" style={{ maxHeight: "calc(100% - 22px)" }}>
              {liveThreads.length === 0 && <div className="px-1 text-[10px] text-muted-foreground">No T3 threads yet</div>}
              {liveThreads.map((t) => (
                <button
                  key={t.thread_id}
                  type="button"
                  title={t.thread_id}
                  onClick={() => {
                    setFocusedThread({ thread_id: t.thread_id, title: t.title });
                  }}
                  className="mb-1 flex w-full items-center gap-2 rounded-md border border-border bg-background/40 px-2 py-1.5 text-left hover:border-primary/40"
                >
                  <span className={`h-2 w-2 shrink-0 rounded-full ${t.active ? "animate-pulse bg-green-400" : "bg-muted-foreground/40"}`} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-xs">{t.title}</span>
                    <span className="block truncate font-mono text-[9px] text-muted-foreground">
                      {t.latest_status || "idle"} · {t.msg_count} msgs{t.subagents_active ? ` · ${t.subagents_active} sub` : ""} · {t.updated_at ? new Date(t.updated_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : ""}
                    </span>
                  </span>
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* CENTER: chat */}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden border border-border bg-card">
          <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
            <div className="min-w-0">
              <div className="font-mono text-[10px] tracking-widest text-muted-foreground">AGENT PLAYGROUND</div>
              <div className="truncate text-lg font-semibold">{agent?.name || "Select an agent"}</div>
              <div className="truncate text-xs text-muted-foreground">{agent?.description || "Speak or type to start a conversation with your agent."}</div>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              {isBuilt && (cfg?.enabled
                ? <span className="rounded-full border border-border px-2 py-1 font-mono text-[10px] text-muted-foreground">Enabled</span>
                : <Button variant="outline" size="sm" disabled={!agent} onClick={async () => { try { await j("PATCH", `/api/agents/${selected}/settings`, { enabled: true }); await load(); } catch (e: any) { setError(e?.message || "Could not enable agent"); } }}>Enable agent</Button>)}
              {!focusedThread && (
                <div className="flex overflow-hidden rounded-md border border-border" role="group" aria-label="Agent pane">
                  {(["chat", "browser"] as const).map((v) => (
                    <button
                      key={v}
                      type="button"
                      onClick={() => setAgentPane(v)}
                      aria-pressed={agentPane === v}
                      className={`px-2 py-1.5 font-mono text-[10px] uppercase tracking-widest ${agentPane === v ? "bg-primary/15 text-foreground" : "text-muted-foreground hover:bg-background/60"}`}
                    >
                      {v === "chat" ? "Chat" : "Browser"}
                    </button>
                  ))}
                </div>
              )}
              <div className="flex overflow-hidden rounded-md border border-border" role="group" aria-label="Trace view">
                {(["list", "gantt"] as const).map((v) => (
                  <button
                    key={v}
                    type="button"
                    onClick={() => setTraceView(v)}
                    aria-pressed={traceView === v}
                    className={`px-2 py-1.5 font-mono text-[10px] uppercase tracking-widest ${traceView === v ? "bg-primary/15 text-foreground" : "text-muted-foreground hover:bg-background/60"}`}
                  >
                    {v === "list" ? "Trace" : "Gantt"}
                  </button>
                ))}
              </div>
              <Button variant="outline" size="sm" onClick={newConversation} disabled={!agent}>New conversation</Button>
              {onDispatch && (
                <Button variant="outline" size="sm" onClick={onDispatch}><Plus size={14} />Dispatch</Button>
              )}
              {onBuild && (
                <Button variant="outline" size="sm" onClick={onBuild} title="Build a new agent"><Bot size={14} />Build agent</Button>
              )}
              {onTogglePause && (
                <Button
                  variant="outline"
                  size="icon"
                  title={paused ? "Resume all tasks" : "Pause all running tasks"}
                  aria-label={paused ? "Resume all tasks" : "Pause all running tasks"}
                  onClick={onTogglePause}
                  disabled={stoppingAll}
                  className="flex h-8 w-8 items-center justify-center"
                >
                  {stoppingAll ? <LoaderCircle className="animate-spin" size={14} /> : paused ? <Play size={14} /> : <Pause size={14} />}
                </Button>
              )}
            </div>
          </div>
          <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-4">
            {focusedThread ? (
              <div className="flex min-h-0 flex-1 flex-col">
                <div className="flex shrink-0 items-center gap-2 border-b border-border px-2 py-2">
                  <Mascot agentId={mascotFor(focusedThread.title)} size={18} />
                  <span className="min-w-0 flex-1 truncate text-xs font-medium">{focusedThread.title}</span>
                  <span className="font-mono text-[9px] uppercase tracking-widest text-muted-foreground">T3 thread</span>
                  <div className="flex overflow-hidden rounded-md border border-border" role="group" aria-label="Focused thread pane">
                    {(["timeline", "browser"] as const).map((v) => (
                      <button
                        key={v}
                        type="button"
                        onClick={() => setFocusedPane(v)}
                        aria-pressed={focusedPane === v}
                        className={`px-2 py-1.5 font-mono text-[10px] uppercase tracking-widest ${focusedPane === v ? "bg-primary/15 text-foreground" : "text-muted-foreground hover:bg-background/60"}`}
                      >
                        {v === "timeline" ? "Chat" : "Browser"}
                      </button>
                    ))}
                  </div>
                  <a
                    href={threadUrl(focusedThread.thread_id)}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded-md border border-border px-2 py-1 text-[10px] text-muted-foreground hover:text-foreground"
                  >
                    Open in T3 ↗
                  </a>
                  <Button variant="outline" size="sm" onClick={() => setFocusedThread(null)}>Close</Button>
                </div>
                {focusedLineage && ((focusedLineage.ancestors || []).length > 0 || (focusedLineage.descendants || []).length > 0) && (
                  <div className="shrink-0 border-b border-border px-3 py-2">
                    <div className="font-mono text-[9px] uppercase tracking-widest text-muted-foreground">Lineage</div>
                    <div className="mt-1 flex flex-wrap items-center gap-1">
                      {[...(focusedLineage.ancestors || []), { thread_id: focusedThread.thread_id, title: focusedThread.title, status: focusedTimeline?.active ? "running" : "current" }].map((n: any, i: number, arr: any[]) => (
                        <span key={n.thread_id} className="flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => setFocusedThread({ thread_id: n.thread_id, title: n.title })}
                            className={`flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] ${i === arr.length - 1 ? "border-primary/60 bg-primary/10 text-foreground" : "border-border text-muted-foreground hover:text-foreground"}`}
                          >
                            <Mascot agentId={mascotFor(n.title)} size={12} />
                            <span className="max-w-[160px] truncate">{n.title}</span>
                          </button>
                          {i < arr.length - 1 && <span className="text-muted-foreground">→</span>}
                        </span>
                      ))}
                    </div>
                    {(focusedLineage.descendants || []).length > 0 && (
                      <div className="mt-1 space-y-0.5">
                        {focusedLineage.descendants.map((d: any) => (
                          <button
                            key={d.thread_id}
                            type="button"
                            onClick={() => setFocusedThread({ thread_id: d.thread_id, title: d.title })}
                            style={{ marginLeft: `${(d.depth || 1) * 14}px` }}
                            className="flex items-center gap-1.5 text-[11px] text-muted-foreground hover:text-foreground"
                          >
                            <Mascot agentId={mascotFor(d.title)} size={14} />
                            <span className="max-w-[220px] truncate">{d.title}</span>
                            <span className="font-mono text-[9px]">{d.status}</span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
                {focusedPane === "browser" ? (
                  <div className="min-h-0 flex-1 overflow-hidden"><BrowserView /></div>
                ) : focusedTimeline?.exists && Array.isArray(focusedTimeline.turns) && focusedTimeline.turns.length ? (
                  <div className="min-h-0 flex-1 overflow-auto p-3">
                    <T3TimelineView timeline={focusedTimeline} agentName={focusedThread.title} currentAgentId={focusedThread.thread_id} agents={visibleAgents} traceView={traceView} onOpenThread={(tid, title) => setFocusedThread({ thread_id: tid, title })} />
                  </div>
                ) : (
                  <div className="grid flex-1 place-items-center p-4 text-center text-xs text-muted-foreground">
                    {focusedLoadFailed ? (
                      <div>
                        <div>Couldn’t load this T3 thread — it may have been deleted in T3, or the request failed.</div>
                        <Button
                          variant="outline"
                          size="sm"
                          className="mt-2"
                          onClick={() => { setFocusedLoadFailed(false); setFocusedTimeline(null); setFocusedRetry((n) => n + 1); }}
                        >
                          Retry
                        </Button>
                      </div>
                    ) : focusedTimeline ? "This T3 thread has no messages yet." : "Loading T3 thread…"}
                  </div>
                )}
              </div>
            ) : agentPane === "browser" ? (
              <div className="min-h-0 flex-1 overflow-hidden"><BrowserView /></div>
            ) : t3Timeline?.exists && Array.isArray(t3Timeline.turns) && t3Timeline.turns.length ? (
              <T3TimelineView timeline={t3Timeline} agentName={agent?.name} currentAgentId={selected} agents={visibleAgents} traceView={traceView} onOpenThread={(tid, title) => setFocusedThread({ thread_id: tid, title })} />
            ) : (
              <>
            {!messages.length && <div className="grid flex-1 place-items-center text-center text-sm text-muted-foreground"><div><Bot className="mx-auto mb-3 h-10 w-10 opacity-40" /><p>Speak or type to start a conversation with {agent?.name || "your agent"}.</p></div></div>}
            {messages.map((m, i) => (
              <div key={i} className={`max-w-[92%] px-1 py-1 text-xs ${m.role === "user" ? "ml-auto text-right" : ""}`}>
                <div className={`mb-0.5 flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-widest text-muted-foreground ${m.role === "user" ? "justify-end" : ""}`}>
                  {m.role !== "user" && <Mascot agentId={mascotFor(selected || agent?.name || "Agent")} size={16} />}
                  <span>{m.role === "user" ? "You" : agent?.name || "Agent"}</span>
                </div>
                {m.role === "assistant" ? <Markdown text={m.text} /> : <div className="whitespace-pre-wrap">{m.text}</div>}
                {m.role === "assistant" && Array.isArray(m.trace) && m.trace.length > 0 && (
                  <div className="mt-1 text-left">
                    {traceView === "gantt"
                      ? <TraceGantt nodes={m.trace as TimedTraceNode[]} />
                      : <MinimalTrace nodes={m.trace} label={agent?.name} defaultOpen={false} />}
                  </div>
                )}
              </div>
            ))}
            {busy && trace.length > 0 && (
              traceView === "gantt"
                ? <TraceGantt nodes={trace as TimedTraceNode[]} />
                : <MinimalTrace nodes={trace} label={traceLabel || `${agent?.kind || "opencode"} • working...`} defaultOpen />
            )}
              </>
            )}
            {error && <div className="border border-destructive/30 bg-destructive/5 p-2 text-xs text-destructive">{error}</div>}
          </div>
          <div className="relative border-t border-border p-3">
            {promptTrigger && slashMenuItems.length > 0 && (
              <div className="absolute inset-x-3 bottom-full z-20 mb-2 max-h-64 overflow-auto rounded-xl border border-border bg-card shadow-xl">
                {slashMenuItems.map((it: any) => (
                  <button
                    key={it.id || it.name}
                    type="button"
                    onClick={() => applyMenuItem(it)}
                    className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-primary/10"
                  >
                    <span className="font-mono text-[11px] text-foreground">{it.kind === "skill" ? `$${it.name}` : it.label}</span>
                    <span className="min-w-0 flex-1 truncate text-[11px] text-muted-foreground">{it.description}</span>
                    {it.scope && <span className="font-mono text-[9px] text-muted-foreground">{it.scope}</span>}
                  </button>
                ))}
              </div>
            )}
            <OrbComposer
              agents={visibleAgents.map((a) => ({ id: a.id, name: configs[a.id]?.name || a.name }))}
              agentId={selected}
              onAgentChange={pickAgent}
              models={models}
              model={currentModel}
              onModelChange={(m) => void setModel(m)}
              modelEditable={isBuilt || isOpenCode}
              value={prompt}
              onChange={setPrompt}
              onSend={() => void send()}
              onMic={() => {
                setMicBusy(true); setMicNote("");
                void captureVoice(setMicNote)
                  .then((text) => setPrompt((p) => (p ? `${p.trim()} ${text}` : text)))
                  .catch((e: any) => setMicNote(e?.message || "Voice input failed"))
                  .finally(() => setMicBusy(false));
              }}
              micBusy={micBusy}
              busy={busy}
              onEditAgent={() => openEditor(agent)}
            />
            {micNote && <div className="mt-1 px-1 text-[11px] text-muted-foreground">{micNote}</div>}
          </div>
        </div>
      </div>

      {editing && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4" onClick={() => setEditing(false)}>
          <div className="max-h-[88vh] w-full max-w-3xl overflow-auto rounded-lg border border-border bg-card shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <div className="sticky top-0 flex items-center justify-between border-b border-border bg-card px-4 py-3">
              <div>
                <div className="font-mono text-[10px] tracking-widest text-muted-foreground">EDIT AGENT</div>
                <h3 className="text-lg font-semibold">{form.name || agent?.name}</h3>
                <div className="font-mono text-[10px] text-muted-foreground">{selected} • {agent?.kind || "agent"}{cfg?.model ? ` • ${cfg.model}` : ""}</div>
              </div>
              <Button variant="ghost" size="icon" onClick={() => setEditing(false)} aria-label="Close editor"><X size={18} /></Button>
            </div>
            <div className="space-y-4 p-4">
              {!isBuilt && <div className="rounded-md border border-border bg-muted/30 p-3 text-xs text-muted-foreground">This is a system agent. Its settings are read-only; built agents can be edited.</div>}
              <label className="block text-xs text-muted-foreground">Name<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} disabled={!isBuilt} className="mt-1 h-10 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground outline-none focus:border-primary disabled:opacity-60" /></label>
              <label className="block text-xs text-muted-foreground">Role (short description)<input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} disabled={!isBuilt} className="mt-1 h-10 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground outline-none focus:border-primary disabled:opacity-60" /></label>
              <label className="block text-xs text-muted-foreground">Skills (comma-separated)<input value={form.tools} onChange={(e) => setForm({ ...form, tools: e.target.value })} disabled={!isBuilt} placeholder="search, files, mcp-read" className="mt-1 h-10 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground outline-none focus:border-primary disabled:opacity-60" /></label>
              <label className="block text-xs text-muted-foreground">System prompt (full instructions file)<textarea value={form.instructions} onChange={(e) => setForm({ ...form, instructions: e.target.value })} disabled={!isBuilt} spellCheck={false} className="mt-1 min-h-[320px] w-full rounded-md border border-border bg-background p-3 font-mono text-xs leading-5 text-foreground outline-none focus:border-primary disabled:opacity-60" /></label>
              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                <input type="checkbox" checked={editingAuto} onChange={(e) => setEditingAuto(e.target.checked)} disabled={!isBuilt} />
                Enable agent
              </label>
              {saved && <div className="text-xs text-primary">Saved.</div>}
              {error && <div className="text-xs text-destructive">{error}</div>}
            </div>
            <div className="sticky bottom-0 flex justify-between gap-2 border-t border-border bg-card px-4 py-3">
              <Button
                variant="destructive"
                disabled={!isBuilt}
                onClick={async () => {
                  if (!window.confirm(`Delete agent ${form.name || selected} permanently? This also removes its conversations.`)) return;
                  try {
                    await j("DELETE", `/api/agents/${encodeURIComponent(selected)}`);
                    setEditing(false);
                    setDeletedIds((prev) => new Set(prev).add(selected));
                    pickAgent("opencode");
                    await load();
                    await loadConversations();
                  } catch (e: any) { setError(e?.message || "Could not delete agent"); }
                }}
              >
                Delete agent
              </Button>
              <div className="flex gap-2">
                <Button variant="outline" onClick={() => setEditing(false)}>Cancel</Button>
                <Button onClick={() => { void save().then(() => setEditing(false)); }} disabled={!isBuilt}>Save changes</Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
