# Alexa+ control of Hivedeck — setup guide

## Reality check

- The `ewenchou/alexa-agent` repo is a 2016 Python 2 script for a **retired** AVS v1 endpoint. It is not usable for Alexa+ and has no MCP surface. We are not using it.
- Correct architecture: **Alexa+ (voice + reasoning) → Alexa+ MCP add-on → Hivedeck MCP server (streamable HTTP + OAuth 2.1/PKCE) → hub → machines/backend**.
- No separate OpenCode agent is needed for voice. Alexa+ does the language understanding; OpenCode keeps doing coding tasks and uses the same Hivedeck tools.

## Prerequisites you must do (I can't — they need your Amazon login)

1. **Amazon developer account** — https://developer.amazon.com (same one for Alexa+ Builder).
2. **Alexa+ Builder access** — request/join the Alexa+ Builder programme in the developer console if not already enabled.
3. **Install the Alexa AI CLI**:
   ```bash
   npm install -g alexa-ai
   alexa-ai --version
   ```
4. **Authenticate the CLI** (opens browser, Login with Amazon):
   ```bash
   alexa-ai configure
   ```
   Credentials land in `~/.alexa-ai/credentials`. For headless servers use `alexa-ai configure --no-browser` and follow the device-code flow.
5. **Required add-on assets** (you provide or approve — I can generate simple ones with an image tool if you want):
   - Privacy policy URL (HTTPS) — e.g. `https://deck.hivedeck.online/privacy`
   - Terms of use URL (HTTPS) — e.g. `https://deck.hivedeck.online/terms`
   - 6 icons: 72×72, 64×64, 88×88, 126×126, 180×180, 241×241 (PNG/JPG/WEBP)
   - ≥1 carousel image 600×900 with alt text
6. **Alexa device** signed into the same developer account for testing, or use the Alexa+ web simulator in the developer console.

## What I will build

### Stage 1 — Streamable HTTP MCP server (in progress)
- Endpoint: `https://deck.hivedeck.online/mcp`
- MCP spec **2025-11-25**, Streamable HTTP (JSON-RPC 2.0 over POST, plus GET for server-initiated messages)
- Full tool set: status, machines, shell, music, lights, PS5, tasks, services, windows/processes, n8n/workflows, repos, connect/invite — everything the deck can do, gated by OAuth scopes
- Each tool call relays to the hub at `127.0.0.1:8787/api`, same as the deck

### Stage 2 — OAuth 2.1 + PKCE authorization server
- `/.well-known/oauth-authorization-server` — auth server metadata, `code_challenge_methods_supported: ["S256"]`
- `/.well-known/oauth-protected-resource` — PRM per RFC 9728, resource = `https://deck.hivedeck.online/mcp`
- `/authorize` — login via existing Hivedeck gate (password or Google), issues authorization code bound to PKCE challenge + `resource`
- `/token` — exchanges code + `code_verifier` + `resource` for a signed Bearer token
- `/mcp` rejects unauthenticated requests with **401 and no `WWW-Authenticate` header** (per Alexa+ requirement)
- Pre-registered public client for the Alexa add-on (DCR is not supported by Alexa+)

### Stage 3 — Alexa+ add-on package
- `addon.json` with MCP integration pointing at `https://deck.hivedeck.online/mcp`
- Descriptions, example phrases (“Alexa, ask Hivedeck what's playing”, “…play Waka Waka”, “…turn the lights off”)
- `alexa-ai deploy` to the development stage

### Stage 4 — Test & certify
- Alexa+ web simulator test → real device test
- Submit for certification (requires the privacy/terms URLs and media assets to be live)

## Important caveats

- **Latency**: Alexa+ requires <500 ms round-trip. Most Hivedeck calls are fast locally; shell/PS5 actions may exceed that. I'll return fast “started” acknowledgements for long actions and log results to task events.
- **Full control**: with scope `hivedeck:all`, Alexa can run shell commands and control PS5. Use voice confirmations for destructive actions where possible.
- **Client registration**: Alexa+ does not support DCR, so the add-on must use a pre-registered client ID. The Add-on Agent Skill may handle registration during onboarding; if not, I'll register a fixed client in our OAuth server for you.

## Your next action

Run steps 1–4 above (Amazon account + `alexa-ai configure`), then tell me. Meanwhile I'll build Stages 1–2 and verify the MCP endpoint locally.
