export type WorkspaceState<T extends string> = { enabled: boolean; tabs: T[]; focused: T | null; layout: "columns" | "rows" | "grid" };
export type WorkspaceAction<T extends string> =
  | { type: "toggle"; current: T }
  | { type: "open"; tab: T; current: T; split?: boolean }
  | { type: "close"; tab: T }
  | { type: "layout"; layout: WorkspaceState<T>["layout"] };

export function workspaceReducer<T extends string>(state: WorkspaceState<T>, action: WorkspaceAction<T>): WorkspaceState<T> {
  if (action.type === "layout") return { ...state, layout: action.layout };
  if (action.type === "toggle") return { ...state, enabled: !state.enabled, tabs: [action.current], focused: action.current };
  if (action.type === "open") {
    const enabled = state.enabled || Boolean(action.split);
    const existing = state.enabled ? state.tabs : [action.current];
    return { ...state, enabled, tabs: enabled ? [...new Set([...existing, action.tab])] : [action.tab], focused: action.tab };
  }
  const tabs = state.tabs.filter((tab) => tab !== action.tab);
  if (!tabs.length) return state;
  return { ...state, tabs, focused: state.focused === action.tab ? tabs[0] ?? null : state.focused };
}

export function workspaceSnapshot<T extends string>(state: WorkspaceState<T>, current: T, label: (tab: T) => string) {
  const tabs = state.enabled && state.tabs.length ? state.tabs : [current];
  return {
    schema_version: 1 as const,
    source: "hivedeck" as const,
    mode: state.enabled ? "multi_view" : "single_view",
    layout: state.layout,
    focused_tab: state.focused && tabs.includes(state.focused) ? state.focused : current,
    open_tabs: tabs.map((tab) => ({ tab, label: label(tab) })),
  };
}