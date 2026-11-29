import { useState } from "react";
import { Bot, Pause, Play, Power, X, Pencil, ScrollText } from "lucide-react";
import { AgentStatus } from "@/components/deck/agent-status";
import { Button } from "@/components/ui/button";
import { AgentDetails } from "@/components/deck/agent-details";
import { AgentAvatarEditor } from "@/components/deck/agent-avatar-editor";

type Status = "running" | "idle" | "stopped";
const initial: { id: string; name: string; kind: string; state: Status; task: string }[] = [
  { id: "preview-scout", name: "Scout", kind: "Research agent", state: "running", task: "Reviewing a sample task" },
  { id: "preview-sentinel", name: "Sentinel", kind: "Monitoring agent", state: "idle", task: "Waiting for a sample task" },
  { id: "preview-relay", name: "Relay", kind: "Automation agent", state: "stopped", task: "Sample task stopped" },
];

export function DemoAgents() {
  const [agents, setAgents] = useState(initial);
  const [visible, setVisible] = useState(true);
  const [selected, setSelected] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const inspected = agents.find((agent) => agent.id === selected);
  return <section className="border-t border-border pt-5" aria-label="Demo agents">
    <div className="mb-4 flex flex-wrap items-center justify-between gap-2"><div className="flex items-center gap-2"><Bot className="h-4 w-4" /><h2 className="text-sm font-semibold">Preview agents</h2><span className="font-mono text-[10px] text-muted-foreground">DEMO · NOT CONNECTED</span></div><Button variant="ghost" size="icon" className="h-11 w-11" title={visible ? "Hide preview agents" : "Show preview agents"} aria-label={visible ? "Hide preview agents" : "Show preview agents"} onClick={() => setVisible(!visible)}>{visible ? <X /> : <Bot />}</Button></div>
    {visible && <div className="grid grid-cols-1 gap-4 @xl:grid-cols-3">{agents.map((agent) => <article key={agent.id} className="min-w-0 rounded-md border border-dashed border-border bg-card p-5" aria-label={`${agent.name} demo agent`}>
      <Button variant="ghost" className="h-auto w-full justify-start px-0 py-2 text-left" aria-label={`Open logs for ${agent.name}`} onClick={() => setSelected(agent.id)}><AgentStatus agentId={agent.id} state={agent.state} /><div className="min-w-0"><h3 className="truncate text-xl font-semibold">{agent.name}</h3><p className="mt-1 text-xs text-muted-foreground">{agent.kind}</p></div></Button>
      <p className="mt-5 font-mono text-xs uppercase">{agent.state === "running" ? "Working" : agent.state === "idle" ? "Idle" : "Stopped / killed"}</p>
      <p className="mt-2 min-h-10 text-xs leading-5 text-muted-foreground">{agent.state === "running" ? "Reviewing a sample task" : agent.state === "idle" ? "Waiting for a sample task" : "Sample task stopped"}</p>
      <div className="mt-4 flex border-t border-border pt-3" role="group" aria-label={`${agent.name} preview state`}>{([{ state: "running", label: "Working", icon: Play }, { state: "idle", label: "Idle", icon: Pause }, { state: "stopped", label: "Killed", icon: Power }] as const).map(({ state, label, icon: Icon }) => <Button key={state} variant={agent.state === state ? "secondary" : "ghost"} size="icon" className="h-11 w-11" title={label} aria-label={`${agent.name} ${label}`} aria-pressed={agent.state === state} onClick={() => setAgents((previous) => previous.map((item) => item.id === agent.id ? { ...item, state } : item))}><Icon /></Button>)}</div>
      <div className="mt-2 flex gap-2"><Button variant="ghost" className="h-11 flex-1 justify-start px-0 text-xs" onClick={() => setSelected(agent.id)}><ScrollText />View task logs</Button><Button variant="ghost" size="icon" className="h-11 w-11" aria-label={`Change picture for ${agent.name}`} title="Change agent picture" onClick={() => setEditing(agent.id)}><Pencil /></Button></div>
    </article>)}</div>}
    <AgentDetails agent={inspected ? { ...inspected, demo: true } : null} onClose={() => setSelected(null)} />
    <AgentAvatarEditor agent={agents.find((agent) => agent.id === editing) ?? null} onClose={() => setEditing(null)} />
  </section>;
}