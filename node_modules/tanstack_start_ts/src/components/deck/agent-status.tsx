import { Bot, CirclePause, Power, Square } from "lucide-react";
import { cn } from "@/lib/utils";
import { useAgentAvatars } from "@/components/deck/agent-avatar-provider";
import { AGENT_ICONS } from "@/components/deck/agent-avatar-editor";

export function AgentStatus({ state, agentId }: { state: "running" | "idle" | "stopped" | "blocked"; agentId?: string }) {
  const { avatars } = useAgentAvatars();
  const avatar = agentId ? avatars[agentId] : undefined;
  const Icon = avatar?.kind === "icon" ? AGENT_ICONS[avatar.icon] : state === "stopped" ? Power : Bot;
  return <div className={cn("agent-avatar relative grid h-14 w-14 shrink-0 place-items-center rounded-md border border-border bg-background", state === "idle" && "agent-idle", state === "stopped" && "text-muted-foreground")} data-state={state} role="img" aria-label={`Agent ${state}`}>
    {avatar?.kind === "image" ? <img src={avatar.url} alt="" className="h-full w-full rounded-md object-cover" /> : <Icon className="h-7 w-7" />}
    <span className="absolute -bottom-1 -right-1 grid h-5 w-5 place-items-center rounded-sm border border-border bg-card">
      {state === "running" ? <span className="agent-working flex h-3 items-end gap-0.5" aria-hidden="true"><i /><i /><i /></span> : state === "blocked" ? <CirclePause className="h-3 w-3" /> : state === "stopped" ? <Square className="h-2.5 w-2.5" /> : <span className="h-1.5 w-1.5 rounded-full bg-foreground" />}
    </span>
  </div>;
}