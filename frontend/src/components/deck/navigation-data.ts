import { Activity, AudioLines, Bot, Box, BriefcaseBusiness, Brain, CalendarDays, Clock3, Cpu, FileClock, FlaskConical, Gamepad2, GitBranch, Globe, Inbox, LampDesk, LayoutDashboard, MessageSquare, Monitor, Network, ScrollText, Server, ShieldCheck, Wallet, Github, Share2, Workflow, Zap, type LucideIcon } from "lucide-react";
import type { Tab } from "@/components/deck/hive-provider";

export const SECTION_META: Record<Tab, { label: string; icon: LucideIcon; hint: string; group: string }> = {
  Swarm: { label: "Swarm", icon: Bot, hint: "Agents and live tasks", group: "Command" },
  Chat: { label: "Command Centre", icon: MessageSquare, hint: "T3 Code and local agents", group: "Command" },
  Map: { label: "Machines", icon: Network, hint: "Machines, MCPs and connections", group: "Command" },
  Review: { label: "Review", icon: ShieldCheck, hint: "Task approvals", group: "Command" },
  Hardware: { label: "Hardware", icon: Cpu, hint: "CPU, GPU and memory", group: "Systems" },
  Containers: { label: "Containers", icon: Box, hint: "Docker health and logs", group: "Systems" },
  Servers: { label: "Servers", icon: Server, hint: "Watched hosts", group: "Systems" },
  Logs: { label: "Logs", icon: ScrollText, hint: "Event stream", group: "Systems" },
  Devices: { label: "Devices", icon: Monitor, hint: "Paired devices and alarms", group: "Systems" },
  Audit: { label: "Audit", icon: FileClock, hint: "Sessions and sign-ins", group: "Systems" },
  Changes: { label: "Changes", icon: Activity, hint: "System change history", group: "Systems" },
  Work: { label: "Jobs", icon: BriefcaseBusiness, hint: "Agent task queue (Kanban)", group: "Workspace" },
  Brain: { label: "Brain", icon: Brain, hint: "Second brain memory, sources and wiki", group: "Workspace" },
  Hours: { label: "Hours", icon: Clock3, hint: "Time entries and timers", group: "Workspace" },
  Money: { label: "Money", icon: Wallet, hint: "Bills and spending", group: "Workspace" },
  Inbox: { label: "Inbox", icon: Inbox, hint: "Messages and decisions", group: "Workspace" },
  Blueprints: { label: "Blueprints", icon: GitBranch, hint: "Plans and workflow graphs", group: "Workspace" },
  Music: { label: "Music", icon: AudioLines, hint: "Player and speakers", group: "Personal" },
  PlayStation: { label: "PlayStation", icon: Gamepad2, hint: "Console and games", group: "Personal" },
  Lights: { label: "Lights", icon: LampDesk, hint: "Connected lighting", group: "Personal" },
  Repos: { label: "Repos", icon: Github, hint: "GitHub repository analysis", group: "Workspace" },
  Connect: { label: "Connect", icon: Share2, hint: "Share QR, scan WiFi devices, invite", group: "Command" },
  Automations: { label: "Automations", icon: Workflow, hint: "n8n workflow automation", group: "Workspace" },
  Compute: { label: "Compute", icon: Zap, hint: "Kaggle, Colab, backup hosts", group: "Systems" },
  Browser: { label: "Browser", icon: Globe, hint: "Live browser preview and DOM inspection", group: "Workspace" },
  TestTabs: { label: "Test tabs", icon: FlaskConical, hint: "Test tab", group: "Workspace" },
};
export const NAV_GROUPS = ["Command", "Systems", "Workspace", "Personal"];
export const TOP_TABS: Tab[] = ["Swarm", "Chat", "Map", "Hardware", "Containers"];
export const TodayIcon = CalendarDays;
export const BrandIcon = LayoutDashboard;