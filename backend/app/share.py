"""Share links, QR codes and device invites for Hivedeck.

The deck is served publicly through Tailscale Funnel with HTTP Basic auth.
This module produces QR codes for the deck URL and one-time invite links that
pair a new device with the hub.
"""
from __future__ import annotations

import base64
import io
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import qrcode
import qrcode.image.svg

from . import cloud_db, store

PUBLIC_URL = os.getenv("COMMAND_CENTRE_PUBLIC_URL", "https://hivedeck.perch-kingsnake.ts.net/").rstrip("/")
TAILNET_URL = os.getenv("COMMAND_CENTRE_T3_TAILNET", "hivedeck.perch-kingsnake.ts.net").strip()
PASSWORD_FILE = os.getenv("PUBLIC_DECK_PASSWORD_FILE", "/home/ubuntu/hivedeck-public-password")
HUB_URL = os.getenv("COMMAND_CENTRE_HUB_URL", "http://127.0.0.1:8787").rstrip("/")
HUB_USER = os.getenv("COMMAND_CENTRE_HUB_USER", "admin").strip()
HUB_PASSWORD = os.getenv("COMMAND_CENTRE_HUB_PASSWORD", "").strip()


def password() -> str:
    try:
        return open(PASSWORD_FILE, encoding="utf-8").read().strip()
    except OSError:
        return ""


def info() -> dict[str, Any]:
    return {
        "public_url": PUBLIC_URL + "/",
        "tailnet_url": "https://" + TAILNET_URL + "/",
        "password_configured": bool(password()),
        "login_user": os.getenv("PUBLIC_DECK_USER", "chris.hive").strip(),
        "login_url": PUBLIC_URL + "/login",
        "n8n_url": os.getenv("COMMAND_CENTRE_N8N_URL", "https://hivedeck.perch-kingsnake.ts.net:5680/").strip(),
        "share_url": PUBLIC_URL + "/?tab=Connect",
    }


def qr_data_url(text: str) -> str:
    """Generate a QR code as an SVG data URL (no external service)."""
    image = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage,
                        box_size=6, border=2)
    buffer = io.BytesIO()
    image.save(buffer)
    return "data:image/svg+xml;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _hub_token() -> str:
    if not HUB_PASSWORD:
        raise RuntimeError("Hub admin credentials are not configured")
    req = urllib.request.Request(
        HUB_URL + "/api/auth/login",
        data=json.dumps({"username": HUB_USER, "password": HUB_PASSWORD}).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        return str(json.load(response).get("access_token") or "")


def _hub_post(path: str, body: dict[str, Any], token: str) -> dict[str, Any]:
    req = urllib.request.Request(
        HUB_URL + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + token},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


def create_invite(expires_minutes: int = 1440) -> dict[str, Any]:
    """Mint a hub pairing code and return a shareable invite URL + QR."""
    expires_minutes = max(15, min(1440, int(expires_minutes)))
    token = _hub_token()
    result = _hub_post("/api/pairing/create", {"expires_minutes": expires_minutes}, token)
    code = str(result.get("code") or "")
    if not code:
        raise RuntimeError("Hub did not return a pairing code")
    url = PUBLIC_URL + "/invite?code=" + urllib.parse.quote(code)
    cloud_db.save_invite({
        "code": code,
        "url": url,
        "expires_at": result.get("expires_at"),
        "machine_label": "",
    })
    return {
        "code": code,
        "url": url,
        "expires_at": result.get("expires_at"),
        "qr": qr_data_url(url),
        "commands": {
            "windows": (
                "$env:HIVEDECK_PAIRING_CODE = '" + code + "'\n"
                "irm https://raw.githubusercontent.com/chriseee-v/hive.ai/main/installer/join.ps1 | iex"
            ),
            "linux": (
                "export HIVEDECK_PAIRING_CODE='" + code + "'\n"
                "curl -fsSL https://raw.githubusercontent.com/chriseee-v/hive.ai/main/installer/join.sh | bash"
            ),
        },
    }
