import { useEffect, useMemo, useRef, useState } from "react";
import { Bot, ChevronDown, Globe, LayoutGrid, Mic, Pencil, Plus, Search, Send, Settings2, Sparkles, Upload, Users, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ThinkingState, type TraceNode } from "@/components/ui/ai-thinking-and-tool-calls";
import { commandCentreApi } from "@/lib/command-centre-api";
import { captureVoice } from "@/lib/voice-capture";
import { loadPlaygroundChat, savePlaygroundChat } from "@/lib/playground-persistence";

const API = commandCentreApi();

type Agent = { id: string; name: string; kind: string; description?: string; state?: string; enabled?: boolean };
type AgentConfig = { id: string; name: string; description: string; instructions: string; model: string; provider: string; tools: string[]; enabled: boolean };
type Msg = { role: "user" | "assistant"; text: string; trace?: TraceNode[] };

function mapEvents(events: any[], prompt: string, agentName: string): TraceNode[] {
  const nodes: TraceNode[] = [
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
    else if (type === "task.trace") {
      const tr = (p.trace && typeof p.trace === "object" && p.trace) || {};
      node = { ...node, type: tr.kind === "tool" ? "tool" : tr.kind === "reasoning" ? "reasoning" : "step", title: String(tr.title || text || "T3 activity"), detail: String(tr.detail || text || ""), status: "completed" };
    }
    else if (type === "task.awaiting_approval") node = { ...node, title: "Waiting for approval", detail: text };
    else if (type === "task.completed") node = { ...node, type: "done", title: "Completed", detail: typeof p.result === "string" ? p.result : "" };
    else if (type === "task.failed" || type === "task.cancelled") node = { ...node, type: "error", title: type.replace("task.", ""), detail: String(p.error || text || "") };
    else node = { ...node, type: "tool", title: type.replace(/^task\./, "").replaceAll(".", " "), detail: text };
    if (type === "task.started" || type === "task.routing") node.status = "running";
    nodes.push(node);
  }
  return nodes;
}

async function j(method: string, path: string, body?: any) {
  const init: RequestInit = { method, credentials: "include" };
  if (body !== undefined) { init.headers = { "Content-Type": "application/json" }; init.body = JSON.stringify(body); }
  const res = await fetch(`${API}${path}`, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((data as any)?.detail || (data as any)?.error || `Request failed (${res.status})`);
  return data;
}

export function PlaygroundView({ onBuild }: { onBuild?: () => void }) {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [configs, setConfigs] = useState<Record<string, AgentConfig>>({});
  const [selected, setSelected] = useState("");
  const [filter, setFilter] = useState("");
  const [tab, setTab] = useState<"agents" | "workflows">("agents");
  const [prompt, setPrompt] = useState("");
  const [micBusy, setMicBusy] = useState(false);
  const [micNote, setMicNote] = useState("");
  const [messages, setMessages] = useState<Msg[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ name: "", description: "", instructions: "", tools: "" });
  const [saved, setSaved] = useState(false);
  const [editing, setEditing] = useState(false);
  const [trace, setTrace] = useState<TraceNode[]>([]);
  const traceRef = useRef<TraceNode[]>([]);
  const updateTrace = (rows: TraceNode[]) => { traceRef.current = rows; setTrace(rows); };
  const [traceLabel, setTraceLabel] = useState("");
  const messagesRef = useRef<Msg[]>([]);
  const busyRef = useRef(false);
  useEffect(() => { busyRef.current = busy; }, [busy]);
  const commitMessages = (next: Msg[]) => { messagesRef.current = next; setMessages(next); return next; };

  const load = async () => {
    setError("");
    try {
      const [a, c] = await Promise.all([j("GET", "/api/agents"), j("GET", "/api/agents/config")]);
      const list: Agent[] = Array.isArray(a) ? a : [];
      setAgents(list);
      const cfg: Record<string, AgentConfig> = {};
      for (const row of (c?.agents || [])) cfg[row.id] = row;
      setConfigs(cfg);
      setSelected((prev) => (prev && list.some((x) => x.id === prev) ? prev : (list[0]?.id || "")));
    } catch (e: any) { setError(e?.message || "Failed to load agents"); }
  };
  useEffect(() => { void load(); }, []);

  // Restore the persisted conversation whenever the selected agent changes.
  useEffect(() => {
    if (!selected) return;
    let alive = true;
    const apply = (rows: Msg[]) => {
      if (!alive || busyRef.current) return;
      commitMessages(rows);
      const last = [...rows].reverse().find((m) => m.role === "assistant" && Array.isArray(m.trace));
      updateTrace(last?.trace || []);
    };
    void loadPlaygroundChat(selected, agents.find((a) => a.id === selected)?.name || selected)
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

  const agent = useMemo(() => agents.find((a) => a.id === selected) || null, [agents, selected]);
  const cfg = selected ? configs[selected] : undefined;

  useEffect(() => {
    if (!cfg) { setForm({ name: agent?.name || "", description: agent?.description || "", instructions: "", tools: "" }); return; }
    setForm({ name: cfg.name, description: cfg.description, instructions: cfg.instructions, tools: (cfg.tools || []).join(", ") });
  }, [selected, cfg?.id, agent?.name, agent?.description]);

  const isBuilt = selected.startsWith("built-");

  const toggleAuto = async (a: Agent) => {
    if (!a.id.startsWith("built-")) return;
    try { await j("PATCH", `/api/agents/${a.id}/settings`, { enabled: !a.enabled }); await load(); }
    catch (e: any) { setError(e?.message || "Could not change agent state"); }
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
      });
      setSaved(true); await load();
    } catch (e: any) { setError(e?.message || "Could not save agent settings"); }
  };

  const send = async () => {
    const text = prompt.trim();
    if (!text || !agent || busy) return;
    setBusy(true); setError(""); setPrompt("");
    commitMessages([...messagesRef.current, { role: "user", text }]);
    updateTrace(mapEvents([], text, agent.name));
    setTraceLabel(`${agent.kind || "opencode"} • ${agent.name} • working...`);
    try {
      const task = await j("POST", "/api/orchestrate", { prompt: text, agent_id: agent.id });
      const deadline = Date.now() + 180000;
      let current = task;
      while (Date.now() < deadline && ["routing", "queued", "running", "awaiting_approval"].includes(String(current?.status))) {
        await new Promise((r) => window.setTimeout(r, 1000));
        const [next, ev] = await Promise.all([
          j("GET", `/api/tasks/${task.id}`),
          j("GET", `/api/tasks/${task.id}/events`).catch(() => null),
        ]);
        current = next;
        if (ev && Array.isArray(ev.events)) updateTrace(mapEvents(ev.events, text, agent.name));
        if (next.status === "awaiting_approval") break;
      }
      const ev = await j("GET", `/api/tasks/${task.id}/events`).catch(() => null);
      if (ev && Array.isArray(ev.events)) updateTrace(mapEvents(ev.events, text, agent.name));
      setTraceLabel(`${agent.kind || "opencode"} • ${agent.name} • ${String(current?.status || "done")}`);
      const reply = current?.status === "completed"
        ? (typeof current.result === "string" ? current.result : "Completed.")
        : current?.status === "awaiting_approval"
          ? "This action is waiting for approval in Review."
          : current?.error || `Task ${current?.status || "finished"}.`;
      commitMessages([...messagesRef.current, { role: "assistant", text: String(reply || "Done."), trace: traceRef.current }]);
    } catch (e: any) {
      const msg = e?.message || "Agent run failed";
      setError(msg); commitMessages([...messagesRef.current, { role: "assistant", text: msg, trace: traceRef.current }]);
    } finally {
      setBusy(false);
      try { await savePlaygroundChat(agent.id, agent.name, messagesRef.current); } catch {}
      try { await j("POST", "/api/playground/conversations", { agent_id: agent.id, messages: messagesRef.current }); } catch {}
    }
  };

  const filtered = agents.filter((a) => a.name.toLowerCase().includes(filter.toLowerCase()));
  const pinned = filtered.filter((a) => a.id.startsWith("built-"));
  const others = filtered.filter((a) => !a.id.startsWith("built-"));

  return (
    <>
    <div className="flex h-full min-h-0 flex-1 gap-3 overflow-hidden p-1">
      {/* LEFT: agent list */}
      <div className="flex w-[240px] shrink-0 flex-col overflow-hidden border border-border bg-card xl:w-[280px]">
        <div className="flex items-center gap-2 border-b border-border p-3">
          <button onClick={() => setTab("agents")} className={`h-8 rounded-md px-3 text-xs font-medium ${tab==="agents"?"bg-primary text-primary-foreground":"text-muted-foreground hover:text-foreground"}`}><Users size={13} className="mr-1 inline"/>Agents</button>
          <button onClick={() => setTab("workflows")} className={`h-8 rounded-md px-3 text-xs font-medium ${tab==="workflows"?"bg-primary text-primary-foreground":"text-muted-foreground hover:text-foreground"}`}><Sparkles size={13} className="mr-1 inline"/>Workflows</button>
        </div>
        <div className="flex items-center gap-2 border-b border-border p-2">
          <button className="flex h-8 items-center gap-1 rounded-md border border-border px-2 text-xs text-muted-foreground"><LayoutGrid size={12}/>All agents <ChevronDown size={12}/></button>
          <div className="relative flex-1"><Search size={12} className="absolute left-2 top-1/2 -translate-y-1/2 text-muted-foreground"/><input value={filter} onChange={(e)=>setFilter(e.target.value)} placeholder="Search" className="h-8 w-full rounded-md border border-border bg-background pl-7 pr-2 text-xs outline-none"/></div>
        </div>
        <div className="min-h-0 flex-1 overflow-auto p-2">
          {tab === "workflows" ? <div className="p-3 text-xs text-muted-foreground">Workflows can be built from Blueprints/Automations.</div> : <>
            {pinned.length > 0 && <div className="mb-1 px-1 font-mono text-[10px] tracking-widest text-muted-foreground">PINNED</div>}
            {pinned.map((a) => <AgentRow key={a.id} a={a} selected={a.id===selected} onSelect={()=>setSelected(a.id)} onToggle={()=>void toggleAuto(a)} cfg={configs[a.id]}/>)}
            {others.length > 0 && <div className="mb-1 mt-3 px-1 font-mono text-[10px] tracking-widest text-muted-foreground">OTHERS</div>}
            {others.map((a) => <AgentRow key={a.id} a={a} selected={a.id===selected} onSelect={()=>setSelected(a.id)} onToggle={()=>void toggleAuto(a)} cfg={configs[a.id]}/>)}
            {!filtered.length && <div className="p-3 text-xs text-muted-foreground">No agents found.</div>}
          </>}
        </div>
        <div className="space-y-2 border-t border-border p-2">
          <Button className="h-9 w-full" variant="outline" onClick={onBuild}><Plus size={14}/>New agent</Button>
          <Button className="h-9 w-full" variant="outline" onClick={onBuild}><Upload size={14}/>Upload agent</Button>
        </div>
      </div>

      {/* CENTER: conversation */}
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden border border-border bg-card">
        <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
          <div className="min-w-0">
            <div className="font-mono text-[10px] tracking-widest text-muted-foreground">AGENT PLAYGROUND</div>
            <div className="truncate text-lg font-semibold">{agent?.name || "Select an agent"}</div>
            <div className="truncate text-xs text-muted-foreground">{agent?.description || "Speak or type to start a conversation with your agent."}</div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {isBuilt && <span className="rounded-full border border-border px-2 py-1 font-mono text-[10px] text-muted-foreground">{cfg?.enabled ? "Auto on" : "Auto off"}</span>}
            <Button variant="outline" size="sm" onClick={()=>{ commitMessages([]); updateTrace([]); if (agent) { void savePlaygroundChat(agent.id, agent.name, []).catch(()=>{}); void j("POST", "/api/playground/conversations", { agent_id: agent.id, messages: [] }).catch(()=>{}); } }}>New conversation</Button>
          </div>
        </div>
        {trace.length > 0 && (
          <div className="border-b border-border px-4 py-2">
            <ThinkingState nodes={trace} workingLabel={traceLabel || `${agent?.kind || "opencode"} • working...`} defaultExpanded />
          </div>
        )}
        <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-4">
          {!messages.length && <div className="grid flex-1 place-items-center text-center text-sm text-muted-foreground"><div><Bot className="mx-auto mb-3 h-10 w-10 opacity-40"/><p>Speak or type to start a conversation with {agent?.name || "your agent"}.</p></div></div>}
          {messages.map((m, i) => (
            <div key={i} className={`max-w-[85%] rounded-lg border px-3 py-2 text-sm ${m.role==="user"?"ml-auto border-primary/30 bg-primary/10":"border-border bg-background/50"}`}>
              <div className="mb-1 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">{m.role==="user"?"You":agent?.name||"Agent"}</div>
              <div className="whitespace-pre-wrap">{m.text}</div>
            </div>
          ))}
          {error && <div className="border border-destructive/30 bg-destructive/5 p-2 text-xs text-destructive">{error}</div>}
        </div>
        <div className="border-t border-border p-3">
          <div className="flex items-end gap-2 rounded-lg border border-border bg-background p-2">
            <textarea value={prompt} onChange={(e)=>setPrompt(e.target.value)} onKeyDown={(e)=>{ if(e.key==="Enter"&&!e.shiftKey){ e.preventDefault(); void send(); } }} placeholder="What would you like me to do?" className="max-h-32 min-h-[44px] flex-1 resize-none bg-transparent px-2 py-2 text-sm outline-none"/>
            <Button size="icon" variant="ghost" title="Voice input" disabled={micBusy} onClick={()=>{
              setMicBusy(true); setMicNote("");
              void captureVoice(setMicNote).then((text)=>setPrompt((p)=>p ? `${p.trim()} ${text}` : text)).catch((e:any)=>setMicNote(e?.message || "Voice input failed")).finally(()=>setMicBusy(false));
            }}><Mic size={18} className={micBusy ? "animate-pulse text-primary" : ""}/></Button>
            <Button size="icon" onClick={()=>void send()} disabled={!prompt.trim()||busy||!agent}><Send size={18}/></Button>
          </div>
          {(micNote || busy) && <div className="mt-1 px-1 text-[11px] text-muted-foreground">{micNote || `Status: ${trace[trace.length-1]?.title || "working"}`}</div>}
          <div className="mt-1 flex items-center gap-2 px-1 font-mono text-[10px] text-muted-foreground"><Globe size={11}/>{agent?.kind || "agent"}{cfg?.model ? ` • ${cfg.model}` : ""}{busy ? " • working..." : ""}</div>
        </div>
      </div>

      {/* RIGHT: read-only settings summary */}
      <div className="flex w-[260px] shrink-0 flex-col overflow-hidden border border-border bg-card xl:w-[320px]">
        <div className="flex items-center justify-between border-b border-border px-3 py-2">
          <div className="font-mono text-[10px] tracking-widest text-muted-foreground">SETTINGS</div>
          <Button variant="ghost" size="sm" onClick={()=>setEditing(true)} disabled={!isBuilt} className="h-8 px-2 text-xs"><Pencil size={13}/>Edit</Button>
        </div>
        <div className="min-h-0 flex-1 overflow-auto p-4">
          <div className="mb-4 grid place-items-center"><div className="grid h-16 w-16 place-items-center rounded-xl bg-primary/15 text-2xl text-primary">▲</div></div>
          <ul className="space-y-4 text-xs">
            <li className="list-disc pl-4"><span className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Name</span><div className="mt-1 break-words text-sm text-foreground">{form.name || agent?.name || "—"}</div></li>
            <li className="list-disc pl-4"><span className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Role</span><div className="mt-1 break-words text-foreground">{form.description || "—"}</div></li>
            <li className="list-disc pl-4"><span className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Engine</span><div className="mt-1 break-words text-foreground">{agent?.kind || "—"}{cfg?.model ? ` · ${cfg.model}` : ""}</div></li>
            <li className="list-disc pl-4"><span className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Skills</span><div className="mt-1 flex flex-wrap gap-1">{(form.tools ? form.tools.split(",").map((x)=>x.trim()).filter(Boolean) : []).length ? form.tools.split(",").map((x)=>x.trim()).filter(Boolean).map((s)=><span key={s} className="rounded-full border border-border px-2 py-0.5 text-[10px]">{s}</span>) : <span className="text-muted-foreground">None</span>}</div></li>
            <li className="list-disc pl-4"><span className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">System prompt</span><pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap rounded-md border border-border bg-background/50 p-2 font-sans text-[11px] leading-5 text-muted-foreground">{form.instructions || "No system prompt yet. Click Edit to add one."}</pre></li>
          </ul>
          {saved && <div className="mt-3 text-xs text-primary">Saved.</div>}
        </div>
      </div>
    </div>

    {editing && (
      <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4" onClick={()=>setEditing(false)}>
        <div className="max-h-[88vh] w-full max-w-3xl overflow-auto rounded-lg border border-border bg-card shadow-2xl" onClick={(e)=>e.stopPropagation()}>
          <div className="sticky top-0 flex items-center justify-between border-b border-border bg-card px-4 py-3">
            <div><div className="font-mono text-[10px] tracking-widest text-muted-foreground">EDIT AGENT</div><h3 className="text-lg font-semibold">{form.name || agent?.name}</h3></div>
            <Button variant="ghost" size="icon" onClick={()=>setEditing(false)} aria-label="Close editor"><X size={18}/></Button>
          </div>
          <div className="space-y-4 p-4">
            <label className="block text-xs text-muted-foreground">Name<input value={form.name} onChange={(e)=>setForm({...form,name:e.target.value})} className="mt-1 h-10 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground outline-none focus:border-primary"/></label>
            <label className="block text-xs text-muted-foreground">Role (short description)<input value={form.description} onChange={(e)=>setForm({...form,description:e.target.value})} className="mt-1 h-10 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground outline-none focus:border-primary"/></label>
            <label className="block text-xs text-muted-foreground">Skills (comma-separated)<input value={form.tools} onChange={(e)=>setForm({...form,tools:e.target.value})} placeholder="search, files, mcp-read" className="mt-1 h-10 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground outline-none focus:border-primary"/></label>
            <label className="block text-xs text-muted-foreground">System prompt (full instructions file)<textarea value={form.instructions} onChange={(e)=>setForm({...form,instructions:e.target.value})} spellCheck={false} className="mt-1 min-h-[320px] w-full rounded-md border border-border bg-background p-3 font-mono text-xs leading-5 text-foreground outline-none focus:border-primary"/></label>
          </div>
          <div className="sticky bottom-0 flex justify-end gap-2 border-t border-border bg-card px-4 py-3">
            <Button variant="outline" onClick={()=>setEditing(false)}>Cancel</Button>
            <Button onClick={()=>{ void save().then(()=>setEditing(false)); }}>Save changes</Button>
          </div>
        </div>
      </div>
    )}
  </>);
}

function AgentRow({ a, selected, onSelect, onToggle, cfg }: { a: Agent; selected: boolean; onSelect: ()=>void; onToggle: ()=>void; cfg: AgentConfig | undefined }) {
  const built = a.id.startsWith("built-");
  return (
    <div onClick={onSelect} className={`mb-1 flex cursor-pointer items-center gap-2 rounded-md border p-2 ${selected?"border-primary/60 bg-primary/10":"border-border bg-background/40 hover:border-primary/30"}`}>
      <div className="grid h-9 w-9 shrink-0 place-items-center rounded-md bg-primary/15 text-sm text-primary">▲</div>
      <div className="min-w-0 flex-1">
        <div className="truncate text-xs font-medium">{cfg?.name || a.name}</div>
        <div className="truncate text-[10px] text-muted-foreground">{cfg?.description || a.description || a.kind}</div>
      </div>
      <div className="flex shrink-0 items-center gap-1">
        {built && <span className="font-mono text-[9px] text-muted-foreground">Auto</span>}
        <button onClick={(e)=>{ e.stopPropagation(); if(built) onToggle(); }} className={`h-5 w-9 rounded-full border ${built && (cfg?.enabled||a.enabled)?"border-primary bg-primary/30":"border-border bg-muted"}`} aria-label="Toggle auto"><span className={`block h-3 w-3 rounded-full bg-foreground transition-transform ${built && (cfg?.enabled||a.enabled)?"translate-x-4":"translate-x-1"}`}/></button>
      </div>
    </div>
  );
}
