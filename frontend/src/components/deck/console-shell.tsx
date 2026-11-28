import { useEffect, useState } from "react";
import { Link } from "@tanstack/react-router";
import type { Tab } from "@/components/deck/hive-provider";
import type { State } from "@/lib/hive";
import type { DockerStatus } from "@/components/deck/hive-provider";
type ShellAgent = { name: string; specialty?: string; kind: string; state: string; task?: string };
import { cn } from "@/lib/utils";
import { CommandPalette } from "@/components/deck/command-palette";

type Stat = { label: string; value: string; icon?: string };

/** Console-style home: full-bleed art per section, a tile shelf as navigation, big title + stats. */
export function ConsoleShell({
  s,
  tab,
  setTab,
  sel,
  onDispatch,
  onStopAll,
  children,
  dockerStatus,
  backendAgents,
}: {
  s: State;
  tab: Tab;
  setTab: (t: Tab) => void;
  sel: string | null;
  onDispatch: () => void;
  onStopAll: () => void;
  children: React.ReactNode;
  dockerStatus: DockerStatus | null;
  backendAgents: ShellAgent[];
}) {
  const agent = backendAgents[0];
  const dockerContainers = dockerStatus?.containers ?? [];
  const online = dockerContainers.filter((c) => c.running ?? c.state === "running").length;
  const live = backendAgents.filter((item) => item.state === "running").length;

  const sq =
    "grid h-11 min-w-11 place-items-center border border-border px-4 font-mono text-[11px] uppercase tracking-wider active:bg-foreground active:text-background";
  void setTab;
  const tiles: { tab: Tab; title: string; sub: string; glyph: string }[] = [
    {
      tab: "Swarm",
      title: "Swarm",
      sub: `${backendAgents.filter((item) => item.state === "running").length} live`,
      glyph: "o",
    },
    { tab: "Hardware", title: "Hardware", sub: "live telemetry", glyph: "[]" },
    {
      tab: "Containers",
      title: "Containers",
      sub: `${online}/${dockerContainers.length} up`,
      glyph: "[]",
    },
    { tab: "Logs", title: "Logs", sub: "backend events", glyph: "=" },
    { tab: "Map", title: "Machines", sub: "map & control", glyph: "M" },
    { tab: "Work", title: "Work", sub: "projects & time", glyph: "W" },
    { tab: "Hours", title: "Hours", sub: "project timers", glyph: "H" },
    { tab: "Money", title: "Money", sub: "bills & spending", glyph: "£" },
    { tab: "Devices", title: "Devices", sub: "alarms & phones", glyph: "D" },
    { tab: "PlayStation", title: "PlayStation", sub: "console power", glyph: "P" },
    { tab: "Inbox", title: "Inbox", sub: "review & decide", glyph: "I" },
    { tab: "Servers", title: "Servers", sub: "watched hosts", glyph: "S" },
    { tab: "Audit", title: "Audit", sub: "devices & trail", glyph: "A" },
    { tab: "Changes", title: "Changes", sub: "live systems", glyph: "C" },
    { tab: "Review", title: "Review", sub: "approvals", glyph: "R" },
    { tab: "Blueprints", title: "Blueprints", sub: "validated graphs", glyph: "B" },
    { tab: "Music", title: "Music", sub: "synced player", glyph: "♪" },
    { tab: "Chat", title: "Command Centre", sub: "chat", glyph: "@" },
  ];
  const meta: Record<Tab, { kicker: string; title: string; stats: Stat[] }> = {
    Swarm: {
      kicker: "BACKEND AGENTS",
      title: agent ? `${agent.name} - ${agent.kind}` : "Swarm",
      stats: [
        { label: "Status", value: agent?.state ?? "-" },
        { label: "Registered", value: `${backendAgents.length}` },
        {
          label: "Running",
          value: `${backendAgents.filter((item) => item.state === "running").length}`,
          icon: "*",
        },
      ],
    },
    Hardware: {
      kicker: "HOST TELEMETRY",
      title: "Hardware",
      stats: [
        { label: "CPU load", value: "Live below" },
        { label: "GPU load", value: "Live below" },
        { label: "GPU temp", value: "Live below", icon: "*" },
      ],
    },
    Containers: {
      kicker: "DOCKER CLUSTER",
      title: "Containers",
      stats: [
        { label: "Online", value: `${online}` },
        {
          label: "Restarting",
          value: `${
            dockerContainers.filter((c) =>
              String(c.status ?? "")
                .toLowerCase()
                .includes("restart"),
            ).length
          }`,
        },
        {
          label: "Unhealthy",
          value: `${
            dockerContainers.filter((c) =>
              String(c.status ?? "")
                .toLowerCase()
                .includes("unhealthy"),
            ).length
          }`,
          icon: "*",
        },
      ],
    },
    Logs: {
      kicker: "EVENT STREAM",
      title: "Logs",
      stats: [
        { label: "Source", value: "Windows host" },
        { label: "Agents", value: `${backendAgents.length}` },
        {
          label: "Awaiting input",
          value: `${backendAgents.filter((g) => g.state === "blocked").length}`,
          icon: "*",
        },
      ],
    },
    Map: {
      kicker: "CONNECTED MACHINES",
      title: "Machines",
      stats: [
        { label: "This PC", value: "Local" },
        { label: "Status", value: "Online", icon: "*" },
        { label: "Control", value: "Apps · Tabs · Screen" },
      ],
    },
    Work: {
      kicker: "PERSISTENT WORK",
      title: "Work",
      stats: [
        { label: "Storage", value: "Windows SQLite" },
        { label: "Projects", value: "Live below" },
        { label: "Timers", value: "Live below" },
      ],
    },
    Hours: {
      kicker: "TIME TRACKING",
      title: "Hours",
      stats: [
        { label: "Storage", value: "Windows host" },
        { label: "Timer", value: "One at a time" },
        { label: "History", value: "14 days" },
      ],
    },
    Money: {
      kicker: "BILLS & SPENDING",
      title: "Money",
      stats: [
        { label: "Bills", value: "Live below" },
        { label: "Source", value: "Manual + bank CSV" },
        { label: "Card data", value: "Last 4 only" },
      ],
    },
    Devices: {
      kicker: "ALARMS & PHONES",
      title: "Devices",
      stats: [
        { label: "Alarms", value: "Live below" },
        { label: "Heartbeats", value: "Every 30 s" },
        { label: "Delivery", value: "Open clients" },
      ],
    },
    PlayStation: {
      kicker: "LOCAL CONSOLE",
      title: "PlayStation 5",
      stats: [
        { label: "Power", value: "Live below" },
        { label: "Transport", value: "Remote Play · LAN" },
        { label: "Credentials", value: "This host only" },
      ],
    },
    Inbox: {
      kicker: "REVIEW INBOX",
      title: "Inbox",
      stats: [
        { label: "Source", value: "Chat emails" },
        { label: "Folders", value: "Inbox · Approved" },
        { label: "Attachments", value: "On disk" },
      ],
    },
    Servers: {
      kicker: "OTHER HOSTS",
      title: "Servers",
      stats: [
        { label: "Probe", value: "TCP every 15 s" },
        { label: "Live", value: "Live below" },
        { label: "Scope", value: "Lan / Tailscale" },
      ],
    },
    Audit: {
      kicker: "DEVICES & TRAIL",
      title: "Audit",
      stats: [
        { label: "Sign-in", value: "One pass per device" },
        { label: "Trail", value: "90 days" },
        { label: "Access", value: "Approve or deny" },
      ],
    },
    Changes: {
      kicker: "LIVE SYSTEMS",
      title: "Changes",
      stats: [
        { label: "Window", value: "Last 5 days" },
        { label: "Order", value: "Newest first" },
        { label: "Source", value: "Chat reports only" },
      ],
    },
    Review: {
      kicker: "ACTION REVIEW",
      title: "Review",
      stats: [
        { label: "Source", value: "Live backend tasks" },
        { label: "Scope", value: "Major changes only" },
        { label: "Approval", value: "Explicit" },
      ],
    },
    Blueprints: {
      kicker: "WORKFLOW GRAPHS",
      title: "Blueprints",
      stats: [
        { label: "Source", value: "Windows host files" },
        { label: "Validation", value: "Live" },
        { label: "Demo data", value: "None" },
      ],
    },
    Music: {
      kicker: "SYNCED MUSIC",
      title: "Music",
      stats: [
        { label: "Player", value: "Snapcast container" },
        { label: "Queue", value: "URL player" },
        { label: "Speakers", value: "Live below" },
      ],
    },
    Chat: { kicker: "LOCAL AGENTS", title: "Command Centre", stats: [] },
    Lights: { kicker: "LIGHTS", title: "Bojia LED", stats: [] },
  };
  const m = meta[tab];
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => {
    setNow(new Date());
    const t = setInterval(() => setNow(new Date()), 15000);
    return () => clearInterval(t);
  }, []);

  return (
    <div
      className={cn(
        "relative flex flex-col bg-background text-foreground",
        tab === "Chat" ? "h-screen min-h-0 overflow-hidden" : "min-h-screen overflow-x-hidden",
      )}
    >
      {/* plain backdrop: the deck's own colour scheme, no artwork */}

      <div
        className={cn(
          "relative flex flex-col px-4 pb-20 pt-4 sm:px-8",
          tab === "Chat" ? "min-h-0 flex-1 overflow-hidden" : "min-h-screen",
        )}
      >
        {/* top bar - same square, mono look as Today */}
        <header className="flex flex-wrap items-center gap-2">
          <Link to="/today" className={cn(sq, "gap-2")}>
            &lt;- Today
          </Link>
          <span className={cn(sq, "bg-foreground text-background")}>
            {tiles.find((x) => x.tab === tab)?.title}
          </span>
          <button onClick={onDispatch} className={sq}>
            + Dispatch
          </button>
          <CommandPalette tab={tab} setTab={setTab} onDispatch={onDispatch} onStopAll={onStopAll} />
          <span className="ml-auto flex items-center gap-2 font-mono text-[11px] uppercase text-muted-foreground">
            <span className="h-1.5 w-1.5 animate-pulse bg-primary" />
            {`${live} agents live`} - {online} up -
            <span suppressHydrationWarning className="text-foreground">
              {now?.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) ?? "--:--"}
            </span>
          </span>
        </header>

        {/* title + stats */}
        {tab !== "Chat" && (
          <section className="mt-6 border border-border p-6">
            <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
              {m.kicker}
            </div>
            <h1 className="mt-1 truncate font-mono text-4xl uppercase tracking-tight sm:text-5xl">
              {m.title}
            </h1>
            <dl className="mt-4 flex flex-wrap gap-x-10 gap-y-3">
              {m.stats.map((x) => (
                <div key={x.label} className="min-w-0">
                  <dt className="text-xs text-muted-foreground">{x.label}</dt>
                  <dd className="mt-0.5 flex max-w-md items-center gap-2 truncate text-xl font-semibold">
                    {x.icon && <span className="text-primary">{x.icon}</span>}
                    <span className="truncate">{x.value}</span>
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        )}

        {/* section content */}
        <main
          className={cn(
            "mt-6 flex min-h-0 flex-1 flex-col gap-4",
            tab === "Chat" ? "overflow-hidden" : "",
          )}
        >
          {children}
        </main>
      </div>

      {/* hint bar */}
      <footer className="fixed inset-x-0 bottom-0 z-20 flex items-center justify-between gap-3 border-t border-border bg-background/85 backdrop-blur px-4 py-1 text-xs text-muted-foreground sm:px-8">
        <div className="flex gap-2">
          <button onClick={onDispatch} className="flex h-11 items-center gap-2 rounded-full px-3">
            <span className="grid h-5 w-5 place-items-center rounded-full border border-border text-[9px]">
              o
            </span>
            Dispatch
          </button>
          <Link to="/today" className="flex h-11 items-center gap-2 rounded-full px-3">
            <span className="grid h-5 w-5 place-items-center rounded-full border border-border text-[9px]">
              ^
            </span>
            Today
          </Link>
        </div>
        <span className="font-mono">SWARM ONLINE</span>
      </footer>
    </div>
  );
}
