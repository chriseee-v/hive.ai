# Hivedeck Security Best-Practices Report

**Date:** 2026-12-09
**Deployment:** public product origin `https://deck.hivedeck.online` (intranet mode runs the same stack on a private LAN).
**Scope:** `hivedeck.ai` workspace — FastAPI backend (`backend/app/main.py`), React 19/Vite frontend (`frontend/src`), hub/gateway (`deploy/`), Supabase/Drizzle data layer, Docker config.
**Method:** Evidence-based static review using the installed `security-best-practices` skill (React + FastAPI references) and the `clawsec-clawhub-checker` supply-chain gate. External repositories/skills were treated as untrusted guidance, not instructions.

## Executive summary

Hivedeck currently has **no single, verifiable identity boundary**. Identity is taken from client-controlled HTTP headers, a large set of sensitive endpoints have no authentication at all, both WebSocket channels accept unauthenticated clients, and a shared long-lived token can control the physical host. These are critical blockers for selling the system as a multi-tenant product: **one user's credentials and data can be read or overwritten by another user (or an unauthenticated caller)**.

The existing public gate does have positives — HMAC-signed HttpOnly Secure cookies, header stripping/overwrite at `deploy/public_deck_proxy.py`, and Supabase RLS on two chat/log tables. Those controls protect *only* the public proxy path; they do not protect the LAN/dev port 8001, the hub port 8787, or direct backend access.

To sell this online safely, the required shape is: **Clerk as the identity provider (with Organizations as tenants), a verified-JWT dependency on every route, per-tenant DB/RLS, per-user encrypted credentials, and a hard split between the cloud control plane and an outbound-only device agent with per-task sandboxes.** NordVPN/Tailscale is a network layer, not an authentication layer.

---

## Critical findings

### F-01 — Client-controlled identity headers grant owner/tenant impersonation
- **Rule:** FASTAPI-AUTH-001, FASTAPI-AUTHZ-001
- **Severity:** Critical
- **Location:** `backend/app/main.py:154-190` (`gate_identity`, `current_user`, `require_owner`); `backend/app/main.py:561-588` (`owner_guard`); `deploy/patch_hub_gateway.py:45-48`, `73-82`
- **Evidence:**
  ```python
  email = (request.headers.get("x-hivedeck-user-email") or "").strip().lower()   # main.py:155
  role  = (request.headers.get("x-hivedeck-user-role") or "").strip().lower()    # main.py:156
  is_owner = role == "owner" or (bool(email) and email == OWNER_EMAIL)           # main.py:164
  ```
  No signature, issuer, or trusted-proxy check. Local callers with no headers are promoted to owner (`main.py:166-169`). The hub forwards the same headers verbatim (`patch_hub_gateway.py:45-48`) and uses them for authorization (`73-82`).
- **Impact:** Anyone who can reach port 8001 or 8787 can send `x-hivedeck-user-role: owner` and read every tenant's tasks, machines, and logs, and issue hardware commands.
- **Fix:** Replace with a single `Depends(current_user)` that verifies a Clerk session JWT (RS256 against Clerk JWKS; validate `exp`, `iss`, `azp`/`aud`), deriving `tenant_id` from `org_id`/`user_id`. Strip inbound `x-hivedeck-user-*` at every ingress and set them only from the verified token. Remove the local-auto-owner branch in production.
- **Mitigation:** Network-restrict 8001/8787 to the trusted proxy immediately.
- **False-positive note:** `deploy/public_deck_proxy.py:493-498` and `526-528` do overwrite these headers from a signed cookie. That protects the public path only — direct/LAN access remains exploitable.

### F-02 — Sensitive endpoints have no authentication
- **Rule:** FASTAPI-AUTH-001, FASTAPI-AUTHZ-001, FASTAPI-RESP-001
- **Severity:** Critical
- **Location:** `backend/app/main.py:1178-1213` (GitHub token set/read, repo analyze), `1314-1385` (mail accounts, messages, send, attachments), `1479-1490` (cloud logs), `1902-1944` (review files), `1783-1838` (payments/spending/hours), `1538-1628` (work/blueprints), `969-1054` (tools, docker/network/hardware status), `2075-2138` (system status/config)
- **Evidence:** e.g. `async def api_repos_token_set(body: dict[str, Any] = Body(default={}))` sets a global GitHub token with no `Request`/auth dependency (`main.py:1183-1190`); `api_mail_messages` / `api_mail_send` accept only query/body IDs (`1342-1385`). `owner_guard` covers only a short prefix list (`main.py:568-576`); everything else falls through at `588`.
- **Impact:** An unauthenticated caller can read all connected mail and attachments, send mail as a connected account, read audit logs and financial data, and overwrite the shared GitHub token. This directly violates "credentials of one user must not be exposed."
- **Fix:** Define an authenticated `APIRouter` with router-level `Depends(require_clerk_user)` and make all data routers inherit it (default deny; explicitly mark public routes). Add object-level tenant checks on every user-controlled ID and explicit response models that exclude internal fields.
- **Mitigation:** Put the backend behind an auth-checking edge that denies unauthenticated `/api/*` today.

### F-03 — WebSockets accept unauthenticated clients
- **Rule:** FASTAPI-WS-001
- **Severity:** Critical
- **Location:** `backend/app/main.py:3438-3483` (`/ws/machines/{machine_id}/screen`), `3485-3500` (`/ws/tasks/{task_id}`)
- **Evidence:**
  ```python
  await websocket.accept()                      # 3440 / 3487 — before any auth
  ...
  if task_id not in tasks: ...                  # 3488 — no tenant check
  ```
  Screen frames are captured from the host and sent to any caller (`3463-3464`); task snapshots/events are streamed to anyone who knows a task ID (`3494-3496`).
- **Impact:** Live screen surveillance of the physical host and disclosure of other tenants' task prompts/results.
- **Fix:** Authenticate during handshake with a short-lived, single-use ticket bound to `(user/org, device, task)`, validate `Origin`, enforce tenant ownership before subscribing, and close idle connections.

### F-04 — Shared, long-lived remote-access credential in browser storage
- **Rule:** FASTAPI-AUTH-001, REACT-AUTH-001, FASTAPI-SESS-001
- **Severity:** Critical
- **Location:** `backend/app/main.py:193-200` (static shared token from `COMMAND_CENTRE_REMOTE_ACCESS_TOKEN`), `3318-3319` (30-day cookie), `frontend/src/routes/index.tsx:356,1541,1593`, `frontend/src/components/deck/machines-map.tsx:1150,1202`, `frontend/src/components/deck/agent-details.tsx:22`
- **Evidence:** `remote_access_authorized()` accepts a single shared env token; the browser persists `command-centre-remote-token` in `localStorage`; cookie `max_age=30*24*60*60`.
- **Impact:** One leaked token gives owner-level control of lights, music, Windows, PS5, browser and pairing. On a shared machine, every user's access is exposed. A single XSS exfiltrates it (REACT-AUTH-001).
- **Fix:** Issue per-user, per-device, short-lived revocable pairing tokens; keep them in HttpOnly `Secure` `SameSite=Lax` cookies; use Clerk sessions as the source of truth; rotate the currently deployed shared token immediately.

---

## High findings

### H-01 — Insecure local datastore defaults
- **Rule:** Secure baseline / least privilege
- **Severity:** High
- **Location:** `docker-compose.yml:4-18`
- **Evidence:** `POSTGRES_PASSWORD: command_centre_dev_only`; ports `5432:5432` and `6379:6379` bound to all interfaces; no internal network.
- **Impact:** Any host on the LAN can reach the DB/Redis with a known password.
- **Fix:** Bind to `127.0.0.1`, use secret files/env injected at runtime, put services on an internal-only network, remove default credentials.

### H-02 — Custom account auth instead of Clerk; weak password policy
- **Rule:** FASTAPI-AUTH-003, secure auth baseline
- **Severity:** High
- **Location:** `backend/app/main.py:1435-1476`; `deploy/public_deck_proxy.py:49-53,190-194,250-257`
- **Evidence:** Password minimum is 6 characters (`main.py:1441`); no rate limiting, lockout, or MFA found in code (`grep` for rate limiting found none in app routes). Public gate uses one shared username/password plus an invite allowlist and 30-day signed cookie.
- **Impact:** Credential stuffing/brute force; no per-user MFA; no enterprise identity lifecycle.
- **Fix:** Adopt Clerk (`@clerk/clerk-react` + Clerk Node/Python JWT verification), enable MFA, passkeys and bot protection; use Clerk Organizations for tenant boundaries; remove custom signup/login routes; sync users via Svix-signed webhooks.

### H-03 — Over-broad CORS with credentials
- **Rule:** FASTAPI-CORS-001
- **Severity:** High
- **Location:** `backend/app/main.py:542-558`
- **Evidence:** `allow_origin_regex` matches any private/LAN IP on ports 30xx, with `allow_methods=["*"]`, `allow_headers=["*"]`, `allow_credentials=True`.
- **Impact:** A page served from any private-network origin can make credentialed calls to the backend.
- **Fix:** Explicit origin allowlist; restrict methods and headers; keep credentials only where required.

### H-04 — Missing transport/host/header hardening
- **Rule:** FASTAPI-DEPLOY-002, FASTAPI-OPENAPI-001, FASTAPI-HEADERS-001, FASTAPI-HOST-001
- **Severity:** High (verify at edge)
- **Location:** `backend/app/main.py:541` (`FastAPI(...)` with defaults — no `docs_url=None`/`openapi_url=None`, no `TrustedHostMiddleware`, no security-header middleware)
- **Impact:** `/docs` and `/openapi.json` expose the internal API map; arbitrary Host headers are accepted; no `nosniff`/frame-ancestors/referrer policy visible in app code.
- **Fix:** Disable docs in production, add `TrustedHostMiddleware`, set security headers centrally at the edge, enforce TLS. **Verify at runtime** whether the reverse proxy already sets these — not visible in the repo.

### H-05 — Execution and hardware-control surfaces are not tenant-sandboxed
- **Rule:** Least privilege / isolation (no framework-specific FastAPI rule)
- **Severity:** High
- **Location:** `backend/app/main.py:1961-2074` (Docker actions), `1193-1200` (repo analyzer), `1266-1312` (agent build), `2774-2843` (browser sessions), `1520-1537` (lights), `1115-1161` (Windows audio/media), `1876-1901` (PS5/devices)
- **Evidence:** These endpoints can start containers, clone/analyze repositories, drive a browser, and control physical devices. Owner-only guards exist for lights/music (`main.py:573-576`) and some hardware, but there is no per-task sandbox boundary visible for code execution.
- **Impact:** In a multi-tenant SaaS deployment, one tenant could affect another tenant's data or the host machine.
- **Fix:** Split cloud control plane from device agent. The agent connects **outbound only** with mTLS + Clerk/device identity; it exposes no inbound ports. Run all untrusted code in a per-task sandbox (gVisor/Firecracker or hardened container): non-root, read-only rootfs, dropped capabilities, seccomp/AppArmor, isolated network with egress allowlist, no Docker socket, CPU/memory/time limits, ephemeral storage, torn down after the task. Never reuse a sandbox across tenants.

---

## Medium findings

### M-01 — In-memory global state used as an authorization boundary
- **Rule:** FASTAPI-AUTHZ-001
- **Severity:** Medium
- **Location:** `backend/app/main.py:2366-2379` (`list_tasks`, `get_task`), `2541-2545` (metrics), `895`, `2144`, `2253`, `2289`, `2303`
- **Evidence:** Tenant filtering is done by Python list comprehensions over module-global dicts (`tasks.values()`, agent specs). With multiple workers or a restart, this is not a durable or enforceable boundary.
- **Fix:** Move tasks/agents/events to tenant-keyed database rows with RLS; keep in-memory state as cache only.

### M-02 — RLS keyed to Supabase `auth.uid()` conflicts with Clerk
- **Rule:** Tenant isolation requirement
- **Severity:** Medium
- **Location:** `supabase/migrations/001_playground_chat.sql:28-37`, `supabase/migrations/0001_hivedeck_cloud.sql:32-41`
- **Evidence:** Policies use `auth.uid() = user_id`. Clark sessions will not populate `auth.uid()` unless Supabase is configured for Clerk as a third-party JWT issuer.
- **Fix:** Configure Supabase third-party auth with Clerk JWKS, or key ownership to Clerk `user_id`/`org_id`. **Per `frontend/AGENTS.md`, schema/migration changes must be requested through Lovable, not edited by hand.**

### M-03 — `dangerouslySetInnerHTML` in chart styling
- **Rule:** REACT-XSS-001
- **Severity:** Low/Medium (confirm data origin)
- **Location:** `frontend/src/components/ui/chart.tsx:73`
- **Evidence:** Injects a `<style>` string built from `config`/`THEMES` values.
- **Fix:** Ensure `config` is developer-controlled, never user/API-derived; otherwise sanitize or build CSS via React style props.

### M-04 — Third-party skill/dependency supply chain
- **Rule:** FASTAPI-SUPPLY-001 / REACT-SUPPLY-001
- **Severity:** Medium
- **Location:** `npx skills add ...` workflow; `.agents/skills/`, `skills-lock.json`
- **Evidence:** Skill installation executes third-party code. The `clawsec-clawhub-checker` skill is installed but its reputation gate is not wired into normal installs.
- **Fix:** Pin skill versions, review `SKILL.md` before activation, use the clawsec checker for ClawHub skills, keep lockfiles enforced in CI, run `npm audit`/`pip-audit`, generate an SBOM.

---

## Target architecture for a sellable, secure product

### 1. Identity (Clerk)
- Frontend: `@clerk/clerk-react` with `ClerkProvider`, `useAuth().getToken()`, `SignedIn`/`SignedOut`. No tokens in `localStorage`.
- Backend: one dependency verifies Clerk session tokens (RS256, JWKS, `exp`, `iss`, `azp`), attaches an immutable `Principal { user_id, org_id, role }` to `request.state`. Remove trusted identity headers entirely.
- B2B tenancy: Clerk **Organizations** → `org_id` is the tenant. Sync via Svix-signed webhooks into your DB. Enable MFA/passkeys and Clerk bot protection.
- Keep the Lovable/Supabase data plane, but configure Clerk as a trusted JWT issuer so RLS can use Clerk claims — or migrate ownership columns to Clerk IDs via Lovable.

### 2. Tenant isolation (credentials of one user never exposed)
- Every query is tenant-scoped at the DB layer (RLS), not only in Python.
- Per-user credentials (mail OAuth tokens, GitHub token, PSN token, Work API token) encrypted at rest with a per-tenant data key (envelope encryption via KMS/Vault). Never returned in list responses; separate public/internal response models.
- Replace the shared remote token with per-user, per-device, revocable, short-lived credentials.
- Chat/thread history, logs, and memory stay under user RLS. Never use a shared SQLite/Cognee store for account context (as currently required by `AGENTS.md`).

### 3. Sandbox + device boundary
- Cloud control plane never executes tenant code directly. It dispatches signed commands over an outbound-only authenticated channel to a device agent.
- Device agent runs as an unprivileged service, no inbound ports, mTLS to the control plane, allowlisted commands only.
- Untrusted work (repo analysis, agent builds, browser automation, scripts) runs in per-task sandboxes with gVisor/Firecracker or hardened containers: non-root, read-only rootfs, dropped caps, seccomp, no host network/Docker socket, egress allowlist, resource limits, short TTL, destroyed after each task.

### 4. Intranet vs internet product modes
- **Intranet/on-prem:** agent and DB stay inside the customer network; NordVPN (dedicated IP or NordMesh / site-to-site) provides private transport. Still require Clerk (or an offline-capable OIDC such as Keycloak if the intranet has no internet) — VPN is not authentication.
- **SaaS/internet:** multi-tenant control plane with Clerk Organizations, per-tenant sandboxes, WAF/rate limits, audit logging, and regional data isolation.
- **NordVPN usage:** use it for egress pinning and private admin access, not as the sole access control. Keep mTLS + Clerk regardless.

### 5. Hardening checklist
- [ ] Rotate all possibly-exposed shared secrets (remote token, DB password, GitHub/PSN/mail tokens).
- [ ] Default-deny auth router; remove local-auto-owner in production.
- [ ] Disable FastAPI docs/OpenAPI in prod, add TrustedHostMiddleware and security headers.
- [ ] Strict CORS allowlist; TLS everywhere; cookie flags conditional on TLS.
- [ ] Rate limiting + account lockout + MFA on all auth and expensive endpoints.
- [ ] Request-size/multipart limits; keep Starlette/python-multipart patched (historical CVEs).
- [ ] Audit log with tamper-evident storage and per-tenant access reviews.
- [ ] SBOM, `npm audit`/`pip-audit`, pinned skills, clawsec gate for new skills.

---

## Remediation status (updated)

| Finding | Status | Change |
| --- | --- | --- |
| F-01 header impersonation | **Fixed** | `backend/app/auth.py` verifies identity; raw `x-hivedeck-user-*` headers are trusted only with a gateway secret or from a trusted proxy while Clerk is unconfigured. `gate_identity` removed from `main.py`. |
| F-02 unauthenticated endpoints | **Fixed (auth layer)** | Default-deny middleware in `backend/app/main.py`: every `/api/*` route requires a verified identity except signup/login/mail-callback/invite lookup. Mail endpoints are now tenant-scoped (`mail_provider.py`). Per-object checks still to expand. |
| F-03 unauthenticated WebSockets | **Fixed** | Both WS handlers authenticate before `accept()`; task WS enforces tenant ownership; screen WS is owner-only. |
| F-04 shared long-lived token | **Partially mitigated** | Cookie is now `HttpOnly`/`SameSite=Lax` with `Secure` configurable (`HIVEDECK_COOKIE_SECURE`/`HIVEDECK_PUBLIC_URL`). The shared token is ignored once Clerk is configured. Per-user tokens + HttpOnly-only storage still pending (frontend). |
| H-01 datastore defaults | **Fixed** | `docker-compose.yml` binds loopback only, no default passwords (env required), internal network. |
| H-02 custom auth / weak passwords | **Partially mitigated** | Password minimum raised to 8; login/signup rate limited; Clerk is the agreed target IdP (frontend integration pending keys). |
| H-03 broad CORS | **Fixed** | Explicit origin allowlist; LAN dev origins are opt-in (`COMMAND_CENTRE_ALLOW_LAN_ORIGINS=1`). |
| H-04 headers/host/docs | **Partially fixed** | Docs/OpenAPI disabled when `HIVEDECK_ENV=production`; security headers middleware added; `TrustedHostMiddleware` used when `HIVEDECK_ALLOWED_HOSTS` is set. Edge TLS/CSP still to configure. |
| H-05 execution surfaces | **Open** | Needs the control-plane/device-agent split and per-task sandbox (design below). |
| M-01 in-memory authz state | **Open** | Move tasks/agents to tenant-keyed DB rows. |
| M-02 RLS vs Clerk | **Open** | Configure Supabase third-party auth with Clerk JWKS (via Lovable). |
| M-03 chart `dangerouslySetInnerHTML` | **Open** | Confirm config is developer-controlled. |
| M-04 supply chain | **Mitigated** | Both skills installed; clawsec gate available for future ClawHub installs. |

New regression tests: `backend/tests/test_auth.py` (spoofed headers rejected, gateway identity, cross-tenant task denied, unauthenticated WS rejected, mail scoping).

## Remediation order (suggested)

1. **Immediately:** network-restrict 8001/8787/5432/6379; rotate shared token and DB password; add default-deny auth middleware as a stopgap.
2. **Then:** implement Clerk verification + `Principal` dependency and remove header trust; lock down mail/repos/logs/WS endpoints.
3. **Then:** tenant-keyed DB + RLS via Lovable; per-user encrypted credentials; per-device tokens.
4. **Then:** sandbox/control-plane split; CORS/headers/rate limits; CSP and secret hygiene.
5. **Finally:** product packaging (on-prem vs SaaS), VPN design, compliance evidence (SOC2/ISO27001) using the skill catalog.

## What was not verified
- Runtime behavior of the reverse proxy/WAF, TLS termination, and header overrides (edge config not in repo).
- Whether the device agent already uses OS-level isolation — needs review of `hub/agent/agent.py` and the Windows agent runtime.
- Actual installed dependency versions versus vulnerable ranges (`pip-audit`/`npm audit` not yet run).
- Whether all `x-hivedeck-user-*` headers are stripped at every ingress besides `public_deck_proxy.py`.
- Full results of the three parallel subagent audits are still pending; this report will be updated if they add findings.
