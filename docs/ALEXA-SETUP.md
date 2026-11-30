# Alexa+ control of Hivedeck

## Status

Stages 1–2 are built, deployed and verified against the public endpoint.

| Check | Result |
| --- | --- |
| `/.well-known/oauth-authorization-server` | 200, PKCE S256 + 3 grant types |
| `/.well-known/oauth-protected-resource` | 200, resource `https://deck.hivedeck.online/mcp` |
| Unauthenticated `POST /mcp` | 401 with **no** `WWW-Authenticate` header |
| `client_credentials` (Alexa M2M discovery) | issues `mcp:service` token, no refresh token |
| Service token `tools/list` | 19 tools |
| Service token `tools/call` | denied (insufficient scope) |
| Authorization code + PKCE (Alexa redirect URI) | 302 with code, token + refresh token issued |
| User token `tools/call` | works through gate → hub → Windows agent |
| `refresh_token` grant | issues a new access token |
| Tool call latency | ~32 ms (requirement: < 500 ms) |

## Architecture

```
Alexa+ (voice + natural language)
  → Alexa+ MCP add-on (deployed to development stage with alexa-ai)
    → https://deck.hivedeck.online/mcp  (streamable HTTP, OAuth 2.1)
      → gate → hub → EC2 backend / Windows hardware agent
```

Alexa+ does the language understanding and speaks responses. There is **no separate OpenCode "Alexa agent"** — OpenCode remains the coding agent and uses the same Hivedeck MCP tools. One tool surface, multiple clients.

The `ewenchou/alexa-agent` repo is not used: it is a 2016 Python 2 script for a retired AVS v1 endpoint with no MCP support.

## What you must do (requires your Amazon login)

1. **Amazon developer account** with Alexa+ Builder access: https://developer.amazon.com, plus Alexa+ Builder **Private Preview** approval (the CLI is distributed privately).
2. **Install and authenticate the Alexa AI CLI.** The public npm package named `alexa-ai` is an unrelated WhatsApp library — do **not** use it. The real CLI is `@alexa-ai/cli` from Amazon's private CodeArtifact registry and needs the AWS account supplied by your Alexa Solutions Architect:
   ```bash
   # Node.js 24+ required
   aws configure --profile alexa-ai            # credentials from your Alexa Solutions Architect
   aws codeartifact login \
     --tool npm --domain alexa-ai \
     --repository npm-packages --domain-owner 372468808636 \
     --region us-west-2 --namespace @alexa-ai \
     --profile alexa-ai
   npm install -g @alexa-ai/cli
   alexa-ai --version
   alexa-ai configure                          # Login with Amazon in a browser
   ```
   For a headless/SSH environment: `alexa-ai configure --no-browser`. Credentials are stored at `~/.alexa-ai/credentials`.
   > EC2 currently runs Node 22 and has no AWS CLI/profile, so the CLI cannot be installed there yet. Doing these steps on your own machine (with Node 24+ and the AWS profile) is the quickest path; the MCP server and assets are already public and ready.
3. **Scaffold the add-on**:
   ```bash
   alexa-ai new mcp --name "Hivedeck Control" --locale en-US \
     --mcp-server-url "https://deck.hivedeck.online/mcp"
   ```
   Answer **Yes** to "Does your Add-on require account linking?".
4. **Edit `addon-package/addon.json`** using the exact values in [addon-content.md](../deploy/alexa/addon-content.md).
5. **Configure account linking** after the add-on ID is known:
   ```bash
   alexa-ai configure-account-linking \
     --addon-id <add-on-id> --stage development \
     --client-id alexa-hivedeck-addon
   ```
   At the masked secret prompt, use:
   ```bash
   ssh ubuntu@ec2-13-61-143-44.eu-north-1.compute.amazonaws.com \
     -i <your-key> "xxd -p -c 256 /home/ubuntu/hivedeck-mcp-client-secret"
   ```
   Alexa discovers the endpoints from the well-known document automatically. Register every redirect URI the CLI prints (normally `https://alexa.amazon.<tld>/api/skill/link/...`, already allowed by the server).
6. **Deploy**:
   ```bash
   alexa-ai deploy
   ```
7. **Test** in the Alexa+ web simulator, then on a device signed into the same developer account. Example phrases are in [addon-content.md](../deploy/alexa/addon-content.md).
8. **Submit for certification** with `alexa-ai submit` when ready.

## Notes

- **Full control** is enabled: scope `mcp:tools hivedeck:all` covers shell, PS5, lights, music, tasks, services and windows/processes. Use care with destructive voice commands.
- Service tokens are deliberately restricted to `initialize`/`tools/list`; only linked user tokens can execute tools.
- Public, unauthenticated compliance pages and placeholder media assets are already live at `/privacy`, `/terms` and `/alexa-assets/*`.
- The Alexa client secret is generated on EC2 at `/home/ubuntu/hivedeck-mcp-client-secret` (mode 0600). The OAuth signing secret is at `/home/ubuntu/hivedeck-mcp-secret`.

## Relevant files

- `deploy/alexa/mcp_server.py` — deployed as `/usr/local/bin/hivedeck-alexa-mcp` (service `hivedeck-alexa-mcp.service`)
- `deploy/public_deck_proxy.py` — gate routes `/mcp`, `/oauth/*`, `/.well-known/*`, `/privacy`, `/terms`, `/alexa-assets/*`
- `deploy/alexa/addon-content.md` — values for `addon.json`
- `tools/hivedeck-mcp.py` — the 19 tool definitions shared with T3/OpenCode
