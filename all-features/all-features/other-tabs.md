# Other tabs — step-by-step

These tabs are available through the generic tools. Use `api_get` / `api_post`
with the path below.

| Tab | Read | Change |
| --- | --- | --- |
| Hours | `GET /api/hours` | `POST /api/hours/action` |
| Money | `GET /api/payments`, `GET /api/spending` | `POST /api/payments/action`, `POST /api/spending/action` |
| Devices | `GET /api/devices` | `POST /api/devices/action` |
| Inbox | `GET /api/review` | `POST /api/review/items`, `POST /api/review/action` |
| Servers | `GET /api/servers` | `POST /api/servers/action` |
| Audit | `GET /api/audit/sessions`, `GET /api/audit/export` | `POST /api/audit/logout`, `POST /api/audit/logout-all` |

Pattern:
1. `api_get` the tab's path to see the current state.
2. Explain what you are about to change and ask for destructive actions.
3. `api_post` the action object exactly; re-read to confirm.
