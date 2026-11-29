import { expect, it } from "vitest";
import { nextQueuedMessage } from "./chat-queue";
const queue = [{ id: "1", threadId: "a", text: "first" }, { id: "2", threadId: "b", text: "private" }, { id: "3", threadId: "a", text: "second" }];
it("sends messages FIFO within the selected chat", () => { expect(nextQueuedMessage(queue, "a", false)?.text).toBe("first"); expect(nextQueuedMessage(queue.slice(1), "a", false)?.text).toBe("second"); });
it("does not send while an active task or failed request blocks the queue", () => { expect(nextQueuedMessage(queue, "a", true)).toBeUndefined(); });
it("never dispatches another chat's queued messages", () => { expect(nextQueuedMessage(queue, "c", false)).toBeUndefined(); });
