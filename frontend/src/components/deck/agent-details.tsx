import { useEffect, useRef, useState } from "react";
import { z } from "zod";
import { Download, Eye, EyeOff, LoaderCircle, Pencil, RefreshCw, ScrollText } from "lucide-react";
import { Link } from "@tanstack/react-router";
import { supabase } from "@/integrations/supabase/client";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { AgentStatus } from "@/components/deck/agent-status";
import { AgentAvatarEditor } from "@/components/deck/agent-avatar-editor";
import { agentTaskSchema, eventLogRow, mergeLogRows, taskEventSchema, type AgentTask, type AgentLogRow } from "@/lib/agent-logs";
import { cn } from "@/lib/utils";
import { commandCentreApi } from "@/lib/command-centre-api";

const API = commandCentreApi();
export type InspectableAgent = { id: string; name: string; kind: string; state: "running" | "idle" | "stopped" | "blocked"; description?: string; demo?: boolean };
async function read(path: string, method = "GET") {
  const headers: Record<string, string> = {};
  try {
    const { data } = await supabase.auth.getSession();
    const token = data.session?.access_token
      ?? window.localStorage.getItem("command-centre-remote-token");
    if (token) headers["Authorization"] = `Bearer ${token}`;
  } catch {
    // A missing Supabase session is fine — the deck gate already gates /api.
  }
  const response = await fetch(`${API}${path}`, { method, headers });
  const value = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof value.detail === "string" ? value.detail : "Your Command Centre does not support agent logs yet.");
  return value;
}

export function AgentDetails({ agent, onClose }: { agent: InspectableAgent | null; onClose: () => void }) {
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [chosenTask, setChosenTask] = useState<string | null>(null);
  const [rows, setRows] = useState<AgentLogRow[]>([]);
  const [error, setError] = useState("");
  const [connection, setConnection] = useState("Connecting");
  const [follow, setFollow] = useState(true);
  const [retry, setRetry] = useState(0);
  const [editing, setEditing] = useState(false);
  const log = useRef<HTMLDivElement>(null);
  const current = tasks.find((task) => task.id === chosenTask) ?? tasks[0];
  const latestRow = rows.at(-1);

  useEffect(() => {
    setTasks([]); setChosenTask(null); setRows([]); setError(""); setFollow(true); setConnection(agent?.demo ? "Demo preview" : "Connecting");
    if (!agent || agent.demo || agent.id.startsWith("t3-")) return;
    let disposed = false;
    const load = async () => {
      try {
        const values = z.array(agentTaskSchema).parse(await read(`/api/tasks?agent_id=${encodeURIComponent(agent.id)}`));
        if (!disposed) { const owned = values.filter((task) => task.agent_id === agent.id); setTasks(owned); if (!owned.length) { setError(""); setConnection("No tasks"); } }
      } catch (reason) { if (!disposed) { setError(reason instanceof Error ? reason.message : "Could not read agent tasks."); setConnection("Disconnected"); } }
    };
    void load(); const timer = window.setInterval(() => void load(), 5000);
    return () => { disposed = true; window.clearInterval(timer); };
  }, [agent?.id, retry]);

  // T3 Code runs/subagents have no backend task log; show their live telemetry
  // state instead so selecting an agent still produces useful output.
  useEffect(() => {
    if (!agent?.id.startsWith("t3-")) return;
    let disposed = false;
    const load = async () => {
      try {
        const telemetry = await read("/api/t3/telemetry");
        const id = agent.id.replace(/^t3-(run|sub)-/, "");
        const isRun = agent.id.startsWith("t3-run-");
        const item = isRun
          ? (telemetry.runs ?? []).find((run: { run_id: string }) => run.run_id === id)
          : (telemetry.subagents ?? []).find((sub: { subagent_id: string }) => sub.subagent_id === id);
        const thread = (telemetry.threads ?? []).find(
          (entry: { thread_id?: string }) => entry.thread_id === item?.thread_id,
        );
        const rows: AgentLogRow[] = [];
        let sequence = 0;
        const add = (event: string, text: string, at?: string) => rows.push({
          id: `t3-${sequence}`, at: at ?? new Date().toISOString(), event,
          text, level: "info", sequence: ++sequence,
        });
        add("t3.agent", `${agent.name} (${id})`);
        if (thread?.title) add("t3.thread", `Thread: ${thread.title}`);
        add("t3.status", `Status: ${item?.status ?? "no longer in telemetry"}`);
        if (item?.requested_at) add("t3.requested", `Requested: ${item.requested_at}`, item.requested_at);
        if (item?.updated_at) add("t3.updated", `Updated: ${item.updated_at}`, item.updated_at);
        if (item?.completed_at) add("t3.completed", `Completed: ${item.completed_at}`, item.completed_at);
        if (!disposed) {
          setTasks([]);
          setRows(rows);
          setConnection(telemetry.available ? "T3 telemetry" : "T3 telemetry unavailable");
          setError("");
        }
      } catch (reason) {
        if (!disposed) {
          setConnection("Disconnected");
          setError(reason instanceof Error ? reason.message : "Could not read T3 telemetry.");
        }
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), 5000);
    return () => { disposed = true; window.clearInterval(timer); };
  }, [agent?.id, retry]);

  useEffect(() => {
    if (!agent?.demo) return;
    let step = 1;
    const add = (text: string) => setRows((previous) => mergeLogRows(previous, [{ id: `demo-${step++}`, at: new Date().toISOString(), event: "demo.output", text, level: "info", sequence: step }]));
    setRows([]);
    add(agent.state === "running" ? "DEMO · Starting a sample research task." : agent.state === "idle" ? "DEMO · Agent idle, waiting for a task." : "DEMO · Sample task stopped by the user.");
    if (agent.state !== "running") return;
    const timer = window.setInterval(() => add(`DEMO · Processing sample step ${step}. No real tools are running.`), 2000);
    return () => window.clearInterval(timer);
  }, [agent?.id, agent?.state, agent?.demo]);

  useEffect(() => {
    if (!agent || agent.demo || !current) return;
    const taskId = current.id;
    let disposed = false; let socket: WebSocket | null = null; let timer: number | undefined; let after = 0; let attempts = 0;
    setRows([]); setConnection("Connecting");
    const accept = (raw: unknown) => {
      if (disposed) return;
      const result = taskEventSchema.safeParse(raw);
      if (!result.success || (result.data.task_id && result.data.task_id !== taskId)) return;
      const event = result.data;
      const snapshot = event.type === "task.snapshot" ? event.payload : event.payload["snapshot"];
      const parsedTask = agentTaskSchema.safeParse(snapshot);
      if (parsedTask.success) setTasks((previous) => previous.map((task) => task.id === parsedTask.data.id ? parsedTask.data : task));
      after = Math.max(after, event.sequence ?? 0);
      const row = eventLogRow(event);
      if (row) setRows((previous) => mergeLogRows(previous, [row]));
    };
    const connect = async () => {
      try {
        const history = await read(`/api/tasks/${encodeURIComponent(taskId)}/events?after=${after}`);
        if (disposed) return;
        if (Array.isArray(history.events)) history.events.forEach(accept);
        const grant = await read(`/api/tasks/${encodeURIComponent(taskId)}/stream-ticket`, "POST");
        if (disposed) return;
        if (typeof grant.ticket !== "string") throw new Error("The backend did not issue a log-stream ticket.");
        socket = new WebSocket(`${API.replace(/^http/, "ws")}/ws/tasks/${encodeURIComponent(taskId)}?ticket=${encodeURIComponent(grant.ticket)}&after=${after}`);
        socket.onopen = () => { if (!disposed) { attempts = 0; setConnection("Connected"); setError(""); } };
        socket.onmessage = (message) => { try { accept(JSON.parse(String(message.data))); } catch { /* Ignore malformed events. */ } };
        socket.onclose = () => { if (!disposed) { setConnection("Reconnecting"); timer = window.setTimeout(() => void connect(), Math.min(30000, 1000 * 2 ** attempts++)); } };
        socket.onerror = () => { if (!disposed) setConnection("Disconnected"); };
      } catch (reason) { if (!disposed) { setConnection("Disconnected"); setError(reason instanceof Error ? reason.message : "Could not connect to the log stream."); } }
    };
    void connect();
    return () => { disposed = true; if (timer !== undefined) window.clearTimeout(timer); socket?.close(); };
  }, [agent?.id, current?.id, retry]);
  useEffect(() => { if (follow) log.current?.scrollTo({ top: log.current.scrollHeight }); }, [rows.length, follow]);

  const exportLogs = () => {
    if (!agent || !rows.length) return;
    const url = URL.createObjectURL(new Blob([rows.map((row) => `${row.at} ${row.event} ${row.text}`).join("\n")], { type: "text/plain" }));
    const link = document.createElement("a"); link.href = url; link.download = `${agent.id.replace(/[^a-z0-9_-]/gi, "_")}-logs.txt`; link.click(); window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return <>
    <Dialog open={Boolean(agent)} onOpenChange={(open) => { if (!open) onClose(); }}><DialogContent className="flex max-h-[78dvh] max-w-2xl flex-col overflow-hidden"><DialogHeader><DialogTitle className="flex items-center gap-3 pr-8">{agent && <AgentStatus agentId={agent.id} state={agent.state} />}<span>{agent?.name}</span></DialogTitle><DialogDescription>{agent?.kind} · {agent?.state}{agent?.demo ? " · DEMO, not connected" : ""}</DialogDescription></DialogHeader>
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border pb-3"><span className="font-mono text-[10px] uppercase text-muted-foreground">{connection} Â· {rows.length} updates</span><div className="flex gap-1"><Button variant="ghost" size="icon" className="h-11 w-11" aria-label="Change agent picture" title="Change agent picture" onClick={() => setEditing(true)}><Pencil /></Button><Button variant="ghost" size="icon" className="h-11 w-11" aria-label="Reconnect agent logs" title="Reconnect logs" onClick={() => setRetry((value) => value + 1)}><RefreshCw /></Button><Button variant={follow ? "secondary" : "ghost"} size="icon" className="h-11 w-11" aria-label={follow ? "Pause log following" : "Follow latest logs"} title={follow ? "Pause log following" : "Follow latest logs"} onClick={() => setFollow(!follow)}>{follow ? <Eye /> : <EyeOff />}</Button><Button variant="ghost" size="icon" className="h-11 w-11" disabled={!rows.length} aria-label="Download agent logs" title="Download logs" onClick={exportLogs}><Download /></Button></div></div>
      {tasks.length > 0 && <Select value={current?.id ?? ""} onValueChange={setChosenTask}><SelectTrigger className="h-11 shrink-0" aria-label="Agent task"><SelectValue /></SelectTrigger><SelectContent>{tasks.map((task) => <SelectItem key={task.id} value={task.id}>{task.status} · {task.prompt}</SelectItem>)}</SelectContent></Select>}
      {current && <div className="shrink-0 border-b border-border pb-3"><p className="text-sm font-medium">{current.prompt}</p><p className="mt-1 font-mono text-[10px] uppercase text-muted-foreground">Task {current.status}{latestRow ? ` Â· latest: ${latestRow.event.replace(/^task\./, "").replaceAll(".", " ")}` : " Â· waiting for activity"}</p>{current.plan.length > 0 && <details className="mt-2 text-xs text-muted-foreground"><summary>Task plan</summary><ol className="mt-2 list-decimal space-y-1 pl-5">{current.plan.map((step, index) => <li key={index}>{step}</li>)}</ol></details>}</div>}
      {error && <div role="alert" className="shrink-0 border border-border bg-muted p-3 text-xs">{error}{error.startsWith("Sign in") && <Button asChild variant="link" className="h-11"><Link to="/auth">Sign in</Link></Button>}</div>}
      <div ref={log} aria-label="Agent live logs" role="log" className="min-h-40 flex-1 overflow-auto rounded-md border border-border bg-background p-2 font-mono text-xs leading-5" onWheel={() => setFollow(false)} onTouchMove={() => setFollow(false)}>
        {rows.map((row, index) => {
          const title = row.event.replace(/^task\./, "").replaceAll(".", " ");
          const preview = row.text.replace(/\s+/g, " ").trim();
          return <details key={row.id} open={index === rows.length - 1} className="border-b border-border/50 last:border-0">
            <summary className="flex cursor-pointer list-none items-center gap-2 py-2"><span className={cn("h-1.5 w-1.5 shrink-0 rounded-full", row.level === "error" ? "bg-destructive" : row.level === "thinking" ? "bg-violet-400" : row.level === "success" ? "bg-emerald-400" : "bg-muted-foreground")} /><span className="shrink-0 text-[10px] text-muted-foreground">{row.at ? new Date(row.at).toLocaleTimeString() : ""}</span><span className={cn("shrink-0 font-semibold capitalize", row.level === "error" ? "text-destructive" : row.level === "thinking" ? "text-violet-300" : row.level === "success" ? "text-emerald-300" : "text-foreground")}>{title}</span><span className="min-w-0 truncate text-muted-foreground">{preview}</span></summary>
            <p className={cn("whitespace-pre-wrap break-words pb-3 pl-4", row.level === "error" ? "text-destructive" : row.level === "thinking" ? "text-violet-300" : row.level === "success" ? "text-emerald-300" : "text-foreground")}>{row.text}</p>
          </details>;
        })}
        {!rows.length && <div className="flex min-h-44 flex-col items-center justify-center gap-3 text-muted-foreground">{connection === "Connecting" ? <LoaderCircle className="h-5 w-5 animate-spin" /> : <ScrollText className="h-6 w-6" />}<p>{connection === "Connecting" ? "Reading agent task state…" : current ? "No output logs received for this task yet." : "No task logs are available for this agent."}</p></div>}
      </div>
      {current?.result && <details className="max-h-32 shrink-0 overflow-auto text-xs"><summary>Task result</summary><pre className="mt-2 whitespace-pre-wrap break-words">{current.result}</pre></details>}
    </DialogContent></Dialog>
    <AgentAvatarEditor agent={editing ? agent : null} onClose={() => setEditing(false)} />
  </>;
}
