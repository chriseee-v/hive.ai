# Windows, processes, audit — step-by-step

## Processes
1. Call `processes` with an optional `{"filter":"chrome"}`.
2. Report name, PID, memory and CPU. This reads live Win32/psutil data.

## Windows
1. `windows_list` → handles, titles, bounds, foreground/minimized flags.
2. `window_action` with `{"handle":123,"action":"focus|minimize|restore|close"}`.
3. Layout: `{"handle":123,"action":"layout","slot":"left|right|full|..."}`.
   Close is an application-level close, not a forced kill.

## Audit / visits
1. `audit_sessions` → paired devices, sign-ins and last-seen info.
2. `changes_recent` → the live changes feed.

## Generic access
`api_get` accepts any `/api/...` path or `/health`; `api_post` accepts `/api/...`
with a body. These are allowlisted to the local backend only. Use a specific tool
above when one exists.
