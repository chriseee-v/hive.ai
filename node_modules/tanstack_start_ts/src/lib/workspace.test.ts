import { describe, expect, it } from "vitest";
import { workspaceReducer, workspaceSnapshot, type WorkspaceState } from "./workspace";

const initial: WorkspaceState<string> = { enabled: false, tabs: [], focused: null, layout: "columns" };
describe("multi-view workspace", () => {
  it("opens Command Centre alongside the current section", () => {
    expect(workspaceReducer(initial, { type: "open", current: "Hardware", tab: "Chat", split: true })).toMatchObject({ enabled: true, tabs: ["Hardware", "Chat"], focused: "Chat" });
  });
  it("keeps opened sections and focuses existing panes without duplicates", () => {
    const split = workspaceReducer(initial, { type: "open", current: "Hardware", tab: "Containers", split: true });
    expect(workspaceReducer(split, { type: "open", current: "Containers", tab: "Hardware" }).tabs).toEqual(["Hardware", "Containers"]);
  });
  it("removes closed sections from agent context", () => {
    const split = workspaceReducer(initial, { type: "open", current: "Hardware", tab: "Chat", split: true });
    const closed = workspaceReducer(split, { type: "close", tab: "Hardware" });
    expect(workspaceSnapshot(closed, "Chat", (tab) => tab).open_tabs).toEqual([{ tab: "Chat", label: "Chat" }]);
  });
  it("cannot close the last remaining pane", () => {
    const one = workspaceReducer(initial, { type: "toggle", current: "Hardware" });
    expect(workspaceReducer(one, { type: "close", tab: "Hardware" }).tabs).toEqual(["Hardware"]);
  });
  it("exits split screen keeping the focused section", () => {
    const split = workspaceReducer(initial, { type: "open", current: "Hardware", tab: "Chat", split: true });
    expect(workspaceReducer(split, { type: "toggle", current: "Chat" })).toMatchObject({ enabled: false, tabs: ["Chat"] });
  });
  it("includes all open tabs and focus in each agent request snapshot", () => {
    const split = workspaceReducer(initial, { type: "open", current: "Hardware", tab: "Chat", split: true });
    expect(workspaceSnapshot(split, "Chat", (tab) => tab === "Chat" ? "Command Centre" : tab)).toEqual({ schema_version: 1, source: "hivedeck", mode: "multi_view", layout: "columns", focused_tab: "Chat", open_tabs: [{ tab: "Hardware", label: "Hardware" }, { tab: "Chat", label: "Command Centre" }] });
  });
});