import { z } from "zod";

export const agentBuildSchema = z.object({
  name: z.string().trim().min(1).max(80),
  description: z.string().trim().min(1).max(500),
  instructions: z.string().trim().min(1).max(8000),
  provider: z.enum(["ollama", "codex", "claude", "opencode"]),
  model: z.string().trim().max(120),
  machine_id: z.string().trim().min(1).max(120),
  tools: z.array(z.string().trim().min(1)).max(50),
});
export type AgentBuildInput = z.infer<typeof agentBuildSchema>;
export function agentBuildRequest(input: AgentBuildInput) {
  return { schema_version: 1, action: "build_agent", agent: { ...agentBuildSchema.parse(input), enabled: false, requires_approval: true }, auto_start: false };
}