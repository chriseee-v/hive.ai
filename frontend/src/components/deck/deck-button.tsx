import { Children, isValidElement, forwardRef } from "react";
import { Activity, ArrowDown, ArrowUp, Check, Copy, Download, ExternalLink, Eye, KeyRound, Link2, ListPlus, LoaderCircle, LogOut, Maximize2, Minimize2, Monitor, Moon, Pause, Pencil, Play, Plus, Power, RefreshCw, Save, Search, Send, SkipBack, SkipForward, Square, TerminalSquare, Trash2, X, type LucideIcon } from "lucide-react";
import { Button, type ButtonProps } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const symbols: Record<string, { icon: LucideIcon; label: string }> = {
  "↑": { icon: ArrowUp, label: "Move up" }, "↓": { icon: ArrowDown, label: "Move down" },
  "del": { icon: Trash2, label: "Delete" }, "×": { icon: X, label: "Close" },
  "✕": { icon: X, label: "Close" }, "↗": { icon: ExternalLink, label: "Open" },
  "Previous": { icon: SkipBack, label: "Previous" }, "Next": { icon: SkipForward, label: "Next" },
  "Play": { icon: Play, label: "Play" }, "Pause": { icon: Pause, label: "Pause" }, "Stop": { icon: Square, label: "Stop" },
};
const commands: [RegExp, LucideIcon][] = [
  [/^(loading|saving|searching|validating|sending|opening|starting|pairing|linking|waking|closing|running)…?$/i, LoaderCircle],
  [/^(save|set address)/i, Save], [/^(\+?\s*new|add|launch)/i, Plus],
  [/^(refresh|probe now|rotate|reopen)/i, RefreshCw], [/^(delete|remove|forget|clear)/i, Trash2],
  [/^(approve|paid|mark done|mark all read)/i, Check], [/^(reject|deny|cancel|close|dismiss|hide)/i, X],
  [/^copy$/i, Copy], [/^download/i, Download], [/^search$/i, Search],
  [/^(queue|add to queue)/i, ListPlus], [/^(play|resume|start|wake|press x)/i, Play],
  [/^(on|off)$/i, Power], [/^(rest mode|snooze)/i, Moon], [/^(pair|link)/i, Link2],
  [/^open in/i, ExternalLink], [/^log out/i, LogOut], [/^api token$/i, KeyRound],
  [/^(needs changes|switch)/i, Pencil],
  [/^(restart|re-run)/i, RefreshCw], [/^(send|dispatch)/i, Send], [/^(stop|kill)/i, Square],
  [/^(view logs|logs|log|output|inspect ui)$/i, TerminalSquare], [/^(activity|events)$/i, Activity],
  [/^focus$/i, Monitor], [/^minimize$/i, Minimize2], [/^restore$/i, Maximize2],
  [/^(thumbnails|following|paused · follow)/i, Eye],
];

/** Presentation adapter for existing tab actions; handlers and request bodies stay unchanged. */
export const DeckButton = forwardRef<HTMLButtonElement, ButtonProps>(function DeckButton({ children, className, variant = "ghost", ...props }, ref) {
  const nodes = Children.toArray(children);
  const raw = nodes.every((node) => typeof node === "string" || typeof node === "number") ? nodes.join("").trim() : "";
  const plain = raw.replace(/^[▶■↻❚]+\s*/, "");
  const symbol = symbols[plain];
  const Icon = symbol?.icon ?? commands.find(([pattern]) => pattern.test(plain))?.[1];
  const row = className?.includes("text-left") || className?.includes("flex-col");
  const stacked = row && !className?.split(/\s+/).includes("flex") && !className?.includes("flex-col");
  const label = props["aria-label"] ?? symbol?.label;
  return <Button ref={ref} {...props} {...(label ? { "aria-label": label } : {})} title={props.title ?? label} variant={variant} className={cn(className, "min-h-11 rounded-md transition-transform active:translate-y-px motion-reduce:transform-none", row && "h-auto whitespace-normal justify-start", stacked && "flex-col items-stretch", symbol && "w-11 shrink-0 px-0")}>
    {Icon && !row && !nodes.some(isValidElement) && <Icon aria-hidden="true" className={Icon === LoaderCircle ? "animate-spin" : undefined} />}
    {symbol && !row ? <span className="sr-only">{symbol.label}</span> : raw !== plain ? plain : children}
  </Button>;
});