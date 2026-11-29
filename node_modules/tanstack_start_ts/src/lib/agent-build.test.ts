import { expect, it } from "vitest";
import { agentBuildRequest } from "./agent-build";
const input = { name: "Scout", description: "Research", instructions: "Summarize findings", provider: "ollama" as const, model: "", machine_id: "local", tools: ["web_search"] };
it("sends a versioned build-agent specification with the chosen tools and target", () => {
  const payload = agentBuildRequest(input);
  expect(payload.action).toBe("build_agent");
  expect(payload.schema_version).toBe(1);
  expect(payload.agent.tools).toEqual(["web_search"]);
  expect(payload.agent.machine_id).toBe("local");
});
it("builds disabled agents without automatic execution", () => {
  expect(agentBuildRequest(input).auto_start).toBe(false);
  expect(agentBuildRequest(input).agent.enabled).toBe(false);
  expect(agentBuildRequest(input).agent.requires_approval).toBe(true);
});
it("rejects an empty agent specification", () => {
  expect(() => agentBuildRequest({ ...input, name: "" })).toThrow();
});