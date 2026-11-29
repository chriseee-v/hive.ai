# Live persistence rollout

The account_memories migration is applied. Chat settings can save, list and forget explicit account memories. Existing Cloud messages remain scoped per chat. No unowned SQLite/Cognee data was imported.

The browser remains the single transcript writer. The local Python backend now requires a verified, non-anonymous account for task actions and reads canonical context through user-scoped database requests. It ignores browser-supplied context for orchestration and never recalls the shared local memory store for chat tasks. Task reads, approvals, cancellation and one-use stream tickets validate task ownership.

## Local backend update required

Deploy the updated backend source and install its requirements. Configure `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` in the local backend environment for the **same** connected account storage used by the frontend; these are connection configuration and a public key, not a privileged key. Configure `COMMAND_CENTRE_FRONTEND_ORIGINS` with your actual HTTPS app origin. Do not copy an editor-only preview-proxy URL to the local backend. No service-role key is needed or available from Lovable Cloud.

Use a signed-in account. Anonymous bootstrapping has been removed. No anonymous history is automatically reassigned.

The queue sends FIFO after the active task finishes. Users can pause, resume or remove waiting messages. Stop is visible beside Send and pauses queue advancement while cancelling the current task. A failed request pauses advancement and restores its draft; it is not blindly retried. Waiting messages are in-memory and do not survive reload. The current running local tasks are also in-memory; durable task recovery and execution deduplication are not implemented in this rollout. Do not treat reload as authorization to rerun an uncertain task.

Verified: real Cloud memory save/read/forget via the UI, persisted messages restored on reload, two queued messages executed FIFO against controlled task responses, heading remains horizontal, 11 frontend unit tests and 3 backend context tests pass. Live local-agent execution could not be verified because the local Command Centre was not running.