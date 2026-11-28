import { describe, expect, it } from "vitest";
import { buildPersistenceContext, type AccountMemory, type ScopedChatMessage } from "./chat-persistence";

const messages: ScopedChatMessage[] = [
  { id: "m1", user_id: "account-a", thread_id: "chat-1", role: "user", content: "First chat only" },
  { id: "m2", user_id: "account-a", thread_id: "chat-2", role: "user", content: "Second chat only" },
  { id: "m3", user_id: "account-b", thread_id: "chat-1", role: "user", content: "Other account" },
];
const memories: AccountMemory[] = [
  { id: "a1", user_id: "account-a", memory_key: "preference", content: "Use concise replies", enabled: true, source_thread_id: "chat-1" },
  { id: "b1", user_id: "account-b", memory_key: "private", content: "Other account secret", enabled: true, source_thread_id: null },
  { id: "a2", user_id: "account-a", memory_key: "forgotten", content: "Disabled memory", enabled: false, source_thread_id: null },
];
describe("chat persistence scoping", () => {
  it("keeps history inside the selected chat", () => {
    expect(buildPersistenceContext("account-a", "chat-1", messages, memories).conversation.map((m) => m.content)).toEqual(["First chat only"]);
    expect(buildPersistenceContext("account-a", "chat-2", messages, memories).conversation.map((m) => m.content)).toEqual(["Second chat only"]);
  });
  it("shares account memory across that account's chats", () => {
    const first = buildPersistenceContext("account-a", "chat-1", messages, memories);
    const second = buildPersistenceContext("account-a", "chat-2", messages, memories);
    expect(first.account_memory.map((m) => m.content)).toEqual(["Use concise replies"]);
    expect(second.account_memory).toEqual(first.account_memory);
  });
  it("never includes another account's memory or messages", () => {
    const result = buildPersistenceContext("account-b", "chat-1", messages, memories);
    expect(result.conversation.map((m) => m.content)).toEqual(["Other account"]);
    expect(result.account_memory.map((m) => m.content)).toEqual(["Other account secret"]);
  });
  it("does not recall disabled memories", () => {
    expect(buildPersistenceContext("account-a", "chat-1", [], memories).account_memory.some((m) => m.id === "a2")).toBe(false);
  });
  it("requires account identity and a selected chat", () => {
    expect(() => buildPersistenceContext("", "chat-1", messages, memories)).toThrow();
    expect(() => buildPersistenceContext("account-a", "", messages, memories)).toThrow();
  });
});
