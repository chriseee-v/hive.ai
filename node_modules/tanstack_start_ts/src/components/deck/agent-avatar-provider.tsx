import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { z } from "zod";
import { agentAvatarSchema, type AgentAvatar } from "@/lib/agent-avatar";

const Context = createContext<{ avatars: Record<string, AgentAvatar>; save: (id: string, avatar: AgentAvatar | null) => void } | null>(null);
export function AgentAvatarProvider({ children }: { children: ReactNode }) {
  const [avatars, setAvatars] = useState<Record<string, AgentAvatar>>({});
  useEffect(() => { try { setAvatars(z.record(agentAvatarSchema).parse(JSON.parse(localStorage.getItem("hd.agentAvatars") ?? "{}"))); } catch { /* Ignore invalid or obsolete device preferences. */ } }, []);
  const save = (id: string, avatar: AgentAvatar | null) => {
    const next = { ...avatars };
    if (avatar) next[id] = agentAvatarSchema.parse(avatar); else delete next[id];
    localStorage.setItem("hd.agentAvatars", JSON.stringify(next));
    setAvatars(next);
  };
  return <Context.Provider value={{ avatars, save }}>{children}</Context.Provider>;
}
export function useAgentAvatars() {
  const value = useContext(Context);
  if (!value) throw new Error("AgentAvatarProvider is required");
  return value;
}