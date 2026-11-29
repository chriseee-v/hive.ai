import { Bot, Gamepad2, Laptop, Monitor, Plug, Server, Smartphone } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";

export const MACHINE_ICONS = { machine: Monitor, server: Server, mcp: Plug, laptop: Laptop, phone: Smartphone, agent: Bot, console: Gamepad2 };
export type MachineIconKey = keyof typeof MACHINE_ICONS;
export function isMachineIcon(value: string): value is MachineIconKey { return Object.hasOwn(MACHINE_ICONS, value); }
export function MachineIconEditor({ name, value, onSelect, onClose }: { name: string | null; value: MachineIconKey; onSelect: (value: MachineIconKey) => void; onClose: () => void }) {
  return <Dialog open={name !== null} onOpenChange={(open) => { if (!open) onClose(); }}><DialogContent className="sm:max-w-sm"><DialogHeader><DialogTitle>Machine icon</DialogTitle><DialogDescription>{name}</DialogDescription></DialogHeader><div className="grid grid-cols-3 gap-3">{Object.entries(MACHINE_ICONS).map(([key, Icon]) => <Button key={key} variant={value === key ? "default" : "outline"} aria-label={`Use ${key} icon`} className="h-20 flex-col" onClick={() => { if (isMachineIcon(key)) onSelect(key); }}><Icon className="size-6!" /><span className="text-xs capitalize">{key}</span></Button>)}</div><Button variant="outline" className="h-11" onClick={onClose}>Close</Button></DialogContent></Dialog>;
}