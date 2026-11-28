import { useEffect, useState } from "react";
import { Command as CommandIcon, CornerDownLeft, Plus, Square } from "lucide-react";
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandShortcut,
} from "@/components/ui/command";
import { TABS, type Tab } from "@/components/deck/hive-provider";

/** One-line hint per tab, so typing "approvals" or "docker" still finds it. */
const HINTS: Record<Tab, string> = {
  Swarm: "backend agents and live tasks",
  Hardware: "CPU, GPU and temperature telemetry",
  Containers: "docker cluster",
  Logs: "backend event stream",
  Map: "machines, windows and screen control",
  Work: "projects, tasks and time",
  Hours: "project timers",
  Money: "bills, payments and spending",
  Devices: "alarms and phones",
  PlayStation: "PS5 power, rest mode and pairing",
  Inbox: "email review and decisions",
  Servers: "watched hosts",
  Audit: "sessions, sign-ins and visit stats",
  Changes: "live systems feed",
  Review: "task approvals",
  Blueprints: "validated plans and canvases",
  Music: "synced queue, speakers and volumes",
  Chat: "command centre chat",
  Lights: "bojia led control",
};

export function CommandPalette({
  tab,
  setTab,
  onDispatch,
  onStopAll,
}: {
  tab: Tab;
  setTab: (tab: Tab) => void;
  onDispatch: () => void;
  onStopAll: () => void;
}) {
  const [open, setOpen] = useState(false);
  const shortcut =
    typeof navigator !== "undefined" && /mac/i.test(navigator.platform) ? "⌘K" : "Ctrl K";

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() === "k" && (event.metaKey || event.ctrlKey)) {
        event.preventDefault();
        setOpen((current) => !current);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const run = (action: () => void) => {
    setOpen(false);
    action();
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex h-11 items-center gap-2 rounded-full border border-border bg-card px-4 font-mono text-[11px] uppercase tracking-wider text-muted-foreground active:scale-95"
        aria-label="Open the command palette"
      >
        <CommandIcon className="h-4 w-4" />
        <span className="hidden sm:inline">Jump to</span>
        <kbd className="hidden border border-border px-1.5 py-0.5 text-[10px] sm:inline">
          {shortcut}
        </kbd>
      </button>

      <CommandDialog open={open} onOpenChange={setOpen}>
        <CommandInput placeholder="Jump to a tab, dispatch a task or stop everything…" />
        <CommandList>
          <CommandEmpty>Nothing matches that.</CommandEmpty>
          <CommandGroup heading="Actions">
            <CommandItem value="dispatch new task agent" onSelect={() => run(onDispatch)}>
              <Plus className="h-4 w-4" />
              <span>Dispatch a task</span>
            </CommandItem>
            <CommandItem value="stop all running tasks cancel" onSelect={() => run(onStopAll)}>
              <Square className="h-4 w-4" />
              <span>Stop all running tasks</span>
            </CommandItem>
          </CommandGroup>
          <CommandGroup heading="Tabs">
            {TABS.map((item) => (
              <CommandItem
                key={item}
                value={`${item} ${HINTS[item]}`}
                onSelect={() => run(() => setTab(item))}
              >
                <CornerDownLeft className="h-4 w-4" />
                <span>{item}</span>
                <span className="ml-2 truncate text-xs text-muted-foreground">{HINTS[item]}</span>
                {item === tab && (
                  <CommandShortcut className="text-primary">current</CommandShortcut>
                )}
              </CommandItem>
            ))}
          </CommandGroup>
        </CommandList>
      </CommandDialog>
    </>
  );
}
