import { describe, expect, it } from "vitest";
import { conversationTitle } from "./chat-title";

describe("backend conversation title", () => {
  it("uses the backend task topic over the saved placeholder", () => {
    expect(conversationTitle("Inspect Docker health", "New conversation")).toBe("Inspect Docker health");
  });
  it("keeps the saved backend title until a new title arrives", () => {
    expect(conversationTitle("  ", "Inspect Docker health")).toBe("Inspect Docker health");
  });
  it("does not invent a topic before the backend supplies one", () => {
    expect(conversationTitle()).toBe("New conversation");
  });
});
