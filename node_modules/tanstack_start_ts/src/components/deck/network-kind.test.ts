import { describe, expect, it } from "vitest";
import { networkKind } from "./network-kind";

describe("Distinct topology entities", () => {
  it("identifies servers separately from connected machines", () => {
    expect(networkKind("server")).toBe("server");
    expect(networkKind("ec2")).toBe("server");
  });
  it("identifies MCP services separately from servers", () => {
    expect(networkKind("mcp_server")).toBe("mcp");
  });
  it("retains the documented machine kinds as machines", () => {
    expect(networkKind("this_pc")).toBe("machine");
    expect(networkKind("hive_agent")).toBe("machine");
    expect(networkKind()).toBe("machine");
  });
});