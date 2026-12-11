"""PlayStation 5 power state, wake, rest mode and Remote Play pairing.

Sony publishes no local API for the PS5.  Everything here rides the Remote Play
protocol that the official client uses, through the ``ps5-remoteplay`` package:
a DDP search on UDP 9302 answers with the console's name and power state, a
signed WAKEUP packet wakes it, and a registered session on TCP 9295 puts it back
into rest mode.  Nothing is exposed to the internet and the pairing credentials
never leave this host.

The library is optional: when it is not installed ``view()`` reports
``available: false`` with the install hint instead of breaking the backend.

Environment:
  COMMAND_CENTRE_PS5_HOST            console IP; otherwise the last seen or a discovery
  COMMAND_CENTRE_PS5_CREDENTIALS     store file (default <repo>/.run/admin/ps5.json)
  COMMAND_CENTRE_PS5_WAKE_TIMEOUT    seconds to wait for the console to come up (default 60)
  COMMAND_CENTRE_PS5_NPSSO           optional reusable PSN token; overrides the stored one
  COMMAND_CENTRE_PS5_BRIDGE_URL      optional launch bridge (see launch() below)

What is deliberately not here: launching a game.  The PS5 has no local title
launch command, and the only stack that can do it needs a full Remote Play
stream (video decode plus controller input over Takion) - that is a different
project, not a flag.  ``launch()`` says so instead of pretending.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import contextvars
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine

from . import store

STATE_FILE = "ps5.json"
CREDENTIALS_FILE = os.getenv("COMMAND_CENTRE_PS5_CREDENTIALS", "").strip()
CACHE_SECONDS = 5.0
_tenant_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("ps5_tenant", default="")


def set_tenant(tenant_id: str = "") -> contextvars.Token:
    return _tenant_ctx.set((tenant_id or "").strip().lower())


def reset_tenant(token: contextvars.Token) -> None:
    _tenant_ctx.reset(token)
PROBE_TIMEOUT = 4.0
DISCOVERY_TIMEOUT = 4.0
# Registration records an Np-AccountId for the console's auto-login. Wake and
# rest mode never use it (they ride the console-issued regist key), so pairing
# with only the console PIN needs a placeholder rather than a PSN round trip.
PIN_ACCOUNT_ID = base64.b64encode(bytes(8)).decode()

INSTALL_HINT = (
    "Install the local Remote Play client: "
    ".\\install-ps5.ps1 (or backend\\.venv\\Scripts\\python -m pip install "
    "--ignore-requires-python -r backend\\requirements-ps5.txt)"
)


class PS5Error(RuntimeError):
    """A console action failed in a way the dashboard should explain."""

    def __init__(self, message: str, code: int = 502) -> None:
        super().__init__(message)
        self.code = code


class PS5NotPaired(PS5Error):
    def __init__(self, message: str) -> None:
        super().__init__(message, 409)


class PS5Unavailable(PS5Error):
    def __init__(self, message: str) -> None:
        super().__init__(message, 503)


class PS5Unreachable(PS5Error):
    def __init__(self, message: str) -> None:
        super().__init__(message, 503)


class PS5LaunchUnsupported(PS5Error):
    def __init__(self, message: str) -> None:
        super().__init__(message, 501)


_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "host": None, "value": None}
_lib_state: dict[str, Any] = {"loaded": False, "module": None, "error": None}


def _library() -> Any:
    """Import ps5-remoteplay once; keep the reason if it is missing."""
    if not _lib_state["loaded"]:
        try:
            import ps5_remoteplay  # type: ignore[import-not-found]

            _lib_state["module"] = ps5_remoteplay
        except Exception as exc:  # InstallNotFound, ImportError, bad interpreter
            _lib_state["error"] = str(exc) or type(exc).__name__
        _lib_state["loaded"] = True
    return _lib_state["module"]


def _path(tenant_id: str = "") -> str:
    tid = (tenant_id or _tenant_ctx.get() or "").strip().lower()
    if tid:
        return ""
    return CREDENTIALS_FILE


def _state_file(tenant_id: str = "") -> str:
    tid = "".join(ch for ch in (tenant_id or _tenant_ctx.get() or "").lower() if ch.isalnum() or ch in "@._-")
    return f"ps5.{tid}.json" if tid else STATE_FILE


def _state(tenant_id: str = "") -> dict[str, Any]:
    data = store.read_json(_path(tenant_id) or _state_file(tenant_id), {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("credentials", {})
    return data


def _save(data: dict[str, Any], tenant_id: str = "") -> None:
    data = {**data, "updated_at": _now_iso()}
    store.write_json(_path(tenant_id) or _state_file(tenant_id), data)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _configured_host() -> str:
    return (os.getenv("COMMAND_CENTRE_PS5_HOST", "") or "").strip()


def _wake_timeout() -> float:
    try:
        return max(10.0, float(os.getenv("COMMAND_CENTRE_PS5_WAKE_TIMEOUT", "60")))
    except ValueError:
        return 60.0


def _run(factory: Callable[[], Coroutine[Any, Any, Any]], timeout: float = 25.0) -> Any:
    """Run one console coroutine on its own loop so FastAPI's loop stays free."""
    outcome: dict[str, Any] = {}

    def runner() -> None:
        try:
            outcome["value"] = asyncio.run(factory())
        except BaseException as exc:  # noqa: BLE001 - re-raised on the caller's thread
            outcome["error"] = exc

    thread = threading.Thread(target=runner, name="ps5-console", daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        raise PS5Unreachable(f"The PS5 did not finish answering within {timeout:.0f} seconds.")
    error = outcome.get("error")
    if error is not None:
        raise _translate(error)
    return outcome.get("value")


def _translate(exc: BaseException) -> PS5Error:
    if isinstance(exc, PS5Error):
        return exc
    name = type(exc).__name__
    message = str(exc) or name
    if name == "DeviceNotFound":
        return PS5Unreachable(
            "No PS5 answered on this network. Check the console is plugged in, on the same LAN, "
            "and that Remote Play is enabled."
        )
    if name == "PasscodeRequired":
        return PS5NotPaired(
            "The PS5 is asking for its 4-digit user passcode. Add \"passcode\" to the request "
            "(or turn the console passcode off) and try again."
        )
    if name == "PasscodeMismatch":
        return PS5Error("The PS5 rejected the 4-digit passcode.", 409)
    if name == "LoginFailed":
        return PS5Error(
            "The Remote Play login was refused. Pair the console again; the stored credentials "
            "may belong to a previous firmware or a different console.",
            409,
        )
    if name == "OAuthError":
        lowered = message.lower()
        if "invalid_grant" in lowered or "expired" in lowered:
            return PS5Error(
                "That sign-in code was already used or has expired: PlayStation Network codes are "
                "single-use and last about a minute. Press Start pairing again, open the sign-in link, "
                "sign in, then copy the redirect URL and paste it straight into the tab without retyping it.",
                400,
            )
        return PS5Error(f"PlayStation Network sign-in failed: {message}", 400)
    if name in {"ProtocolError", "RemotePlayHttpError", "PS5Error"}:
        return PS5Error(f"Remote Play protocol error: {message}", 502)
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return PS5Unreachable("The PS5 connection timed out.")
    if isinstance(exc, OSError):
        if "10048" in message or "Only one usage" in message:
            return PS5Error(
                "Local UDP 9295 is already in use. Close Sony's Remote Play app (or chiaki) and retry: "
                "pairing needs that port to announce this PC to the console.",
                409,
            )
        return PS5Unreachable(f"Could not reach the PS5: {message}")
    return PS5Error(f"Console communication failed: {message}", 502)


def _row(device: Any, state: dict[str, Any]) -> dict[str, Any]:
    status = getattr(device, "status", "")
    value = getattr(status, "value", str(status))
    status_text = str(value).lower()
    host_id = str(getattr(device, "id", "") or "")
    host = str(getattr(device, "host", "") or "")
    name = str(getattr(device, "name", "") or "")
    data = state.get("credentials") or {}
    paired = bool(host_id and host_id in data) or (not host_id and bool(data))
    return {
        "available": True,
        "reachable": True,
        "state": "awake" if status_text == "awake" else "standby",
        "name": name or None,
        "host": host or None,
        "host_id": host_id or None,
        "system_version": str(getattr(device, "system_version", "") or "") or None,
        "account_paired": paired,
        "credentials": len(data),
        "error": None,
        "checked_at": _now_iso(),
    }


def _unreachable(host: str | None, state: dict[str, Any], error: str) -> dict[str, Any]:
    return {
        "available": bool(_library()),
        "reachable": False,
        "state": "unreachable",
        "name": state.get("name"),
        "host": host,
        "host_id": state.get("host_id"),
        "system_version": None,
        "account_paired": bool(state.get("credentials")),
        "credentials": len(state.get("credentials") or {}),
        "error": error,
        "checked_at": _now_iso(),
    }


def _missing(host: str | None) -> dict[str, Any]:
    return {
        "available": False,
        "reachable": False,
        "state": "unknown",
        "name": None,
        "host": host,
        "host_id": None,
        "system_version": None,
        "account_paired": False,
        "credentials": 0,
        "error": f"The ps5-remoteplay package is not installed. {INSTALL_HINT}",
        "checked_at": _now_iso(),
    }


async def _probe(lib: Any, host: str | None) -> Any:
    if host:
        return await lib.get_device(host, timeout=PROBE_TIMEOUT)
    devices = await lib.discover(timeout=DISCOVERY_TIMEOUT)
    found = [item for item in devices if str(getattr(item, "type", "")).upper() == "PS5"]
    if not found:
        return None
    return found[0]


def _remember(device: Any) -> None:
    """Persist the console identity so the next status call is a direct query."""
    state = _state()
    host = str(getattr(device, "host", "") or "")
    host_id = str(getattr(device, "id", "") or "")
    name = str(getattr(device, "name", "") or "")
    changed = False
    for key, value in (("host", host), ("host_id", host_id), ("name", name)):
        if value and state.get(key) != value:
            state[key] = value
            changed = True
    if changed:
        _save(state)


def _status(force: bool = False) -> dict[str, Any]:
    lib = _library()
    state = _state()
    host = _configured_host() or state.get("host") or None
    if not lib:
        return _missing(host)

    with _lock:
        fresh = (
            not force
            and _cache["value"] is not None
            and _cache["host"] == host
            and time.monotonic() - _cache["at"] < CACHE_SECONDS
        )
        if fresh:
            return dict(_cache["value"])

    try:
        device = _run(lambda: _probe(lib, host), timeout=PROBE_TIMEOUT + DISCOVERY_TIMEOUT + 6)
    except PS5Error as exc:
        row = _unreachable(host, state, str(exc))
    else:
        if device is None:
            row = _unreachable(host, state, "No PS5 answered a discovery search on this network.")
        else:
            _remember(device)
            row = _row(device, _state())

    with _lock:
        _cache.update({"at": time.monotonic(), "host": host, "value": dict(row)})
    return row


def _bridge_url() -> str:
    return (os.getenv("COMMAND_CENTRE_PS5_BRIDGE_URL", "") or "").strip().rstrip("/")


def _persisted_npsso() -> str:
    """Reusable PSN token: environment overrides the local credential store."""
    return (os.getenv("COMMAND_CENTRE_PS5_NPSSO", "") or "").strip() or str(_state().get("npsso") or "")


def _launch_capability() -> dict[str, Any]:
    bridge = _bridge_url()
    if bridge:
        return {
            "supported": True,
            "bridge": bridge,
            "reason": "Delegating to the configured Remote Play launch bridge.",
        }
    return {
        "supported": False,
        "bridge": None,
        "reason": (
            "Launching a game needs a Remote Play stream (chiaki-class video plus controller "
            "input), not a power command. Set COMMAND_CENTRE_PS5_BRIDGE_URL to a bridge that "
            "implements POST /launch {title, host} to enable it."
        ),
    }


def view(force: bool = False, tenant_id: str = "") -> dict[str, Any]:
    """Console state, pairing state and what this host can actually do."""
    tok = set_tenant(tenant_id)
    try:
        row = _status(force=force)
        state = _state()
        row.update(
            {
                "launch": _launch_capability(),
                "configured_host": _configured_host() or None,
                "last_seen": state.get("updated_at"),
                "wake_timeout": _wake_timeout(),
                "psn_token_saved": bool(_persisted_npsso()),
                "hint": _next_step(row),
            }
        )
        return row
    finally:
        reset_tenant(tok)


def _next_step(row: dict[str, Any]) -> str | None:
    if not row.get("available"):
        return f"Install the console client, then restart the backend. {INSTALL_HINT}"
    if row.get("state") == "unreachable":
        return "Check the console and this PC share a LAN segment, then refresh."
    if not row.get("account_paired"):
        return "Wake the console and pair this PC before using Rest Mode or Wake."
    return None


def _credentials(state: dict[str, Any], host_id: str | None) -> Any:
    lib = _library()
    entries = state.get("credentials") or {}
    entry = entries.get(host_id or "") or (next(iter(entries.values()), None) if len(entries) == 1 else None)
    if not entry:
        raise PS5NotPaired(
            "This PC is not paired with the console. Open the PlayStation tab, wake the PS5 and "
            "run Pair Device to pair it."
        )
    return lib.Credentials.from_dict(entry)


def wake() -> dict[str, Any]:
    """Send WAKEUP and wait for the console to report itself awake."""
    lib = _library()
    if not lib:
        raise PS5Unavailable(f"The ps5-remoteplay package is not installed. {INSTALL_HINT}")
    state = _state()
    host = _configured_host() or state.get("host")
    if not host:
        row = _status(force=True)
        host = row.get("host")
    if not host:
        raise PS5Unreachable("The PS5 has not been discovered yet. Run a refresh first.")
    credentials = _credentials(_state(), state.get("host_id"))

    def flow() -> Any:
        async def inner() -> Any:
            # Do not require a DDP reply first: a console in rest mode may be
            # silent to discovery while still accepting the WAKEUP datagram.
            await lib.wake(host, credentials)
            try:
                await lib.wait_for_status(host, lib.DeviceStatus.AWAKE, timeout=_wake_timeout())
                return True
            except (TimeoutError, asyncio.TimeoutError):
                return False

        return inner()

    woke = _run(flow, timeout=_wake_timeout() + 20)
    with _lock:
        _cache.update({"at": 0.0, "host": None, "value": None})
    result = view(force=True)
    if not woke and result.get("state") != "awake":
        raise PS5Error(
            "The wake packet was sent, but the console did not come online. On the PS5 open "
            "Settings > System > Power Saving > Features Available in Rest Mode and turn on "
            "'Enable Turning On PS5 from Network' (plus 'Stay Connected to the Internet').",
            408,
        )
    return result


def standby(passcode: str | None = None) -> dict[str, Any]:
    """Put an awake console into rest mode."""
    lib = _library()
    if not lib:
        raise PS5Unavailable(f"The ps5-remoteplay package is not installed. {INSTALL_HINT}")
    state = _state()
    host = _configured_host() or state.get("host")
    if not host:
        row = _status(force=True)
        host = row.get("host")
    if not host:
        raise PS5Unreachable("The PS5 has not been discovered yet. Run a refresh first.")
    credentials = _credentials(_state(), state.get("host_id"))

    def flow() -> Any:
        async def inner() -> Any:
            await lib.standby(host, credentials, passcode=passcode or None)
            return True

        return inner()

    _run(flow, timeout=60)
    with _lock:
        _cache.update({"at": 0.0, "host": None, "value": None})
    # The console takes a few seconds to drop off the network; ask it once more.
    deadline = time.monotonic() + 12
    row = view(force=True)
    while time.monotonic() < deadline and row.get("state") == "awake":
        time.sleep(1.5)
        row = view(force=True)
    return row


def pair_url() -> dict[str, Any]:
    lib = _library()
    if not lib:
        raise PS5Unavailable(f"The ps5-remoteplay package is not installed. {INSTALL_HINT}")
    row = _status(force=True)
    if row.get("state") != "awake":
        raise PS5Error("Turn the console on first: pairing needs it awake.", 409)
    return {
        "url": lib.login_url(),
        "host": row.get("host"),
        "name": row.get("name"),
        "steps": [
            "On the PS5: Settings > System > Remote Play > Pair Device. The 8-digit code stays on screen while you pair.",
            "Sign in at playstation.com, then open https://ca.account.sony.com/api/v1/ssocookie in that browser and copy the 64-character npsso value. It is used on this machine only.",
            "Paste the npsso value and the 8-digit code below, then press Pair device.",
        ],
    }


def _pair_host() -> str:
    state = _state()
    host = _configured_host() or state.get("host")
    if not host:
        row = _status(force=True)
        host = row.get("host")
    if not host:
        raise PS5Unreachable("The PS5 has not been discovered yet. Wake it and refresh.")
    return host


def _store_pairing(host: str, credentials: Any, npsso: str | None = None) -> dict[str, Any]:
    row = _status(force=True)
    host_id = row.get("host_id") or host
    state = _state()
    entries = dict(state.get("credentials") or {})
    entries[host_id] = credentials.to_dict()
    update = {**state, "credentials": entries, "host": host, "host_id": host_id, "name": row.get("name")}
    if npsso:
        # Local, gitignored credential store. Keeps token reuse possible after
        # a backend restart without re-pasting it into the browser every time.
        update["npsso"] = str(npsso).strip()
    _save(update)
    with _lock:
        _cache.update({"at": 0.0, "host": None, "value": None})
    result = view(force=True)
    result["paired"] = True
    return result


def _account_id_from_npsso(npsso: str) -> str:
    """Resolve a browser NPSSO cookie to the base64 account id the console stores."""
    token = npsso.strip().strip('"').strip()
    if token.startswith("{"):
        try:
            token = str(json.loads(token).get("npsso") or "").strip()
        except json.JSONDecodeError as exc:
            raise PS5Error("The NPSSO text is not valid JSON.", 400) from exc
    if len(token) != 64:
        raise PS5Error(
            "The NPSSO token is 64 characters. Sign in at playstation.com, open "
            "https://ca.account.sony.com/api/v1/ssocookie in the same browser, and paste its npsso value.",
            400,
        )
    try:
        from psnawp_api import PSNAWP  # type: ignore[import-not-found]

        user_id = PSNAWP(token).me().account_id
        if not user_id:
            raise ValueError("PlayStation Network returned no account id")
        return base64.b64encode(int(user_id).to_bytes(8, "little")).decode()
    except Exception as exc:  # noqa: BLE001 - never echo the token itself
        raise PS5Error(
            f"PlayStation Network rejected the NPSSO token: {exc}. Sign in again at playstation.com, "
            "then open https://ca.account.sony.com/api/v1/ssocookie in that browser for a fresh one.",
            400,
        ) from exc


LIBRARY_TTL = 1800.0


def library(refresh: bool = False) -> dict[str, Any]:
    """Owned and played titles from PSN, using the saved NPSSO token."""
    token = _persisted_npsso()
    if not token:
        raise PS5Error(
            "Save your PSN npsso token in the PlayStation tab to load your game library.",
            409,
        )
    state = _state()
    cached = state.get("library")
    if cached and not refresh and time.time() - float(cached.get("at") or 0) < LIBRARY_TTL:
        return {"games": cached.get("games") or [], "account": cached.get("account"), "cached": True}
    try:
        from psnawp_api import PSNAWP  # type: ignore[import-not-found]
        from psnawp_api.models.client import Client  # type: ignore[import-not-found]

        client = PSNAWP(token)
        me = client.me()
        # psnawp's GameEntitlementsIterator stalls after its first page on this
        # account, so page the authenticated endpoint directly.
        url = Client(authenticator=client.authenticator).game_entitlements(limit=200)._url
        params = {
            "entitlementType": "1,2,3,4,5",
            "fields": "titleMeta,gameMeta,conceptMeta",
            "gameMetaPackageType": "PSGD,PS4GD",
            "titleId": "",
        }
        games: dict[str, dict[str, Any]] = {}
        offset = 0
        for _ in range(10):
            response = client.authenticator.get(url=url, params={**params, "offset": offset, "limit": 20})
            data = response.json()
            entries = data.get("entitlements") or []
            for entry in entries:
                title = entry.get("titleMeta") or {}
                concept = entry.get("conceptMeta") or {}
                game = entry.get("gameMeta") or {}
                name = game.get("name") or title.get("name") or concept.get("name")
                if not name:
                    continue
                key = str(concept.get("conceptId") or title.get("titleId") or name)
                games[key] = {
                    "name": str(name),
                    "title_id": title.get("titleId") or None,
                    "image": game.get("iconUrl") or concept.get("iconUrl") or title.get("imageUrl") or None,
                    "source": "owned",
                }
            offset += len(entries)
            if len(entries) < 20 or offset >= int(data.get("totalResults") or 0):
                break
        # Title stats are a slow, rate-limited second endpoint; the entitlement
        # list already covers installed/owned games, which is what the grid needs.
        result = sorted(games.values(), key=lambda game: game["name"].lower())
        account = me.online_id
    except Exception as exc:  # noqa: BLE001 - never echo the token
        raise PS5Error(
            f"PlayStation Network library lookup failed: {exc}. The saved token may have expired; "
            "get a fresh one from https://ca.account.sony.com/api/v1/ssocookie.",
            400,
        ) from exc
    state["library"] = {"at": time.time(), "games": result, "account": account}
    _save(state)
    return {"games": result, "account": account, "cached": False}


def pair_pin(pin: str, account_id: str | None = None, npsso: str | None = None) -> dict[str, Any]:
    """Pair with the code on the console and a real PSN account id.

    The console validates Np-AccountId at registration (HTTP 403 "Invalid PSN
    ID" otherwise). A browser NPSSO token resolves it without an OAuth redirect
    race. The token is kept in the local gitignored store for later use; wake
    and rest mode themselves ride the console-issued regist key.
    """
    lib = _library()
    if not lib:
        raise PS5Unavailable(f"The ps5-remoteplay package is not installed. {INSTALL_HINT}")
    code = "".join(ch for ch in str(pin) if ch.isdigit())
    if len(code) < 6:
        raise PS5Error(
            "Type the pairing code shown on the console (Settings > System > Remote Play > Pair Device).",
            400,
        )
    host = _pair_host()
    token = str(npsso or "").strip() or _persisted_npsso()
    value = str(account_id or "").strip()
    if not value and token:
        value = _account_id_from_npsso(token)
    if not value:
        entries = _state().get("credentials") or {}
        saved = next(iter(entries.values()), None) if entries else None
        value = str((saved or {}).get("accountId") or "").strip()
    value = value or PIN_ACCOUNT_ID

    def flow() -> Any:
        async def inner() -> Any:
            try:
                return await lib.register(host, value, code)
            finally:
                # register() closes its announce socket via a loop callback.
                # Give the loop one tick so a failed attempt does not leave
                # UDP 9295 bound and break the next try with WinError 10048.
                await asyncio.sleep(0.1)

        return inner()

    try:
        credentials = _run(flow, timeout=90)
    except PS5Error as exc:
        # The library still says "Link Device"; Sony renamed that row "Pair Device".
        message = str(exc).replace("Link Device", "Pair Device")
        if "registration search" in message:
            message = (
                "The console is not waiting for a pairing code, so it ignored the request. "
                "Open Settings > System > Remote Play > Pair Device, leave the 8-digit code on screen, "
                "and press Pair device again."
            )
            if len(code) == 6:
                message += (
                    " A 6-digit number is the PlayStation App linking code from the add-user flow, "
                    "not the 8-digit Remote Play code."
                )
        raise PS5Error(message, exc.code) from exc
    return _store_pairing(host, credentials, str(npsso or "").strip() or None)


def forget_token() -> dict[str, Any]:
    """Drop the reusable PSN token (an env var override still wins on reload)."""
    state = _state()
    state.pop("npsso", None)
    _save(state)
    return view(force=True)


def save_token(npsso: str) -> dict[str, Any]:
    """Validate and store a PSN token without re-pairing the console."""
    _account_id_from_npsso(npsso)
    state = _state()
    state["npsso"] = str(npsso).strip()
    _save(state)
    result = view(force=True)
    result["saved"] = True
    return result


def pair_finish(redirect: str, pin: str) -> dict[str, Any]:
    lib = _library()
    if not lib:
        raise PS5Unavailable(f"The ps5-remoteplay package is not installed. {INSTALL_HINT}")
    if not redirect.strip() or not pin.strip():
        raise PS5Error("The redirect URL and the PIN from the console are both required.", 400)
    host = _pair_host()

    def flow() -> Any:
        async def inner() -> Any:
            try:
                account_id = await lib.account_id_from_redirect(redirect.strip())
                return await lib.register(host, account_id, pin.strip())
            finally:
                await asyncio.sleep(0.1)

        return inner()

    credentials = _run(flow, timeout=90)
    return _store_pairing(host, credentials)


def unpair() -> dict[str, Any]:
    state = _state()
    _save({**state, "credentials": {}})
    with _lock:
        _cache.update({"at": 0.0, "host": None, "value": None})
    return view(force=True)


def configure(host: str | None = None, name: str | None = None) -> dict[str, Any]:
    state = _state()
    update = dict(state)
    if host is not None:
        cleaned = str(host).strip()
        if cleaned and not _looks_like_host(cleaned):
            raise PS5Error("The console address must be an IPv4 address or hostname.", 400)
        update["host"] = cleaned or state.get("host")
    if name is not None:
        update["name"] = str(name).strip()[:60] or state.get("name")
    if update != state:
        _save(update)
        with _lock:
            _cache.update({"at": 0.0, "host": None, "value": None})
    return view(force=True)


def _looks_like_host(value: str) -> bool:
    parts = value.split(".")
    if len(parts) == 4 and all(part.isdigit() and 0 <= int(part) <= 255 for part in parts):
        return True
    if len(value) > 253 or not value:
        return False
    return all(char.isalnum() or char in "-_." for char in value)


def _bridge_post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    bridge = _bridge_url()
    if not bridge:
        raise PS5LaunchUnsupported(
            "No launch bridge is configured. Run .\\start-ps5-games.ps1 and restart the backend."
        )
    request = urllib.request.Request(
        f"{bridge}{path}",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            body = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise PS5Error(f"The launch bridge refused the request: HTTP {exc.code} {detail}", 502) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise PS5Unavailable(f"The launch bridge at {bridge} is not reachable: {exc}") from exc
    try:
        return json.loads(body or "{}")
    except json.JSONDecodeError:
        return {"response": body[:400]}


def launch(title: str) -> dict[str, Any]:
    """Best-effort title launch: search the console UI for the name and open it."""
    capability = _launch_capability()
    if not capability["supported"]:
        raise PS5LaunchUnsupported(capability["reason"])
    row = _status(force=True)
    result = _bridge_post("/launch", {"title": str(title).strip(), "host": row.get("host")})
    return {"launched": True, "bridge": _bridge_url(), "title": str(title).strip(), "result": result}


def play_selected() -> dict[str, Any]:
    """Start the game currently highlighted on the console Home screen."""
    capability = _launch_capability()
    if not capability["supported"]:
        raise PS5LaunchUnsupported(capability["reason"])
    result = _bridge_post("/play-selected", {})
    return {"launched": True, "bridge": _bridge_url(), "result": result}


def play_library_game(title: str, image: str | None = None) -> dict[str, Any]:
    """Find a library game's tile on the console by cover art, then press X."""
    capability = _launch_capability()
    if not capability["supported"]:
        raise PS5LaunchUnsupported(capability["reason"])
    result = _bridge_post("/play-game", {"title": str(title).strip(), "image": image or ""})
    if result.get("launched"):
        state = _state()
        state["last_game"] = {"title": str(title).strip(), "image": image or ""}
        _save(state)
    return {"launched": True, "bridge": _bridge_url(), "result": result}


def close_game() -> dict[str, Any]:
    """Close the running game through the console's own switcher menu."""
    capability = _launch_capability()
    if not capability["supported"]:
        raise PS5LaunchUnsupported(capability["reason"])
    last = _state().get("last_game") or {}
    result = _bridge_post("/close-game", {
        "title": str(last.get("title") or ""),
        "image": str(last.get("image") or ""),
    })
    return {"closed": bool(result.get("closed")), "bridge": _bridge_url(), "result": result}


def go_home() -> dict[str, Any]:
    """PS -> hold PS, returning to the Home screen with a checkpoint image."""
    capability = _launch_capability()
    if not capability["supported"]:
        raise PS5LaunchUnsupported(capability["reason"])
    return {"bridge": _bridge_url(), "result": _bridge_post("/go-home", {})}


def close_selected() -> dict[str, Any]:
    """OPTIONS -> DOWN -> X on the tile the user highlighted."""
    capability = _launch_capability()
    if not capability["supported"]:
        raise PS5LaunchUnsupported(capability["reason"])
    result = _bridge_post("/close-selected", {})
    return {"closed": bool(result.get("closed")), "bridge": _bridge_url(), "result": result}


def apply(body: dict[str, Any], tenant_id: str = "") -> dict[str, Any]:
    """Dashboard actions. Same shape as the other admin surfaces."""
    tok = set_tenant(tenant_id)
    try:
        op = str(body.get("op") or "").strip()
        if op in {"", "refresh"}:
            return view(force=bool(body.get("force")))
        if op == "wake":
            return wake()
        if op == "standby":
            return standby(str(body.get("passcode") or "").strip() or None)
        if op == "config":
            return configure(body.get("host"), body.get("name"))
        if op == "pair.start":
            return pair_url()
        if op == "pair.pin":
            return pair_pin(
                str(body.get("pin") or ""),
                body.get("account_id"),
                body.get("npsso"),
            )
        if op == "pair.finish":
            return pair_finish(str(body.get("redirect") or ""), str(body.get("pin") or ""))
        if op == "pair.clear":
            return unpair()
        if op == "pair.forget-token":
            return forget_token()
        if op == "psn.save":
            return save_token(str(body.get("npsso") or ""))
        if op == "launch":
            title = str(body.get("title") or body.get("app") or "").strip()
            if not title:
                raise PS5Error("Name the game or app to launch.", 400)
            return launch(title)
        if op == "play_selected":
            return play_selected()
        if op == "play_library_game":
            return play_library_game(str(body.get("title") or ""), body.get("image"))
        if op == "close_game":
            return close_game()
        if op == "go_home":
            return go_home()
        if op == "close_selected":
            return close_selected()
        raise PS5Error(f"Unknown PlayStation action: {op or '(none)'}", 400)
    finally:
        reset_tenant(tok)


def tool_status() -> dict[str, Any]:
    """Compact answer for the chat tool catalog."""
    row = view()
    return {
        key: row.get(key)
        for key in ("available", "reachable", "state", "name", "host", "account_paired", "error", "checked_at")
    }


def tool_wake() -> dict[str, Any]:
    row = wake()
    return {"woke": True, "state": row.get("state"), "name": row.get("name"), "host": row.get("host")}


def tool_standby(passcode: str | None = None) -> dict[str, Any]:
    row = standby(passcode)
    return {"standby": row.get("state") != "awake", "state": row.get("state"), "name": row.get("name")}
