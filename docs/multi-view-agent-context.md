# Multi-view agent context

Multi-view keeps unique dashboard sections mounted with independent scrolling. Top tabs and search add or focus a view; the Command Centre button opens Chat beside the current section. Columns, rows and grid are selectable. Closing a pane removes it from the next request's context. Membership is session-local, not account memory or saved chat history.

## Local Command Centre

Deploy the updated `backend/app/workspace.py`, `models.py` and `main.py` together. Authenticated `/api/orchestrate` and `/api/tasks` accept optional `workspace_context`:

```json
{"schema_version":1,"source":"hivedeck","mode":"multi_view","layout":"columns","focused_tab":"Chat","open_tabs":[{"tab":"Hardware","label":"Hardware"},{"tab":"Chat","label":"Command Centre"}]}
```

The backend validates known sections, unique membership and focus. Client labels are discarded. It appends this snapshot to canonical owner-scoped context for routing and execution. Existing ownership and approval rules remain unchanged. The frontend sends the current snapshot with each local request and authenticates status reads.

This is section awareness at request time, **not a live telemetry feed, browser-tab inspection, permission grant or automatic monitoring job**. An agent must use its existing authorized tools to obtain measurements and perform changes. Continuous monitoring requires a supported long-running backend tool; do not report it as active without actual execution results. No page contents, memory, credentials or transcripts are scraped into this snapshot.

## External T3 embed

The T3 iframe is a separate application. Its code is not in this repository. To receive changing workspace metadata, implement this opt-in bridge in T3:

1. Verify `event.origin` against the configured Hivedeck parent origin and `event.source === window.parent`.
2. On `hivedeck.workspace.hello` with `schema_version: 1`, send `{type: "hivedeck.workspace.ready", schema_version: 1}` to that exact parent origin, not `"*"`.
3. Receive `{type: "hivedeck.workspace.context", workspace_context: {...}}` from the same verified parent. Validate the schema and attach it as untrusted context to subsequent agent requests, not as system instructions.
4. Preserve T3's authorization and approval checks; opening a pane authorizes nothing.

Hivedeck sends updated metadata whenever pane membership, focus or layout changes after this handshake. Until T3 implements it, the UI explicitly shows “T3 context not connected”; only the Hivedeck local-action field sends the snapshot. No T3 capability or monitoring success is inferred from iframe load.