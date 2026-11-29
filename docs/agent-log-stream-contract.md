# Agent task and log streaming

Swarm cards open an agent detail view. It reads only the signed-in user's tasks, shows the selected task's prompt/status/plan/result, and displays timestamped backend output. Demo agents use clearly labeled sample logs and never contact task endpoints.

## Implemented local backend endpoints

- `GET /api/tasks?agent_id=…`: bearer identity is validated; only caller-owned tasks for this agent are returned, newest first.
- `GET /api/tasks/:id/events?after=0`: task ownership is checked before returning `{events,last_sequence,retention:"session"}`.
- `POST /api/tasks/:id/stream-ticket`: existing owner-checked endpoint issues a one-use ticket valid for 30 seconds.
- `WS /ws/tasks/:id?ticket=…&after=…`: checks the ticket/task owner, sends a task snapshot, replays buffered events with sequences greater than `after`, then streams new events. Omitting `after` preserves the previous live-only client behavior.

An event has this shape:

```json
{"id":"task-id-12","task_id":"task-id","sequence":12,"created_at":"2026-11-29T05:00:00Z","type":"task.output","payload":{"text":"Reading current GPU usage"}}
```

Workers publish log output through the existing broker:

```python
await publish(Event(type="task.output", task_id=task_id, payload={"text": "Reading current GPU usage"}))
```

`publish` stamps the event with a monotonically increasing per-task sequence and UTC timestamp, retains the latest 500 events per task, and emits the same event to current subscribers. Existing event types and payloads are preserved. Snapshot events update the task summary separately from output logs. Workers must redact secrets before publishing; access control is not a substitute for redaction.

## Viewer behavior

The viewer reads buffered history, obtains a ticket, and connects with its last sequence. It de-duplicates replayed events, refreshes the task list, reconnects with a fresh ticket after a disconnect, and provides manual retry, follow/pause scrolling and text export. Closing the view stops its subscription, not the underlying agent task. Errors and missing support are visible, never substituted with demo logs for a real agent.

Apply the updated `main.py` together with `task_logs.py`, `workspace.py` and `models.py` to the local backend. Log replay is session-local and disappears when that backend restarts; durable log storage is not implemented. It is separate from canonical per-chat history and account memory. The external T3 application must adapt its own task events to this contract if those runs should appear in this viewer.

## Agent pictures

Eight built-in icons and PNG/JPEG/WebP upload are available on real and preview cards and in agent details. Files are validated, center-cropped and resized to 256px before being stored as a raster data URL in device-local browser preferences. SVG and external tracking-image URLs are not accepted. Picture changes do not mutate backend agent identity, kind, permissions or capabilities. Future account-synced avatars require an authenticated ownership-checked storage adapter; they are not implicitly synchronized by this implementation.