import { z } from "zod";

export const agentTaskSchema = z.object({ id: z.string(), prompt: z.string(), agent_id: z.string(), status: z.string(), created_at: z.string(), updated_at: z.string().optional(), plan: z.array(z.string()).default([]), result: z.string().nullable().optional(), error: z.string().nullable().optional() });
export type AgentTask = z.infer<typeof agentTaskSchema>;
export const taskEventSchema = z.object({ id: z.string().optional(), type: z.string(), task_id: z.string().optional(), sequence: z.number().int().nonnegative().optional(), created_at: z.string().optional(), payload: z.record(z.unknown()).default({}) });
export type TaskEvent = z.infer<typeof taskEventSchema>;
export type AgentLogRow = { id: string; at: string; event: string; text: string; level: "info" | "success" | "error" | "thinking"; sequence: number };
export function eventLogRow(event: TaskEvent): AgentLogRow | null {
  if (event.type === "task.snapshot") return null;
  const value = event.payload["text"] ?? event.payload["error"] ?? event.payload["result"] ?? event.payload["message"] ?? event.payload["tool"];
  const text = typeof value === "string" ? value : value === undefined ? event.type.replace(/^task\./, "").replaceAll(".", " ") : JSON.stringify(value, null, 2);
  return { id: event.id ?? `${event.task_id ?? "task"}:${event.sequence ?? 0}:${event.type}:${text}`, at: event.created_at ?? "", event: event.type, text, level: /failed|error|cancelled|rejected/.test(event.type) ? "error" : /completed/.test(event.type) ? "success" : /thinking/.test(event.type) ? "thinking" : "info", sequence: event.sequence ?? 0 };
}
export function mergeLogRows(previous: AgentLogRow[], incoming: AgentLogRow[]): AgentLogRow[] {
  const ids = new Set(previous.map((row) => row.id));
  return [...previous, ...incoming.filter((row) => { if (ids.has(row.id)) return false; ids.add(row.id); return true; })].slice(-500);
}