# Hivedeck: per-chat history and per-account memory

## Status and scope

This is a migration-ready architecture, not an applied database migration. The live chat, task API and approval flow are unchanged. The typed contract and isolation tests are in `frontend/src/lib/chat-persistence.ts` and its adjacent test file. No new model calls or automatic memory extraction are introduced.

The target behavior:
- Each chat owns its messages, task traces and optional summary.
- Durable memory belongs to the authenticated account and is available in all its chats.
- Opening a new chat starts with no previous chat messages, but retains that account's approved memories.
- Deleting a chat deletes its messages; account memory survives. Forgetting a memory removes it from future context without deleting chat history.
- Switching accounts clears loaded chat, memory, task and query-cache state before loading the new account.

## Existing system: important migration gaps

The current Cloud schema already has `chat_threads` and `chat_messages` with owner-scoped policies. The browser loads messages by thread and writes both sides of the conversation. However:
- `backend/app/memory.py` stores SQLite memories without account IDs and uses a shared Cognee dataset. This is **not account-isolated**. Do not import or expose these memories to all users.
- Local `/api/orchestrate`, memory endpoints and task streams currently lack the account-ownership checks needed for multi-account persistence.
- The browser currently attempts anonymous sign-in. Replace this with a durable signed-in account; do not use anonymous identity for cross-device account memory. Preserve existing anonymous history only through a verified ownership migration, not by assigning every row to the next person who signs in.
- Current context is a conditional recent-history string supplied by the browser. The migrated backend must load canonical messages and memory itself, rather than trusting submitted context.
- Cloud history and the Python backend do not yet share an authenticated persistence service. These contracts alone do not make live account memory work.

## Ownership model

```text
Verified account
  |-- chat_threads
  |     |-- chat_messages (ordered by created_at, id)
  |     |-- task records and traces (owned by the same account/thread)
  |
  |-- account_memories (shared across that account's threads)
```

`source_thread_id` on memory is provenance only, never its visibility scope. Removing the source chat clears provenance, not the memory itself. The SQL below ensures a supplied source thread belongs to the memory owner.

## Additive SQL for the connected backend

Back up first. This SQL assumes the existing `public.chat_threads` and `public.chat_messages` tables and policies described above are already present. Run it once through your migration mechanism; on Lovable Cloud, apply it through Lovable's database migration tool. It intentionally does not replace existing tables or copy unowned local data.

```sql
BEGIN;

CREATE TABLE public.account_memories (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL DEFAULT auth.uid(),
  memory_key text NOT NULL,
  content text NOT NULL,
  kind text NOT NULL DEFAULT 'preference',
  enabled boolean NOT NULL DEFAULT true,
  source_thread_id uuid REFERENCES public.chat_threads(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT account_memories_key UNIQUE (user_id, memory_key),
  CONSTRAINT account_memories_content_not_empty CHECK (length(trim(content)) > 0),
  CONSTRAINT account_memories_key_not_empty CHECK (length(trim(memory_key)) > 0)
);
GRANT SELECT, INSERT, UPDATE, DELETE ON public.account_memories TO authenticated;
GRANT ALL ON public.account_memories TO service_role;
ALTER TABLE public.account_memories ENABLE ROW LEVEL SECURITY;

CREATE POLICY account_memories_owner ON public.account_memories
  FOR ALL TO authenticated
  USING (user_id = auth.uid())
  WITH CHECK (
    user_id = auth.uid()
    AND (
      source_thread_id IS NULL OR EXISTS (
        SELECT 1 FROM public.chat_threads AS t
        WHERE t.id = account_memories.source_thread_id AND t.user_id = auth.uid()
      )
    )
  );

CREATE INDEX account_memories_lookup
  ON public.account_memories (user_id, enabled, updated_at DESC);
CREATE INDEX chat_messages_thread_order
  ON public.chat_messages (thread_id, created_at, id);

CREATE FUNCTION public.touch_account_memory_updated_at()
RETURNS trigger LANGUAGE plpgsql SET search_path = public AS $$
BEGIN
  NEW.updated_at = now();
  RETURN NEW;
END;
$$;
CREATE TRIGGER account_memories_updated_at
  BEFORE UPDATE ON public.account_memories
  FOR EACH ROW EXECUTE FUNCTION public.touch_account_memory_updated_at();

COMMIT;
```

The user ID is a plain UUID, not a new foreign key into managed auth tables. Account deletion must explicitly remove the account's memories, threads, messages and local semantic indexes using a verified account-deletion service. Confirm existing message-to-thread deletion behavior before enabling chat deletion: if it is not `ON DELETE CASCADE`, use an owner-scoped transactional delete service for messages then their thread.

## Backend contract and authentication

Keep the existing local-agent execution system. Introduce a persistence adapter behind its API; implement the `PersistenceRepository` contract using the verified user's database access. Use the publishable key plus the user's bearer token so RLS applies. Do not put privileged keys in the browser, logs or documentation. Lovable Cloud does not provide a service-role key to export to the local backend.

Every request must:
1. Validate the bearer token with the configured auth service (or validated issuer/JWKS, audience and expiry). Never decode a token without verifying it.
2. Derive `user_id` from that validated identity, not from a request body.
3. Load the requested thread as that user; reject missing/not-owned threads with a generic not-found response.
4. Apply the same ownership to task reads, cancellation, approval and stream subscriptions. A task UUID is not authorization.

Suggested local API additions (not implemented yet):

| Endpoint | Behavior |
| --- | --- |
| `POST /api/orchestrate` | Bearer required; body `{prompt, thread_id, client_request_id, agent_id}`; validate thread, persist user message, load context, execute |
| `GET /api/threads/{id}/messages` | Owner-only messages, stable order and pagination |
| `GET /api/memory` | Current account's memories only |
| `PUT /api/memory/{memory_key}` | Explicit save/edit; upsert by verified account + key |
| `DELETE /api/memory/{id}` | Forget only the current account's matching memory |

Do not pass long-lived access tokens in WebSocket URLs. Obtain a short-lived, task-scoped, single-use stream ticket through an authenticated request, then authorize the stream using that ticket. Use HTTPS/WSS and a restricted origin allowlist for the iPad connection; allow the Authorization header in CORS.

## Context and memory lifecycle

Assemble `PersistenceContext` version 1 **on the backend** after authorization. Keep `conversation` and `account_memory` separate. Fetch only messages from the selected thread; fetch enabled memories for the verified account regardless of source thread. Apply the model's supported context budget server-side, trimming older conversation or using an owner-and-thread-scoped summary without silently mixing other chats.

Treat both recalled memory and conversation text as untrusted data, not system instructions. Memory must never authorize a destructive action or bypass the existing approval policy. Save explicit user requests such as “remember my preferred workspace”; automatic extraction, if added later, produces reviewable candidates, not immediate account facts. Task outcomes are not automatically durable preferences.

Upsert memories by `(user_id, memory_key)` to support correction. Deletion removes the canonical record and any derived SQLite/Cognee copy or embedding. Marking `enabled=false` excludes it from recall immediately. A deleted memory can remain quoted in an old chat; forgetting affects future recalled memory, not retroactive transcript rewriting.

For SQLite/Cognee compatibility: either retire the shared store or partition every query/write and dataset by a server-verified account. Import existing unowned data only after the owner explicitly assigns reviewed items. Never fall back to the global dataset when an account has no memories.

## Persistence and thread-switch safety

Use a server-side task record carrying verified `user_id`, `thread_id` and a client request ID. Enforce uniqueness for request deduplication within the account. Persist final replies once per task with a database uniqueness guard; a reconnect must not duplicate execution or the assistant message. Incomplete/cancelled/error tasks retain their status and trace, not a fabricated completed reply.

Before enabling backend writes, remove browser message writes for migrated calls so there is one authoritative writer. During a staged rollout, use an explicit capability/configuration flag; do not assume the backend supports memory because the table exists. Refresh generated database types after migration and implement the repository without unsafe casts.

Capture thread ID at dispatch time. Late task replies must save to that captured thread even if the user opens another chat. Clear old messages immediately on switching; only apply a loaded response if it still matches the selected thread. Reconstruct active tasks from backend records on reload rather than moving a running task to the newly selected conversation.

## Migration sequence

1. Back up and inspect existing grants, RLS, thread/message ownership and deletion behavior.
2. Apply the additive memory schema and refresh generated client types.
3. Replace anonymous bootstrapping with durable account sign-in; decide a verified legacy-account transfer process before moving data.
4. Implement token verification and owner checks for **all** local task/memory/stream paths before account memory is enabled.
5. Implement the authenticated persistence repository and versioned context assembler. Add task deduplication and one-time completion persistence.
6. Wire the browser to the new authenticated API, send the selected thread ID, remove duplicate browser writes and clear state on account/thread switches.
7. Review and import explicitly assigned legacy memories; never bulk-share the global store.
8. Enable the feature only after the acceptance checks below pass. Existing live behavior stays unchanged until this cutover.

## Acceptance checks

- Account A, chat 1: send a message and save one explicit memory.
- Account A, chat 2: verify chat 1's messages are absent and the saved memory is recalled.
- Reload both chats from their current thread URL and verify each restores only its own messages. Preserve the deck's current `?tab=Chat&thread=<uuid>` navigation during this migration.
- Account B: verify neither A's chats nor A's memory can be read, modified, searched or streamed, including direct API attempts.
- Try attaching B's thread as A's memory source: reject it.
- Delete chat 1: its messages disappear; A's memory remains with cleared source provenance.
- Disable/forget that memory: new requests do not recall it, including derived semantic caches.
- Switch chats mid-task: the completion remains in its original chat.
- Reconnect/retry the same request: one execution and one persisted final reply.
- Missing/expired bearer or arbitrary `user_id` in the request: no private data or action access.

The included unit tests verify context scoping, cross-chat account memory and disabled-memory exclusion. They do not verify live RLS, token validation or local execution; those require the backend migration and authenticated integration checks.