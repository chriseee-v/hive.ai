import type { Tab } from "@/components/deck/hive-provider";
import type { State } from "@/lib/hive";
import type { DockerStatus } from "@/components/deck/hive-provider";
type ShellAgent = { name: string; specialty?: string; kind: string; state: string; task?: string };
import { cn } from "@/lib/utils";
import { DashboardFrame } from "@/components/deck/dashboard-frame";

type Stat = { label: string; value: string; icon?: string };

/** Shared dashboard navigation around the existing live section panels. */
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
  embedded = false,
}: {
  s: State;
  tab: Tab;
  setTab: (t: Tab) => void;
  sel: string | null;
  onDispatch: () => void;
  onStopAll: () => void;
  swarmPaused?: boolean;
  children: React.ReactNode;
  dockerStatus: DockerStatus | null;
  backendAgents: ShellAgent[];
  embedded?: boolean;
}) {
  const agent = backendAgents[0];
  const dockerContainers = dockerStatus?.containers ?? [];
  const online = dockerContainers.filter((c) => c.running ?? c.state === "running").length;
  const live = backendAgents.filter((item) => item.state === "running").length;

  const meta: Record<Tab, { kicker: string; title: string; stats: Stat[] }> = {
    Swarm: {
      kicker: "T3 CODE AGENTS",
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
    Repos: {
      kicker: "SOURCE REPOSITORIES",
      title: "Repos",
      stats: [
        { label: "Analyzer", value: "T3 Code" },
        { label: "Access", value: "Public + token" },
        { label: "Read", value: "Full source" },
      ],
    },
    Connect: {
      kicker: "SHARE & ONBOARD",
      title: "Connect",
      stats: [
        { label: "Share", value: "QR code" },
        { label: "Discover", value: "WiFi / LAN" },
        { label: "Invite", value: "One-time code" },
      ],
    },
    Automations: { kicker: "WORKFLOW AUTOMATION", title: "Automations", stats: [] },
    Compute: { kicker: "FREE COMPUTE", title: "Compute", stats: [] },
    Browser: { kicker: "IN-APP BROWSER", title: "Browser", stats: [{ label: "Mode", value: "No relay" }, { label: "Execution", value: "Local agent" }, { label: "Control", value: "Click / type / scroll" }] },
    Brain: { kicker: "SECOND BRAIN", title: "Brain", stats: [{ label: "Memory", value: "Facts" }, { label: "Knowledge", value: "Sources + wiki" }, { label: "Scope", value: "Per tenant" }] },
    TestTabs: { kicker: "TEST", title: "Test tabs", stats: [] },
  };
  const m = meta[tab];
  const content = (
      <div className={cn("@container flex min-w-0 flex-col px-4 py-6 lg:px-7",
        (tab === "Chat" || tab === "Automations" || tab === "Brain") && "min-h-0 flex-1 overflow-hidden p-0")}>
        {tab !== "Chat" && tab !== "Inbox" && tab !== "Automations" && tab !== "Brain" && (
          <section className="flex flex-wrap items-end justify-between gap-6 border-b border-border pb-6">
            <div className="min-w-0">
              <div className="font-mono text-[10px] uppercase text-muted-foreground">{m.kicker}</div>
              <h1 className="mt-2 break-words text-3xl font-semibold sm:text-4xl">{m.title}</h1>
            </div>
            <dl className="flex flex-wrap gap-x-7 gap-y-3">
              {m.stats.map((x) => <div key={x.label} className="min-w-0">
                <dt className="font-mono text-[10px] uppercase text-muted-foreground">{x.label}</dt>
                <dd className="mt-1 max-w-64 truncate font-mono text-sm">{x.value}</dd>
              </div>)}
            </dl>
          </section>
        )}
        <main className={cn("flex min-h-0 w-full flex-1 flex-col gap-4",
          (tab === "Chat" || tab === "Automations" || tab === "Brain") ? "overflow-hidden" : "mt-5")}>{children}</main>
      </div>
  );
  if (embedded) {
    if (tab === "Chat" || tab === "Automations" || tab === "Brain") {
      return <div className="flex h-dvh min-h-0 flex-col overflow-hidden bg-background">{content}</div>;
    }
    return content;
  }
  return <DashboardFrame active={tab} contained={tab === "Chat" || tab === "Automations" || tab === "Brain"} actions={{ onDispatch, onStopAll }}>{content}</DashboardFrame>;
}
