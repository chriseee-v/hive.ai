import { useEffect, useState } from "react";
import { Command as CommandIcon, Plus, Square } from "lucide-react";
import { Button } from "@/components/ui/button";
import { SECTION_META } from "@/components/deck/navigation-data";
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
  Repos: "GitHub repository analysis",
  Connect: "Share QR, scan WiFi devices, invite",
  Automations: "n8n workflow automation",
  Compute: "Kaggle, Colab, backup hosts",
  Browser: "in-app browser preview and control",
  Brain: "second brain memory sources wiki",
  TestTabs: "test tab",
};

export function CommandPalette({
  tab,
  setTab,
  onDispatch,
  onStopAll,
}: {
  tab: Tab;
  setTab: (tab: Tab) => void;
  onDispatch?: () => void;
  onStopAll?: () => void;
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
      <Button
        variant="outline"
        type="button"
        onClick={() => setOpen(true)}
        className="h-11 shrink-0 gap-2 rounded-md bg-background px-3 font-mono text-[11px] text-muted-foreground"
        aria-label="Open the command palette"
      >
        <CommandIcon className="h-4 w-4" />
        <span className="hidden sm:inline">Jump to</span>
        <kbd className="hidden border border-border px-1.5 py-0.5 text-[10px] xl:inline">
          {shortcut}
        </kbd>
      </Button>

      <CommandDialog open={open} onOpenChange={setOpen}>
        <CommandInput placeholder="Jump to a tab, dispatch a task or stop everything…" />
        <CommandList>
          <CommandEmpty>Nothing matches that.</CommandEmpty>
          {(onDispatch || onStopAll) && <CommandGroup heading="Actions">
            {onDispatch &&
            <CommandItem value="dispatch new task agent" onSelect={() => run(onDispatch)}>
              <Plus className="h-4 w-4" />
              <span>Dispatch a task</span>
            </CommandItem>}
            {onStopAll &&
            <CommandItem value="stop all running tasks cancel" onSelect={() => run(onStopAll)}>
              <Square className="h-4 w-4" />
              <span>Stop all running tasks</span>
            </CommandItem>}
          </CommandGroup>}
          <CommandGroup heading="Tabs">
            {TABS.map((item) => { const Icon = SECTION_META[item].icon; return (
              <CommandItem
                key={item}
                value={`${item} ${HINTS[item]}`}
                onSelect={() => run(() => setTab(item))}
              >
                <Icon className="h-4 w-4" />
                <span>{SECTION_META[item].label}</span>
                <span className="ml-2 truncate text-xs text-muted-foreground">{HINTS[item]}</span>
                {item === tab && (
                  <CommandShortcut className="text-primary">current</CommandShortcut>
                )}
              </CommandItem>
            ); })}
          </CommandGroup>
        </CommandList>
      </CommandDialog>
    </>
  );
}
