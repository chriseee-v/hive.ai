import { describe, expect, it } from "vitest";
import { eventLogRow, mergeLogRows, taskEventSchema } from "./agent-logs";
describe("agent log streaming", () => {
  it("displays backend task output and timestamp without generating task details", () => {
    const row = eventLogRow(taskEventSchema.parse({ id: "task-1:1", sequence: 1, created_at: "2026-11-29T04:59:00Z", type: "task.output", payload: { text: "Reading GPU usage from the host" } }));
    expect(row?.text).toBe("Reading GPU usage from the host");
    expect(row?.at).toBe("2026-11-29T04:59:00Z");
  });
  it("does not duplicate replayed logs after reconnect", () => {
    const row = eventLogRow(taskEventSchema.parse({ id: "task-1:1", type: "task.output", payload: { text: "Reading CPU" } }));
    if (!row) throw new Error("Expected output row");
    expect(mergeLogRows([row], [row])).toHaveLength(1);
  });
  it("keeps task snapshots separate from output logs", () => {
    expect(eventLogRow(taskEventSchema.parse({ type: "task.snapshot", payload: { prompt: "Read CPU", status: "running" } }))).toBeNull();
  });
});