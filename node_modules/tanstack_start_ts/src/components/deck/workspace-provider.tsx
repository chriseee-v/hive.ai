import { createContext, useContext, useReducer, type ReactNode } from "react";
import type { Tab } from "@/components/deck/hive-provider";
import { workspaceReducer, type WorkspaceState, type WorkspaceAction } from "@/lib/workspace";

const initial: WorkspaceState<Tab> = { enabled: false, tabs: [], focused: null, layout: "columns" };
const WorkspaceContext = createContext<{ state: WorkspaceState<Tab>; dispatch: React.Dispatch<WorkspaceAction<Tab>> } | null>(null);
export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(workspaceReducer<Tab>, initial);
  return <WorkspaceContext.Provider value={{ state, dispatch }}>{children}</WorkspaceContext.Provider>;
}
export function useWorkspace() {
  const context = useContext(WorkspaceContext);
  if (!context) throw new Error("WorkspaceProvider is required");
  return context;
}