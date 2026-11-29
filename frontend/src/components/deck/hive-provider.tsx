import { createContext, useContext, useEffect, useReducer, useRef, useState } from "react";
import { emptyState, reducer, type Action, type State } from "@/lib/hive";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : (import.meta.env["VITE_COMMAND_CENTRE_API"] ?? "http://127.0.0.1:8001");

export type DockerContainer = {
  id?: string;
  name?: string;
  status?: string;
  state?: string;
  running?: boolean;
  [key: string]: unknown;
};
export type DockerStatus = {
  docker_running: boolean;
  containers: DockerContainer[];
  error?: string;
};

export type Tab =
  | "Swarm"
  | "Hardware"
  | "Containers"
  | "Logs"
  | "Map"
  | "Work"
  | "Hours"
  | "Money"
  | "Devices"
  | "PlayStation"
  | "Inbox"
  | "Servers"
  | "Audit"
  | "Changes"
  | "Review"
  | "Blueprints"
  | "Music"
  | "Chat"
  | "Lights"
  | "Repos"
  | "Connect"
  | "Automations"
  | "Compute";
export const TABS: Tab[] = [
  "Swarm",
  "Hardware",
  "Containers",
  "Logs",
  "Map",
  "Work",
  "Hours",
  "Money",
  "Devices",
  "PlayStation",
  "Inbox",
  "Servers",
  "Audit",
  "Changes",
  "Review",
  "Blueprints",
  "Music",
  "Chat",
  "Lights",
  "Repos",
  "Connect",
  "Automations",
  "Compute",
];
function hiveReducer(s: State, a: Action) {
  return reducer(s, a);
}

interface Ctx {
  s: State;
  dispatch: React.Dispatch<Action>;
  sel: string | null;
  setSel: (id: string | null) => void;
  lastTab: Tab;
  setLastTab: (t: Tab) => void;
  seen: React.MutableRefObject<Set<number>>;
  dockerStatus: DockerStatus | null;
}
const HiveCtx = createContext<Ctx | null>(null);

// Lives in the root layout so navigation state survives moving between Today and the deck.
export function HiveProvider({ children }: { children: React.ReactNode }) {
  const [s, dispatch] = useReducer(hiveReducer, undefined, emptyState);
  const [sel, setSel] = useState<string | null>("forge");
  const [lastTab, setLastTab] = useState<Tab>("Swarm");
  const seen = useRef(new Set<number>());
  const [dockerStatus, setDockerStatus] = useState<DockerStatus | null>(null);

  useEffect(() => {
    let alive = true;
    const load = () =>
      fetch(`${API}/api/docker/status`)
        .then((r) => r.json())
        .then((data) => {
          if (alive) setDockerStatus(data);
        })
        .catch(() => {
          if (alive)
            setDockerStatus({ docker_running: false, containers: [], error: "Docker API error" });
        });
    void load();
    const t = setInterval(load, 5000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);

  return (
    <HiveCtx.Provider value={{ s, dispatch, sel, setSel, lastTab, setLastTab, seen, dockerStatus }}>
      {children}
    </HiveCtx.Provider>
  );
}

export function useHive() {
  const c = useContext(HiveCtx);
  if (!c) throw new Error("useHive outside HiveProvider");
  return c;
}
