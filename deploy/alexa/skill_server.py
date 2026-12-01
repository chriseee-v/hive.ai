#!/usr/bin/env python3
"""Classic Alexa custom skill (ASK) endpoint for Hivedeck.

Voice requests are verified against Amazon's signing certificate, then mapped
to the same Hivedeck MCP tools used by T3/OpenCode. Alexa speaks the result.

No private Alexa+ Builder access, CodeArtifact, or @alexa-ai/cli required.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import importlib.util
import json
import os
import re
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.x509.oid import ExtensionOID

PORT = int(os.getenv("HIVEDECK_SKILL_PORT", "3556"))
ISSUER = os.getenv("HIVEDECK_MCP_ISSUER", "https://deck.hivedeck.online").rstrip("/")
RESOURCE = ISSUER + "/mcp"
SECRET_FILE = os.getenv("HIVEDECK_MCP_SECRET_FILE", "/home/ubuntu/hivedeck-mcp-secret")
HUB_API = os.getenv("HIVEDECK_MCP_HUB", "http://127.0.0.1:8787/api").rstrip("/")
ALLOW_UNAUTH = os.getenv("HIVEDECK_SKILL_ALLOW_UNAUTH", "0") == "1"
CERT_TIMEOUT = int(os.getenv("HIVEDECK_SKILL_CERT_TIMEOUT", "10"))

os.environ.setdefault("HIVEDECK_USER", "admin")
os.environ.setdefault("HIVEDECK_PASSWORD", "kXj7Za6bLwP1H503qRqTBGAC")
os.environ["HIVEDECK_API"] = HUB_API

_TOOL_FILE = os.getenv("HIVEDECK_MCP_TOOL_FILE",
                       "/home/ubuntu/hive-deck-src/tools/hivedeck-mcp.py")
_spec = importlib.util.spec_from_file_location("hivedeck_tools", _TOOL_FILE)
_tools = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_tools)
call_tool = _tools.call_tool

_CERT_CACHE: dict[str, tuple[object, float]] = {}


def signing_secret() -> bytes:
    try:
        value = open(SECRET_FILE, "rb").read().strip()
        if value:
            return value
    except OSError:
        pass
    value = os.urandom(32)
    with open(SECRET_FILE, "wb") as fh:
        fh.write(value)
    os.chmod(SECRET_FILE, 0o600)
    return value


def token_claims(token: str) -> dict | None:
    """Verify an access token issued by our Hivedeck OAuth server."""
    try:
        payload, digest = token.rsplit(".", 1)
        expected = hmac.new(signing_secret(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(digest, expected):
            return None
        raw = base64.urlsafe_b64decode(payload + "===")
        data = json.loads(raw)
        if data.get("aud") != RESOURCE or data.get("typ") not in (None, "access"):
            return None
        if float(data.get("exp", 0)) < time.time():
            return None
        return data
    except Exception:
        return None


def load_cert(url: str):
    """Fetch and cache Amazon's signing certificate, validating URL and SAN."""
    parsed = urllib.parse.urlparse(url)
    if (parsed.scheme != "https" or parsed.hostname != "s3.amazonaws.com"
            or not parsed.path.startswith("/echo.api/")):
        raise ValueError("invalid signing certificate URL")
    cached = _CERT_CACHE.get(url)
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    with urllib.request.urlopen(url, timeout=CERT_TIMEOUT) as resp:
        body = resp.read().decode("utf-8", errors="replace")
    match = re.search(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", body, re.S)
    if not match:
        raise ValueError("certificate not found in chain")
    cert = x509.load_pem_x509_certificate(match.group(0).encode())
    now = dt.datetime.now(dt.timezone.utc)
    if cert.not_valid_before_utc > now + dt.timedelta(minutes=5):
        raise ValueError("certificate not yet valid")
    if cert.not_valid_after_utc < now - dt.timedelta(minutes=5):
        raise ValueError("certificate expired")
    try:
        san = cert.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value
        if "echo.api" not in san.get_values_for_type(x509.DNSName):
            raise ValueError("certificate lacks echo.api SAN")
    except x509.ExtensionNotFound:
        raise ValueError("certificate lacks SAN")
    _CERT_CACHE[url] = (cert, cert.not_valid_after_utc.timestamp())
    return cert


def verify_signature(body: bytes, cert_url: str, signature: str) -> bool:
    try:
        cert = load_cert(cert_url)
        sig = base64.b64decode(signature)
        cert.public_key().verify(sig, body, padding.PKCS1v15(), hashes.SHA1())
        return True
    except Exception:
        return False


def slot(event, name: str) -> str:
    try:
        return str((event["request"]["intent"]["slots"][name]["value"] or "")).strip()
    except (KeyError, TypeError):
        return ""


def speak(text: str, card_title: str | None = None) -> dict:
    clean = " ".join(str(text).split())[:700]
    clean = clean.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    response = {
        "version": "1.0",
        "response": {
            "outputSpeech": {"type": "SSML", "ssml": f"<speak>{clean or 'Done.'}</speak>"},
            "shouldEndSession": True,
        },
    }
    if card_title:
        response["response"]["card"] = {"type": "Simple", "title": card_title, "content": clean}
    return response


def link_account() -> dict:
    return {
        "version": "1.0",
        "response": {
            "outputSpeech": {
                "type": "PlainText",
                "text": "Open the Alexa app, open the Hivedeck skill, and link your account first.",
            },
            "card": {"type": "LinkAccount"},
            "shouldEndSession": True,
        },
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/healthz"):
            return self._reply(200, {"ok": True})
        return self._reply(404, {"error": "not found"})

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path != "/alexa":
            return self._reply(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= 131072:
            return self._reply(400, {"error": "invalid body"})
        body = self.rfile.read(length)
        url = self.headers.get("SignatureCertChainUrl", "")
        sig = self.headers.get("Signature", "")
        if not url or not sig or not verify_signature(body, url, sig):
            return self._reply(401, {"error": "invalid signature"})
        try:
            event = json.loads(body)
        except Exception:
            return self._reply(400, {"error": "invalid json"})

        user = (event.get("session") or {}).get("user") or (event.get("context") or {}).get("System", {}).get("user", {})
        token = str(user.get("accessToken") or "")
        if not ALLOW_UNAUTH and not token_claims(token):
            return self._reply(200, link_account())

        req = event.get("request") or {}
        rtype = req.get("type")
        if rtype == "SessionEndedRequest":
            return self._reply(200, {"version": "1.0", "response": {"shouldEndSession": True}})
        if rtype == "LaunchRequest":
            return self._reply(200, speak(
                "Hivedeck ready. Ask me what is playing, to play a song, control the lights, "
                "check your machines, or check the PS five."))

        name = ((req.get("intent") or {}).get("name") or "")
        if name in ("AMAZON.CancelIntent", "AMAZON.StopIntent"):
            return self._reply(200, speak("Goodbye."))
        if name == "AMAZON.HelpIntent":
            return self._reply(200, speak(
                "You can say: what is playing, play a song, pause the music, set volume to thirty, "
                "turn the lights on, check my machines, or check the PS five."))

        tool, args, prefix = self.map_intent(name, event)
        if not tool:
            return self._reply(200, speak("I did not understand that. Say help for examples."))
        try:
            result = call_tool(tool, args)
            text = (result.get("content") or [{}])[0].get("text", "Done.")
            if result.get("isError"):
                text = "Hivedeck error. " + text
            return self._reply(200, speak(f"{prefix}{text}"))
        except Exception as exc:
            return self._reply(200, speak(f"Hivedeck failed: {type(exc).__name__}"))

    @staticmethod
    def map_intent(name, event):
        if name == "HivedeckStatusIntent":
            return "hivedeck_status", {}, "Here is the status. "
        if name == "MachinesIntent":
            return "hivedeck_machines", {}, "Here are your machines. "
        if name == "MusicStateIntent":
            return "hivedeck_music_state", {}, "Here is the music state. "
        if name == "PlaySongIntent":
            q = slot(event, "SONG")
            return ("hivedeck_music_play", {"query": q}, f"Playing {q}. ") if q else (None, None, None)
        if name == "MusicControlIntent":
            action = slot(event, "ACTION").lower()
            play_op = ("hivedeck_api", {"method": "POST", "path": "/music", "body": {"op": "play"}})
            ops = {
                "play": play_op,
                "resume": play_op,
                "pause": ("hivedeck_music_pause", {}),
                "next": ("hivedeck_music_next", {}),
                "skip": ("hivedeck_music_next", {}),
                "previous": ("hivedeck_music_prev", {}),
                "back": ("hivedeck_music_prev", {}),
                "stop": ("hivedeck_music_stop", {}),
            }
            if action not in ops:
                return None, None, None
            return ops[action][0], ops[action][1], f"Music {action}. "
        if name == "VolumeIntent":
            try:
                vol = int(float(slot(event, "NUMBER")))
            except ValueError:
                return None, None, None
            return "hivedeck_music_volume", {"volume": vol}, f"Volume {vol}. "
        if name == "LightsIntent":
            state = slot(event, "STATE").lower()
            if state not in ("on", "off"):
                return None, None, None
            return "hivedeck_lights", {"on": state == "on"}, f"Lights {state}. "
        if name == "PSFiveIntent":
            action = slot(event, "PS_ACTION").lower()
            if action in ("status", "state"):
                return "hivedeck_ps5_status", {}, "Here is the PS five status. "
            if action in ("home", "start", "stop", "wake"):
                return "hivedeck_ps5_action", {"op": action}, f"P S five {action}. "
            return None, None, None
        if name == "TasksIntent":
            return "hivedeck_tasks_list", {}, "Here are your tasks. "
        if name == "ServicesIntent":
            return "hivedeck_services", {}, "Here are your services. "
        if name == "ShellIntent":
            cmd = slot(event, "COMMAND")
            return ("hivedeck_shell", {"command": cmd}, "Command finished. ") if cmd else (None, None, None)
        return None, None, None


if __name__ == "__main__":
    signing_secret()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Hivedeck Alexa skill endpoint on 127.0.0.1:{PORT}/alexa", flush=True)
    server.serve_forever()
