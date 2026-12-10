"""Verifiable identity for Hivedeck.

Security rule: a caller's identity is NEVER taken from a client-supplied
``x-hivedeck-user-*`` header alone. Identity comes from one of:

1. A verified Clerk session JWT (RS256, JWKS, exp/iss checks) -- the source of
   truth for the SaaS and intranet-with-internet deployments.
2. A trusted gateway: a request carrying a pre-shared gateway token, or (only
   while Clerk is not configured) a request from loopback/a trusted proxy.
   This keeps the existing signed-cookie public gate and local development
   working without re-introducing the header-spoofing vulnerability.

Headers forwarded by an untrusted client are ignored. When Clerk is configured,
header-only identity is ignored even from loopback unless a gateway token is
present. See security_best_practices_report.md, findings F-01/F-04.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Mapping

from fastapi import HTTPException, Request, WebSocket

logger = logging.getLogger("hivedeck.auth")

OWNER_EMAIL = os.getenv(
    "HIVEDECK_OWNER_EMAIL",
    os.getenv("PUBLIC_DECK_OWNER_EMAIL", "thechris241103@gmail.com"),
).strip().lower()

CLERK_SECRET_KEY = os.getenv("CLERK_SECRET_KEY", "").strip()
CLERK_PUBLISHABLE_KEY = os.getenv("CLERK_PUBLISHABLE_KEY", "").strip()
CLERK_JWKS_URL = os.getenv("CLERK_JWKS_URL", "").strip()
CLERK_ISSUER = os.getenv("CLERK_ISSUER", "").strip()
CLERK_AUDIENCE = os.getenv("CLERK_AUDIENCE", "").strip()
GATEWAY_TOKEN = os.getenv("HIVEDECK_GATEWAY_TOKEN", "").strip()

# Loopback remains trusted for local development and for same-host proxies.
# Override with a comma-separated list when the proxy runs on another host.
TRUSTED_PROXY_IPS = {
    host.strip().lower()
    for host in os.getenv("HIVEDECK_TRUSTED_PROXY_IPS", "127.0.0.1,::1,localhost").split(",")
    if host.strip()
}


def clerk_enabled() -> bool:
    return bool(CLERK_SECRET_KEY or CLERK_PUBLISHABLE_KEY or CLERK_JWKS_URL)


@dataclass(frozen=True)
class Principal:
    """An authenticated identity. tenant_id is an organization id (B2B) or user id."""

    user_id: str
    email: str
    role: str
    tenant_id: str
    is_owner: bool
    source: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "email": self.email,
            "role": self.role,
            "is_owner": self.is_owner,
            "tenant_id": self.tenant_id,
            "authenticated": True,
            "source": self.source,
        }


_JWKS_CACHE: dict[str, Any] = {"keys": [], "at": 0.0}
_JWKS_LOCK = threading.Lock()
_JWKS_TTL = 600.0

# Legacy (pre-Clerk) verified Supabase sessions. These are still validated by
# Supabase itself -- never accepted on trust -- so chat keeps working while the
# Clerk migration is in progress. Ignored entirely once Clerk is enabled.
_SUPABASE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_SUPABASE_TTL = 300.0


def _supabase_principal(token: str) -> Principal | None:
    import hashlib

    key = hashlib.sha256(token.encode()).hexdigest()
    cached = _SUPABASE_CACHE.get(key)
    now = time.monotonic()
    if cached and cached[0] > now:
        return Principal(**cached[1])
    try:
        from . import cloud_db

        status, data = cloud_db.user(token)
        if status != 200 or not isinstance(data, dict):
            return None
        user_id = str(data.get("id") or "").strip()
        if not user_id:
            return None
        email = str(data.get("email") or "").strip().lower()
        app_metadata = data.get("app_metadata") or {}
        role = str(app_metadata.get("role") or "").strip().lower()
        owner = (bool(email) and email == OWNER_EMAIL) or role in {"owner", "admin"}
        principal = Principal(
            user_id=user_id,
            email=email,
            role="owner" if owner else role or "user",
            tenant_id=user_id,
            is_owner=owner,
            source="supabase",
        )
        _SUPABASE_CACHE[key] = (now + _SUPABASE_TTL, principal.__dict__.copy())
        return principal
    except Exception as exc:
        logger.info("Rejected Supabase token: %s", exc)
        return None


def _jwks_url() -> str:
    if CLERK_JWKS_URL:
        return CLERK_JWKS_URL
    if CLERK_PUBLISHABLE_KEY:
        # Clerk publishable keys encode the frontend API host. Prefer an
        # explicit CLERK_JWKS_URL in production; this is a convenience default.
        try:
            import base64

            encoded = CLERK_PUBLISHABLE_KEY.split("_", 2)[-1]
            host = base64.urlsafe_b64decode(encoded + "===").decode().rstrip("$")
            if host and "." in host:
                return f"https://{host}/.well-known/jwks.json"
        except Exception:
            logger.warning("Could not derive Clerk JWKS URL from publishable key")
    return ""


def _jwks() -> list[dict[str, Any]]:
    url = _jwks_url()
    if not url:
        return []
    now = time.monotonic()
    with _JWKS_LOCK:
        if _JWKS_CACHE["keys"] and now - _JWKS_CACHE["at"] < _JWKS_TTL:
            return _JWKS_CACHE["keys"]
        try:
            with urllib.request.urlopen(url, timeout=8) as response:
                data = json.loads(response.read())
            keys = data.get("keys", [])
            _JWKS_CACHE.update({"keys": keys, "at": now})
            return keys
        except Exception as exc:
            # Fail closed, but keep serving already-cached keys if refresh fails.
            logger.warning("Clerk JWKS refresh failed: %s", exc)
            return _JWKS_CACHE["keys"]


def verify_clerk_token(token: str) -> dict[str, Any]:
    """Verify a Clerk session token. Raises on any invalid token (fail closed)."""
    try:
        import jwt  # PyJWT[crypto] -- added to backend requirements
    except ImportError as exc:  # pragma: no cover - deployment misconfiguration
        raise RuntimeError("Clerk verification requires PyJWT[crypto] to be installed") from exc

    url = _jwks_url()
    if not url:
        raise RuntimeError("Clerk is not configured (CLERK_JWKS_URL / CLERK_PUBLISHABLE_KEY)")

    header = jwt.get_unverified_header(token)
    if header.get("alg") != "RS256" or not header.get("kid"):
        raise ValueError("Unsupported Clerk token algorithm")
    key_data = next((k for k in _jwks() if k.get("kid") == header["kid"]), None)
    if not key_data:
        raise ValueError("Unknown Clerk signing key")

    from jwt.algorithms import RSAAlgorithm

    key = RSAAlgorithm.from_jwk(json.dumps(key_data))
    options: dict[str, Any] = {"require": ["exp", "iss", "sub"]}
    kwargs: dict[str, Any] = {}
    if CLERK_ISSUER:
        kwargs["issuer"] = CLERK_ISSUER
    if CLERK_AUDIENCE:
        kwargs["audience"] = CLERK_AUDIENCE
    else:
        options["verify_aud"] = False
    claims = jwt.decode(token, key=key, algorithms=["RS256"], options=options, **kwargs)

    if CLERK_ISSUER and claims.get("iss") != CLERK_ISSUER:
        raise ValueError("Clerk token issuer mismatch")
    return claims


_CLERK_USER_CACHE: dict[str, tuple[float, str]] = {}
_CLERK_USER_TTL = 600.0


def _clerk_user_email(user_id: str) -> str:
    """Email for a Clerk user id via the Backend API (cached, fail closed).

    Clerk's default session token carries no email claim, so without this the
    platform owner could never be recognized as owner.
    """
    if not user_id or not CLERK_SECRET_KEY:
        return ""
    cached = _CLERK_USER_CACHE.get(user_id)
    now = time.monotonic()
    if cached and cached[0] > now:
        return cached[1]
    email = ""
    try:
        request = urllib.request.Request(
            "https://api.clerk.com/v1/users/" + urllib.parse.quote(user_id, safe=""),
            headers={"Authorization": f"Bearer {CLERK_SECRET_KEY}"},
        )
        with urllib.request.urlopen(request, timeout=6) as response:
            data = json.loads(response.read())
        primary = data.get("primary_email_address_id")
        for item in data.get("email_addresses") or []:
            if item.get("id") == primary:
                email = str(item.get("email_address") or "")
                break
        email = email.strip().lower()
    except Exception as exc:
        logger.info("Could not read Clerk user %s: %s", user_id, exc)
    _CLERK_USER_CACHE[user_id] = (now + _CLERK_USER_TTL, email)
    return email


def _principal_from_claims(claims: Mapping[str, Any]) -> Principal:
    user_id = str(claims.get("sub") or claims.get("user_id") or "").strip()
    if not user_id:
        raise ValueError("Clerk token has no subject")
    org_id = str(claims.get("org_id") or "").strip()
    email = str(claims.get("email") or claims.get("primary_email") or "").strip().lower()
    if not email:
        email = _clerk_user_email(user_id)
    org_role = str(claims.get("org_role") or claims.get("role") or "").strip().lower()
    app_role = str((claims.get("public_metadata") or {}).get("role") or "").strip().lower()
    owner_user_id = os.getenv("HIVEDECK_OWNER_USER_ID", "").strip()
    is_primary_owner = (bool(email) and email == OWNER_EMAIL) or (bool(owner_user_id) and user_id == owner_user_id)
    is_owner = (
        org_role in {"org:admin", "admin", "owner"}
        or app_role in {"owner", "admin"}
        or is_primary_owner
    )
    role = "owner" if is_owner else "user"
    # Continuity: the platform owner's existing data lives under OWNER_EMAIL.
    # Without an active organization, keep that tenant so their own history,
    # brain and agents stay visible. Everyone else is keyed by Clerk identity.
    tenant_id = org_id or user_id
    if not org_id and is_primary_owner:
        tenant_id = OWNER_EMAIL
    return Principal(
        user_id=user_id,
        email=email,
        role=role,
        tenant_id=tenant_id,
        is_owner=is_owner,
        source="clerk",
    )


def _principal_from_headers(headers: Mapping[str, str], is_owner: bool) -> Principal | None:
    email = str(headers.get("x-hivedeck-user-email") or "").strip().lower()
    role = str(headers.get("x-hivedeck-user-role") or "").strip().lower()
    if not email and not role:
        return None
    owner = role == "owner" or (bool(email) and email == OWNER_EMAIL) or is_owner
    tenant = email or (OWNER_EMAIL if owner else "")
    if not tenant:
        return None
    return Principal(
        user_id=tenant,
        email=email,
        role="owner" if owner else role or "user",
        tenant_id=tenant,
        is_owner=owner,
        source="gateway",
    )


def _header_map(source: Any) -> Mapping[str, str]:
    if source is None:
        return {}
    if isinstance(source, dict):
        return source
    headers = getattr(source, "headers", None)
    if headers is None:
        return {}
    return {str(k).lower(): str(v) for k, v in headers.items()}


def resolve_principal(source: Any, client_host: str = "") -> Principal | None:
    """Resolve identity from a Request/WebSocket or a raw header mapping.

    ``source`` must be a trusted server-side object (Request, WebSocket) or a
    header map supplied by a trusted gateway -- never raw client JSON.
    """
    headers = _header_map(source)
    authorization = str(headers.get("authorization") or "").strip()

    # 1. Clerk session token is always checked first and is authoritative.
    if authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if token and clerk_enabled():
            try:
                return _principal_from_claims(verify_clerk_token(token))
            except Exception as exc:
                logger.info("Rejected Clerk token: %s", exc)
                return None
        if token and not clerk_enabled():
            principal = _supabase_principal(token)
            if principal is not None:
                return principal

    # 2. Explicit gateway secret makes header identity trustworthy.
    gateway_ok = bool(GATEWAY_TOKEN) and str(headers.get("x-hivedeck-gateway-token") or "").strip() == GATEWAY_TOKEN
    if gateway_ok:
        return _principal_from_headers(headers, is_owner=False)

    # 3. Compatibility only: loopback/trusted-proxy header identity, and only
    #    while Clerk is not configured. Once Clerk is enabled, a gateway token
    #    is required -- this closes the spoofing path from F-01.
    is_trusted = (client_host or "").strip().lower() in TRUSTED_PROXY_IPS
    if is_trusted and not clerk_enabled():
        return _principal_from_headers(headers, is_owner=False)

    return None


def principal_from_request(request: Request) -> Principal | None:
    client = request.client.host if request.client else ""
    return resolve_principal(request, client)


def principal_from_websocket(websocket: WebSocket) -> Principal | None:
    client = websocket.client.host if websocket.client else ""
    return resolve_principal(websocket, client)


def require_principal(request: Request) -> Principal:
    principal = principal_from_request(request)
    if principal is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return principal


def require_owner(request: Request) -> Principal:
    principal = require_principal(request)
    if not principal.is_owner:
        raise HTTPException(status_code=403, detail="Owner access required")
    return principal
