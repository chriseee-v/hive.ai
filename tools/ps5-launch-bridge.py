"""Local bridge that opens a PS5 game/app by name through PS5 Agent Remote.

The PS5 has no "launch title" command on its power protocol. This bridge
uses the chiaki-ng sidecar's controller channel: go Home, open the console's
Search, type the name, and select the first result. It returns a screenshot so
the dashboard can show what happened; if the wrong tile was chosen, use the
web remote to finish manually.

Run:  python tools\\ps5-launch-bridge.py
Needs the sidecar on http://127.0.0.1:8765 (see tools/ps5-agent-remote).
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import subprocess
import sys
import time
from difflib import SequenceMatcher
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def _load_project_env() -> None:
    """Read the project .env so pacing/PS5 settings apply however the bridge is started."""
    env_path = ROOT / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            os.environ.setdefault(key, value)


_load_project_env()
SIDECAR = ROOT / "tools" / "ps5-agent-remote"
REMOTE = os.getenv("PS5_REMOTE_URL", "http://127.0.0.1:8765").rstrip("/")
PORT = int(os.getenv("COMMAND_CENTRE_PS5_LAUNCH_PORT", "8766"))
# Number of RIGHT taps from the top bar's first tab to the search icon.
SEARCH_RIGHTS = int(os.getenv("PS5_LAUNCH_SEARCH_RIGHTS", "2"))
SESSION_RETRIES = int(os.getenv("PS5_LAUNCH_SESSION_RETRIES", "3"))

# Automation pacing. "fast" trims fixed UI settle waits; "safe" restores the
# original conservative delays if a title's menus need longer to animate.
_SPEED = os.getenv("PS5_AUTOMATION_SPEED", os.getenv("COMMAND_CENTRE_PS5_SPEED", "fast")).strip().lower()
SPEED_FACTOR = {"fast": 0.45, "normal": 1.0, "safe": 1.5}.get(_SPEED, 0.45)
DEBUG_SCREENSHOTS = os.getenv("PS5_DEBUG_SCREENSHOTS", "0").strip().lower() in {"1", "true", "yes", "on"}
PRESS_GAP_MS = int(os.getenv("PS5_PRESS_GAP_MS", "90"))
RESTART_WAIT_S = float(os.getenv("PS5_RESTART_WAIT_S", "12"))


def wait(seconds: float) -> None:
    """Scaled UI settle wait. Kept non-zero so PS5 menus still register input."""
    if seconds <= 0:
        return
    time.sleep(max(0.05, seconds * SPEED_FACTOR))


class LaunchError(RuntimeError):
    pass


def remote(path: str, payload: dict | None = None, timeout: int = 60) -> dict:
    try:
        response = requests.post(f"{REMOTE}{path}", json=payload or {}, timeout=timeout)
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        raise LaunchError(f"PS5 Agent Remote at {REMOTE} did not answer: {exc}") from exc


_last_restart = 0.0


def restart_remote() -> None:
    """The native sidecar can die on a bad controller frame; bring it back."""
    global _last_restart
    if time.monotonic() - _last_restart < 30:
        return
    _last_restart = time.monotonic()
    env = dict(os.environ, PS5_HOST=os.getenv("COMMAND_CENTRE_PS5_HOST", "10.10.141.240"))
    logs = ROOT / "logs"
    logs.mkdir(exist_ok=True)
    with open(logs / "ps5-agent-remote.log", "ab") as out, open(logs / "ps5-agent-remote.err.log", "ab") as err:
        subprocess.Popen(
            [sys.executable, "server.py"], cwd=str(SIDECAR), env=env,
            stdout=out, stderr=err, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    time.sleep(RESTART_WAIT_S)


def state() -> dict:
    try:
        return requests.get(f"{REMOTE}/api/state", timeout=15).json()
    except (requests.RequestException, ValueError):
        restart_remote()
        try:
            return requests.get(f"{REMOTE}/api/state", timeout=15).json()
        except (requests.RequestException, ValueError) as exc:
            raise LaunchError(f"PS5 Agent Remote at {REMOTE} did not answer: {exc}") from exc


def ensure_connected() -> None:
    info = state()
    if not info.get("reachable"):
        raise LaunchError("The console is not reachable on the LAN.")
    if info.get("power") == "standby":
        remote("/api/action/wake")
        wait(8)
    for attempt in range(SESSION_RETRIES):
        info = state()
        if info.get("connected"):
            return
        result = remote("/api/action/connect")
        if result.get("ok"):
            return
        error = str(result.get("error") or "connect failed")
        # Sony keeps the old session reserved briefly after a disconnect.
        wait(5 + attempt * 10)
    raise LaunchError(f"Could not open a Remote Play session: {error}")


def press(button: str, hold_ms: int = 120) -> None:
    result = remote("/api/press", {"buttons": [button], "hold_ms": hold_ms, "gap_ms": PRESS_GAP_MS})
    if not result.get("ok"):
        raise LaunchError(f"Controller press {button} failed: {result.get('error')}")
    wait(0.4)


CLOSE_DOWNS = int(os.getenv("PS5_CLOSE_MENU_DOWNS", "0"))
OCR = None


def label_reader():
    global OCR
    if OCR is None:
        from rapidocr_onnxruntime import RapidOCR

        OCR = RapidOCR()
    return OCR


def _plain(text: str) -> str:
    return "".join(ch for ch in str(text).lower() if ch.isalnum())


def focus_reading(content: bytes) -> tuple[bool, float | None]:
    """Return (median x of OCR tokens, token texts) from the label under the Home row."""
    import cv2

    image = cv2.imdecode(np.frombuffer(content, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return None, []
    height = image.shape[0]
    crop = image[int(height * 0.21):int(height * 0.32), :]
    found, _ = label_reader()(crop)
    texts = [str(item[1]) for item in (found or [])]
    positions = [float(np.mean([pt[0] for pt in item[0]])) for item in (found or [])]
    median_x = float(np.median(positions)) if positions else None
    return median_x, texts


def name_matches(name: str, texts: list[str]) -> bool:
    target = _plain(name)
    if not target:
        return False
    for text in texts:
        value = _plain(text)
        if not value:
            continue
        if value in target or target in value or SequenceMatcher(None, value, target).ratio() >= 0.75:
            return True
    return False


def screenshot_bytes() -> bytes:
    try:
        response = requests.get(f"{REMOTE}/api/screen.jpg?w=960", timeout=30)
    except requests.RequestException as exc:
        raise LaunchError(f"Could not capture the console screen: {exc}") from exc
    if not response.headers.get("content-type", "").startswith("image"):
        raise LaunchError(f"Could not capture the console screen: {response.text[:200]}")
    return response.content


def screenshot() -> str:
    return base64.b64encode(screenshot_bytes()).decode("ascii")


def _ncc(a: np.ndarray, b: np.ndarray) -> float:
    a = a.astype(np.float32)
    b = b.astype(np.float32)
    a = (a - a.mean()) / (a.std() + 1e-6)
    b = (b - b.mean()) / (b.std() + 1e-6)
    return float(np.mean(a * b))


def _highlight_x(image: Image.Image) -> int | None:
    """Centre x of the tile outlined in white in the Home game row."""
    data = np.asarray(image.convert("RGB"))
    height, width, _ = data.shape
    top, bottom = int(height * 0.09), int(height * 0.25)
    region = data[top:bottom]
    bright = (region[:, :, 0] > 190) & (region[:, :, 1] > 190) & (region[:, :, 2] > 190)
    counts = bright.sum(axis=0)
    columns = np.where(counts > (bottom - top) * 0.5)[0]
    if len(columns) < 2:
        return None
    return int((columns.min() + columns.max()) / 2)


def _cover_variants(image: Image.Image) -> list[np.ndarray]:
    image = image.convert("RGB")
    variants = [image]
    width, height = image.size
    side = min(width, height)
    variants.append(image.crop(((width - side) // 2, 0, (width + side) // 2, side)))
    variants.append(image.crop(((width - side) // 2, (height - side) // 2,
                                (width + side) // 2, (height + side) // 2)))
    return [np.asarray(v.convert("L").resize((64, 64))) for v in variants]


def _find_cover(image: Image.Image, cover_url: str) -> tuple[int | None, int]:
    """Locate a library cover in the Home game row using SIFT art matching."""
    import cv2  # installed with the launch bridge

    if not cover_url.startswith("http"):
        return None, 0
    try:
        response = requests.get(cover_url, timeout=20)
        response.raise_for_status()
        cover = cv2.imdecode(
            np.frombuffer(response.content, dtype=np.uint8), cv2.IMREAD_GRAYSCALE
        )
    except (requests.RequestException, OSError, ValueError):
        return None, 0
    screen = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
    height = screen.shape[0]
    band = screen[int(height * 0.09):int(height * 0.25), :]
    sift = cv2.SIFT_create(nfeatures=1500, contrastThreshold=0.02)
    first, cover_desc = sift.detectAndCompute(cover, None)
    second, screen_desc = sift.detectAndCompute(band, None)
    if cover_desc is None or screen_desc is None:
        return None, 0
    pairs = cv2.BFMatcher(cv2.NORM_L2).knnMatch(cover_desc, screen_desc, k=2)
    good = [m for m, n in pairs if m.distance < 0.6 * n.distance]
    if len(good) < 4:
        return None, 0
    positions = [float(second[m.trainIdx].pt[0]) for m in good]
    bins: dict[int, list[float]] = {}
    for position in positions:
        bins.setdefault(int(position // 25), []).append(position)
    bucket = max(bins.values(), key=len)
    if len(bucket) < 4:
        return None, 0
    return int(np.median(bucket)), len(bucket)


def play_game(title: str, cover_url: str) -> dict:
    """Locate a library game's tile by cover art and press X on it."""
    ensure_connected()
    steps: list[str] = []
    # Native go_home can drop into the widget editor when the dashboard is in
    # edit mode. PS -> hold PS always returns to the normal Home game row.
    press("PS")
    wait(1.0)
    press("PS", hold_ms=800)
    wait(2.0)
    steps.append("Home screen (PS + hold PS)")

    if not navigate_to_cover(title, cover_url, steps):
        return {
            "launched": False,
            "title": title,
            "steps": steps,
            "error": "Could not match that cover on the Home game row. Select the tile in the web remote and use Press X.",
            "screenshot_b64": screenshot(),
        }
    press("CROSS")
    wait(6.0)
    steps.append(f"Highlighted {title}, X pressed")
    return {
        "launched": True,
        "title": title,
        "steps": steps,
        "screenshot_b64": screenshot(),
    }


def launch(title: str) -> dict:
    title = title.strip()
    if not title:
        raise LaunchError("Name the game or app to open.")
    steps: list[str] = []
    ensure_connected()
    steps.append("Remote Play session open")

    result = remote("/api/action/home")
    if not result.get("ok"):
        raise LaunchError(f"Home failed: {result.get('error')}")
    wait(1.0)
    steps.append("Home screen")

    press("UP")
    for _ in range(SEARCH_RIGHTS):
        press("RIGHT")
    press("CROSS")
    wait(1.0)
    steps.append("Search opened")

    # Skip the microphone tile; focus the text field and open the PS5 keyboard.
    press("RIGHT")
    press("CROSS")
    if not state().get("keyboard_open"):
        raise LaunchError(
            "The PS5 keyboard did not open, so the name could not be typed. "
            "Use 'Play selected game' or the PS5 web remote instead."
        )

    typed = remote("/api/text", {"text": title, "submit": True})
    if not typed.get("ok"):
        raise LaunchError(f"Typing the name failed: {typed.get('error')}")
    wait(2.0)
    steps.append(f"Searched for {title}")

    # First result is highlighted after submit; open it and verify the app.
    press("CROSS")
    wait(4.0)
    info = state()
    app = info.get("app") or ""
    steps.append("Opened first result" if app else "Selected first result (verify on screen)")

    return {
        "launched": bool(app),
        "title": title,
        "app": app,
        "title_id": info.get("title_id") or "",
        "steps": steps,
        "screenshot_b64": screenshot(),
    }


def play_selected() -> dict:
    """Press X on whatever is highlighted on the console right now.

    The user picks the tile in the web remote (or with the controller); this
    action only sends the CROSS press, then returns a screenshot.
    """
    ensure_connected()
    press("CROSS")
    wait(6.0)
    info = state()
    return {
        "launched": True,
        "app": info.get("app") or "",
        "steps": ["CROSS pressed on the highlighted tile"],
        "screenshot_b64": screenshot(),
    }


def navigate_to_cover(title: str, cover_url: str, steps: list[str]) -> bool:
    """Highlight the matching tile with fast analog-stick bursts.

    SIFT locates the cover on the Home row; local OCR reads the title label of
    the highlighted tile, so changing game order does not matter. Falls back
    to calibrated D-pad counting if OCR cannot read the label.
    """
    scale = 1.0
    for _ in range(14):
        content = screenshot_bytes()
        screen = Image.open(io.BytesIO(content)).convert("RGB")
        scale = screen.width / 960
        focus_x, texts = focus_reading(content)
        if name_matches(title, texts):
            steps.append(f"OCR matched {title}")
            return True
        target_x, _ = _find_cover(screen, cover_url)
        if target_x is None:
            return False
        direction = 1 if target_x > (focus_x if focus_x is not None else 128 * scale) else -1
        remote(
            "/api/play",
            {"steps": [{"left": [direction, 0], "ms": 300}], "frame_every_ms": 0,
             "width": 960, "enhance": False},
            timeout=45,
        )
        steps.append("stick RIGHT" if direction > 0 else "stick LEFT")
        wait(0.5)

    # Fallback: calibrated D-pad steps from the first tile.
    content = screenshot_bytes()
    screen = Image.open(io.BytesIO(content)).convert("RGB")
    target_x, _ = _find_cover(screen, cover_url)
    if target_x is None:
        return False
    focus_x = float(os.getenv("PS5_HOME_FOCUS_X", "128")) * scale
    tile_width = float(os.getenv("PS5_TILE_WIDTH", "60")) * scale
    moves = max(-12, min(12, round((target_x - focus_x) / tile_width)))
    for _ in range(abs(moves)):
        key = "RIGHT" if moves > 0 else "LEFT"
        press(key)
        steps.append(key)
    wait(0.5)
    return True


def close_game(title: str = "", cover_url: str = "") -> dict:
    """From a game: Home first, then close that game. No screenshots."""
    ensure_connected()
    steps: list[str] = []
    press("PS")
    wait(1.0)
    steps.append("PS: Control Centre")
    press("PS", hold_ms=800)
    wait(2.0)
    steps.append("Hold PS: back to Home")
    if cover_url:
        navigate_to_cover(title or "the game", cover_url, steps)
        steps.append(f"Highlighted {title}")
    press("OPTIONS")
    wait(1.0)
    steps.append("OPTIONS: game menu")
    for _ in range(CLOSE_DOWNS):
        press("DOWN")
    press("CROSS")
    wait(3.0)
    steps.append("X: Close Game")
    return {"steps": steps}


def go_home() -> dict:
    """PS -> hold PS: from game or Control Centre back to the Home screen."""
    ensure_connected()
    press("PS")
    wait(1.0)
    press("PS", hold_ms=800)
    wait(2.0)
    return {
        "steps": ["PS: Control Centre", "Hold PS: Home"],
        "screenshot_b64": screenshot(),
    }


def close_selected() -> dict:
    """OPTIONS -> DOWN -> X on the highlighted game tile.

    On current PS5 firmware Close Game is the first menu row, so the default
    is zero DOWN presses. Set PS5_CLOSE_MENU_DOWNS if your layout differs.
    """
    ensure_connected()
    app_before = state().get("app") or ""
    press("OPTIONS")
    wait(1.0)
    menu_shot = screenshot() if DEBUG_SCREENSHOTS else None
    for _ in range(CLOSE_DOWNS):
        press("DOWN")
    wait(0.5)
    choose_shot = screenshot() if DEBUG_SCREENSHOTS else None
    press("CROSS")
    wait(3.0)
    info = state()
    return {
        # DDP usually reports no app even while a game is running, so only
        # claim success when we saw one before and it is gone now.
        "closed": bool(app_before) and not bool(info.get("app")),
        "app": info.get("app") or "",
        "app_before": app_before,
        "steps": ["OPTIONS: context menu", f"DOWN x{CLOSE_DOWNS}: Close Game", "X: confirm"],
        "menu_screenshot_b64": menu_shot,
        "choose_screenshot_b64": choose_shot,
        "screenshot_b64": screenshot(),
    }


class Handler(BaseHTTPRequestHandler):
    def _json(self, status: int, value: dict) -> None:
        body = json.dumps(value).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        if self.path == "/health":
            self._json(200, {"ok": True, "remote": REMOTE})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        if self.path not in ("/launch", "/play-selected", "/close-game", "/go-home", "/close-selected", "/play-game"):
            self._json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
            body = json.loads(self.rfile.read(length) or b"{}")
            if self.path == "/play-selected":
                result = play_selected()
            elif self.path == "/close-game":
                result = close_game(str(body.get("title") or ""), str(body.get("image") or ""))
            elif self.path == "/go-home":
                result = go_home()
            elif self.path == "/close-selected":
                result = close_selected()
            elif self.path == "/play-game":
                result = play_game(str(body.get("title") or ""), str(body.get("image") or ""))
            else:
                result = launch(str(body.get("title") or ""))
            self._json(200, result)
        except LaunchError as exc:
            self._json(502, {"error": str(exc)})
        except Exception as exc:  # noqa: BLE001 - keep the bridge alive
            self._json(500, {"error": f"Launch failed: {exc}"})

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        pass


if __name__ == "__main__":
    print(f"PS5 launch bridge on http://127.0.0.1:{PORT} -> {REMOTE}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
