import { describe, expect, it } from "vitest";
import { agentAvatarSchema, validateAgentPhoto } from "./agent-avatar";
describe("agent picture preferences", () => {
  it("accepts known icons but not arbitrary markup or external image URLs", () => {
    expect(agentAvatarSchema.parse({ kind: "icon", icon: "research" })).toEqual({ kind: "icon", icon: "research" });
    expect(agentAvatarSchema.safeParse({ kind: "image", url: "https://example.com/tracker.png" }).success).toBe(false);
    expect(agentAvatarSchema.safeParse({ kind: "image", url: "data:image/svg+xml;base64,PHN2Zz4=" }).success).toBe(false);
  });
  it("rejects oversized photos and executable image formats", () => {
    expect(() => validateAgentPhoto({ type: "image/png", size: 6 * 1024 * 1024 })).toThrow();
    expect(() => validateAgentPhoto({ type: "image/svg+xml", size: 1024 })).toThrow();
    expect(() => validateAgentPhoto({ type: "image/jpeg", size: 1024 })).not.toThrow();
  });
});