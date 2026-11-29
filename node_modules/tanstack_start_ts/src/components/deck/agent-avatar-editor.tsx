import { useRef, useState } from "react";
import { Bot, BrainCircuit, Code2, Network, Search, ShieldCheck, TerminalSquare, Upload, Wrench, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { useAgentAvatars } from "@/components/deck/agent-avatar-provider";
import { validateAgentPhoto, type AgentAvatar, type agentIconKeys } from "@/lib/agent-avatar";

export type AgentIconKey = (typeof agentIconKeys)[number];
export const AGENT_ICONS: Record<AgentIconKey, LucideIcon> = { bot: Bot, code: Code2, research: Search, shield: ShieldCheck, terminal: TerminalSquare, network: Network, tools: Wrench, brain: BrainCircuit };

export function AgentAvatarEditor({ agent, onClose }: { agent: { id: string; name: string } | null; onClose: () => void }) {
  const { avatars, save } = useAgentAvatars();
  const file = useRef<HTMLInputElement>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const current = agent ? avatars[agent.id] : undefined;
  const choose = (avatar: AgentAvatar | null) => {
    if (!agent) return;
    try { save(agent.id, avatar); setError(""); onClose(); } catch { setError("This device could not save the picture. Free some browser storage and try again."); }
  };
  const upload = async (photo: File) => {
    setError(""); setBusy(true);
    let bitmap: ImageBitmap | null = null;
    try {
      validateAgentPhoto(photo);
      bitmap = await createImageBitmap(photo);
      const canvas = document.createElement("canvas"); canvas.width = 256; canvas.height = 256;
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Photo editing is not available on this device.");
      const side = Math.min(bitmap.width, bitmap.height);
      context.drawImage(bitmap, (bitmap.width - side) / 2, (bitmap.height - side) / 2, side, side, 0, 0, 256, 256);
      choose({ kind: "image", url: canvas.toDataURL("image/webp", 0.85) });
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not load this photo."); }
    finally { bitmap?.close(); setBusy(false); }
  };
  return <Dialog open={Boolean(agent)} onOpenChange={(open) => { if (!open) { setError(""); onClose(); } }}><DialogContent className="max-w-md"><DialogHeader><DialogTitle>Agent picture</DialogTitle><DialogDescription>{agent?.name} · saved on this device</DialogDescription></DialogHeader>
    <div className="grid grid-cols-4 gap-2">{Object.entries(AGENT_ICONS).map(([key, Icon]) => <Button key={key} variant={current?.kind === "icon" && current.icon === key ? "secondary" : "outline"} className="h-20 flex-col gap-2 text-xs capitalize" aria-label={`Use ${key} agent icon`} disabled={busy} onClick={() => choose({ kind: "icon", icon: key as AgentIconKey })}><Icon className="size-6!" />{key}</Button>)}</div>
    <input ref={file} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" aria-label="Upload agent photo" onChange={(event) => { const photo = event.target.files?.[0]; event.target.value = ""; if (photo) void upload(photo); }} />
    {error && <p role="alert" className="text-sm text-muted-foreground">{error}</p>}
    <div className="flex flex-wrap gap-2"><Button variant="outline" className="h-11 flex-1" disabled={busy} onClick={() => file.current?.click()}><Upload />{busy ? "Saving…" : "Upload photo"}</Button><Button variant="ghost" className="h-11" disabled={busy} onClick={() => choose(null)}>Reset</Button></div>
  </DialogContent></Dialog>;
}