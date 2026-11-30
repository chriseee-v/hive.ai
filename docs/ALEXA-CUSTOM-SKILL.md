# Alexa custom skill for Hivedeck (no private Amazon access needed)

This is a classic Alexa skill (ASK) that calls the same Hivedeck MCP tools as T3/OpenCode. It does not require Alexa+ Builder Private Preview, `@alexa-ai/cli`, AWS CodeArtifact, or any AWS keys.

## Architecture

```
"Alexa, ask Hivedeck what's playing"
  → Alexa skill → HTTPS POST https://deck.hivedeck.online/alexa
    → signature verification → OAuth access token check
      → MCP tool → hub → EC2 backend / Windows agent
    ← tool result
  → Alexa speaks the result
```

## 1. Create the skill

1. Go to https://developer.amazon.com/alexa/console/ask → **Create Skill**.
2. Name: `Hivedeck` → locale `English (US)` (or your locale).
3. Model: **Custom** → hosting: **Provision your own** (not Alexa-hosted).
4. After creation, go to **Build → Interaction model → JSON**, paste the entire contents of [interaction-model.json](../deploy/alexa/interaction-model.json), then **Save Model** → **Build Model**.

## 2. Set the endpoint

**Build → Endpoint** → **HTTPS** → default region (and any other region where your Echo is registered):

```
https://deck.hivedeck.online/alexa
```

Certificate: **My development endpoint is a sub-domain of a domain that has a wildcard certificate from a certificate authority** is not needed — use the normal publicly signed certificate option.

## 3. Account linking

**Build → Account Linking** → enable:

| Field | Value |
| --- | --- |
| Grant type | Authorization Code Grant |
| Authorization URI | `https://deck.hivedeck.online/oauth/authorize` |
| Access Token URI | `https://deck.hivedeck.online/oauth/token` |
| Client ID | `alexa-hivedeck-addon` |
| Client Secret | from EC2: `xxd -p -c 256 /home/ubuntu/hivedeck-mcp-client-secret` |
| Scope | `mcp:tools hivedeck:all` |
| Access Token Scheme | HTTP Bearer |

Copy every redirect URI Alexa shows into the allowlist. Our OAuth server already accepts `https://alexa.amazon.<tld>/api/skill/link/...`; if Alexa shows a different host, send it to me and I'll add it to `HIVEDECK_MCP_REDIRECTS` on EC2.

## 4. Test

- In **Test**, enable **Skill Testing is enabled in: Development**.
- With an Echo device on the same developer account: "Alexa, open Hivedeck", then:
  - "Alexa, ask Hivedeck what's playing"
  - "Alexa, ask Hivedeck to play Waka Waka"
  - "Alexa, ask Hivedeck to turn the lights off"
  - "Alexa, ask Hivedeck to check my machines"

No certification is needed for personal use on your own devices.

## Notes

- Every request is verified against Amazon's signing certificate before being processed.
- A linked OAuth token is required; without one Alexa shows a **Link Account** card.
- `ShellIntent` can run shell commands on your paired Windows machine — use with care.
- The Alexa+ add-on package in `deploy/alexa/addon-package/` is kept separately for if Amazon ever opens Private Preview access.

## Files

- `deploy/alexa/skill_server.py` — deployed as `/usr/local/bin/hivedeck-alexa-skill` (`hivedeck-alexa-skill.service`)
- `deploy/alexa/interaction-model.json` — paste into the developer console
- `deploy/public_deck_proxy.py` — public `/alexa` route, forwards Alexa signature headers
