/** Backend migration contract. Do not trust these client IDs for authorization. */
export interface ScopedChatMessage {
  id: string;
  user_id: string;
  thread_id: string;
  role: "user" | "assistant";
  content: string;
}

export interface AccountMemory {
  id: string;
  user_id: string;
  memory_key: string;
  content: string;
  enabled: boolean;
  source_thread_id: string | null;
}

export interface PersistenceRepository {
  /** Implementation validates bearer identity and thread ownership first. */
  loadMessages(threadId: string): Promise<ScopedChatMessage[]>;
  loadAccountMemories(): Promise<AccountMemory[]>;
  /** Upsert by (verified account ID, memory_key), not by source thread. */
  saveMemory(memory: Pick<AccountMemory, "memory_key" | "content" | "source_thread_id">): Promise<AccountMemory>;
  forgetMemory(memoryId: string): Promise<void>;
}

export interface PersistenceContext {
  version: 1;
  thread_id: string;
  conversation: Array<Pick<ScopedChatMessage, "id" | "role" | "content">>;
  account_memory: Array<Pick<AccountMemory, "id" | "memory_key" | "content">>;
}

/** Defense in depth; the repository must also enforce these scopes through RLS. */
export function buildPersistenceContext(
  verifiedAccountId: string,
  ownedThreadId: string,
  messages: ScopedChatMessage[],
  memories: AccountMemory[],
): PersistenceContext {
  if (!verifiedAccountId.trim() || !ownedThreadId.trim()) {
    throw new Error("A verified account and owned thread are required");
  }
  return {
    version: 1,
    thread_id: ownedThreadId,
    conversation: messages
      .filter((message) => message.user_id === verifiedAccountId && message.thread_id === ownedThreadId)
      .map(({ id, role, content }) => ({ id, role, content })),
    account_memory: memories
      .filter((memory) => memory.user_id === verifiedAccountId && memory.enabled)
      .map(({ id, memory_key, content }) => ({ id, memory_key, content })),
  };
}
