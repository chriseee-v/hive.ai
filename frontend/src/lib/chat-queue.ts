export interface QueuedMessage { id: string; threadId: string; text: string }
export function nextQueuedMessage(queue: QueuedMessage[], threadId: string | undefined, blocked: boolean): QueuedMessage | undefined {
  return blocked ? undefined : queue.find((item) => item.threadId === threadId);
}
