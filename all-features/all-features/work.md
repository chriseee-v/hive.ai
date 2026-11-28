# Work / tasks — step-by-step

Backend: `GET /api/work/tasks`, `POST /api/work/tasks/action`.

## See the task list
1. Call `work_tasks`, optionally with `{"project":"...","status":"todo|doing|waiting|done"}`.
2. Return id, title, status, priority, due date and waiting-on.

## Add a task
1. Call `work_action` with the exact action object the store expects, e.g.
   `{"op":"add","title":"<text>","project":"<name>","priority":2,"due":"2026-11-20"}`.
2. Confirm with `work_tasks`.

## Change / finish / note
- `{"op":"status","id":"...","status":"doing"}` — move a task.
- `{"op":"done","id":"..."}` — complete it.
- `{"op":"note","id":"...","text":"..."}` — stamp a dated note (kept on the task).
- `{"op":"plan","..."}` — planning ops are also accepted by the store.

If an action is rejected, read the returned `error` and correct the fields — do not
guess a different endpoint.
