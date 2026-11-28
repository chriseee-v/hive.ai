# Chat / T3 — step-by-step

The deck's **Chat** tab is T3 Code running on this machine (port 3773, base dir
`.run/t3-code-command-centre`). It is locked to the Hivedeck project
(`C:\projects\hivedeck.ai`) by the "ChillAI T3 Project Lock" watchdog.

## How the agent should answer
1. A question about Hivedeck → call the `hivedeck_*` MCP tools **first**.
2. A question about code in this repo → read the repo files.
3. A shell or browser action → the agent may use its own shell/browser tools, but
   prefer the deterministic `hivedeck_*` tools where one exists.

## First run in a new session
- Start a thread in the **Hivedeck** project so the root `AGENTS.md` is loaded.
- If a pairing screen appears, the deck auto-pairs via `/api/t3/local-pairing`;
  otherwise paste a token minted with:
  `C:\Users\thech\.t3\runtime\versions\0.1.9\t3.exe auth pairing create --ttl 30d`.
- Provider sign-in is per user in T3 Settings → Providers (opencode is installed).

## Context storage
T3 keeps a working SQLite at `.run/t3-code-command-centre/userdata/state.sqlite`.
The Docker Postgres stack in `deploy/t3-sync` holds the durable isolated copy.
