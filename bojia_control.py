#!/usr/bin/env python3
"""Control Bojia / MohuanLED (BJ_LED) Bluetooth LED lights.

Protocol reference (verified against sniffed traffic):
    power on   69 96 06 01 01
    power off  69 96 02 01 00
    colour     69 96 05 02 RR GG BB
    mode       69 96 03 04 MM SS

Usage:
    python bojia_control.py                 # interactive menu
    python bojia_control.py --scan          # list nearby devices
    python bojia_control.py --on --color ff4000
    python bojia_control.py --brightness 60 --color 0080ff
    python bojia_control.py --off
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

# BLE connect timeout (seconds). The old 25-30s defaults made unreachable
# lights stall voice/hub calls for ~45s; 8s fails fast while still covering
# normal in-range connects (usually <2s). Override with HIVEDECK_BLE_TIMEOUT.
BLE_TIMEOUT = float(os.environ.get("HIVEDECK_BLE_TIMEOUT", "8"))

try:
    from bleak import BleakClient, BleakScanner, BLEDevice
except ImportError:  # pragma: no cover
    sys.exit("bleak is missing. Install it with:  py -m pip install bleak")

CONFIG_PATH = Path(__file__).with_name("bojia_device.json")
COMMAND_PATH = Path(__file__).with_name("bojia_commands.txt")

POWER_ON = bytes.fromhex("6996060101")
POWER_OFF = bytes.fromhex("6996020100")

# Characteristic UUIDs used by BJ_LED / MohuanLED controllers.
PREFERRED_UUIDS = (
    "0000ee01-0000-1000-8000-00805f9b34fb",
    "0000ee02-0000-1000-8000-00805f9b34fb",
    "0000ee02-0000-1000-2000-00805f9b34fb",
    "0000ae01-0000-1000-8000-00805f9b34fb",
    "0000ffe1-0000-1000-8000-00805f9b34fb",
    "0000fff1-0000-1000-8000-00805f9b34fb",
)

# Names these controllers advertise under. Deliberately narrow: other
# "LED..." devices (LEDnetWF, ELK-BLEDOM, ...) speak different protocols.
NAME_HINTS = ("BJ_LED", "BOJIA", "MOHUAN")

PRESETS = {
    "1": ("Red", (255, 0, 0)),
    "2": ("Green", (0, 255, 0)),
    "3": ("Blue", (0, 0, 255)),
    "4": ("White", (255, 255, 255)),
    "5": ("Warm white", (255, 180, 80)),
    "6": ("Purple", (180, 0, 255)),
    "7": ("Cyan", (0, 255, 255)),
    "8": ("Orange", (255, 90, 0)),
    "9": ("Pink", (255, 40, 120)),
}


# --------------------------------------------------------------------------- #
# Protocol helpers
# --------------------------------------------------------------------------- #
def color_cmd(r: int, g: int, b: int, level: int = 255) -> bytes:
    """Build a solid-colour packet. Values are 0-255.

    App mode: RGB = full hue, level = brightness (matches the remote/app).
    """
    for v in (r, g, b, level):
        if not 0 <= v <= 255:
            raise ValueError("values must be between 0 and 255")
    return bytes([0x69, 0x96, 0x05, 0x02, r, g, b, level])


def mode_cmd(mode: int, speed: int = 1) -> bytes:
    """Build an effect-mode packet (mode 0x00-0x15, speed 0x01 fast - 0x0a slow)."""
    if not 0 <= mode <= 0x15:
        raise ValueError("mode must be between 0 and 21")
    if not 1 <= speed <= 0x0A:
        raise ValueError("speed must be between 1 (fast) and 10 (slow)")
    return bytes([0x69, 0x96, 0x03, 0x04, mode, speed])


def is_likely_light(name: str | None) -> bool:
    return bool(name) and any(hint in name.upper() for hint in NAME_HINTS)


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #
def load_config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(address: str, name: str | None) -> None:
    try:
        CONFIG_PATH.write_text(
            json.dumps(
                {"address": address, "name": name or "", "grb": CHANNEL_ORDER == "grb"},
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError as exc:
        print(f"(could not save device: {exc})")


# --------------------------------------------------------------------------- #
# Light
# --------------------------------------------------------------------------- #
class Light:
    def __init__(self, address: str, name: str | None = None, device=None) -> None:
        self.address = address
        self.name = name or address
        self.device = device
        self.client: BleakClient | None = None
        self.char = None
        self.brightness = 255
        self.color: tuple[int, int, int] = (255, 255, 255)

    async def __aenter__(self) -> "Light":
        await self.connect()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.disconnect()

    async def connect(self) -> None:
        print(f"Connecting to {self.name} ({self.address}) ...")
        if self.device is not None:
            self.client = BleakClient(self.device, timeout=BLE_TIMEOUT)
            await self.client.connect()
            if not self.client.is_connected:
                raise RuntimeError("connection failed")
        else:
            # Try Windows direct connect first.
            try:
                self.client = await self._winrt_connect()
                if not self.client.is_connected:
                    raise RuntimeError("connection failed")
                self.char = self._find_write_char()
                if self.char is None or not self._is_vendor_char(self.char):
                    raise RuntimeError("direct connect landed on the wrong device")
            except Exception as exc:
                print(f"  direct connect unusable ({exc}); scanning instead ...")
                await self.disconnect()
                devices = await scan(8.0, 8.0)
                found = next((d for d in devices if d["address"].lower() == self.address.lower()), None)
                if found is None:
                    found = next((d for d in devices if d["likely"]), None)
                if found is None:
                    raise RuntimeError(
                        f"controller not found - saved device {self.address} ({self.name}) "
                        "is not advertising. Power-cycle the light strip, keep the phone "
                        "app closed, and retry."
                    )
                self.device = found["device"]
                self.address = found["address"]
                self.name = found["name"] or self.name
                self.client = BleakClient(self.device, timeout=BLE_TIMEOUT)
                await self.client.connect()
                if not self.client.is_connected:
                    raise RuntimeError("connection failed")

        self.char = self._find_write_char()
        if self.char is None:
            await self.disconnect()
            raise RuntimeError("no writable characteristic found")
        print(f"Connected. Write characteristic: {self.char.uuid}")

    def _is_vendor_char(self, char) -> bool:
        u = char.uuid.lower()
        return any(tag in u for tag in ("ee", "ff", "ae", "ffe", "fff"))

    async def _winrt_connect(self) -> BleakClient:
        from winrt.windows.devices.bluetooth import BluetoothLEDevice

        addr_int = int(self.address.replace(":", "").replace("-", ""), 16)
        bt_dev = await BluetoothLEDevice.from_bluetooth_address_async(addr_int)
        ble = BLEDevice(self.address, self.name, bt_dev)
        client = BleakClient(ble, timeout=BLE_TIMEOUT)
        await client.connect()
        return client

    async def disconnect(self) -> None:
        if self.client and self.client.is_connected:
            try:
                await self.client.disconnect()
            except Exception:
                pass

    def _find_write_char(self):
        writable = []
        preferred = {u.lower(): i for i, u in enumerate(PREFERRED_UUIDS)}

        for service in self.client.services:
            for char in service.characteristics:
                props = {p.lower() for p in char.properties}
                if "write" not in props and "write-without-response" not in props:
                    continue
                writable.append(char)
                if char.uuid.lower() in preferred:
                    return char

        # Prefer notify-capable vendor channels, then anything writable.
        for char in writable:
            if "ee0" in char.uuid.lower():
                return char
        return writable[0] if writable else None

    async def send(self, payload: bytes) -> None:
        if not self.client or not self.client.is_connected or self.char is None:
            raise RuntimeError("not connected")

        props = {p.lower() for p in self.char.properties}
        # Write-without-response is the norm for these controllers, but some
        # clones only accept acknowledged writes.
        use_response = "write" in props and "write-without-response" not in props
        try:
            await self.client.write_gatt_char(self.char, payload, response=use_response)
        except Exception:
            await self.client.write_gatt_char(self.char, payload, response=not use_response)
        await asyncio.sleep(0.12)

    # -- commands ---------------------------------------------------------- #
    async def on(self) -> None:
        await self.send(POWER_ON)
        await asyncio.sleep(0.15)
        r, g, b = self.color
        await self.send(color_cmd(r, g, b, self.brightness))

    async def off(self) -> None:
        await self.send(POWER_OFF)

    async def set_color(self, r: int, g: int, b: int, remember: bool = True) -> None:
        """Set colour. RGB carries the hue at full intensity; brightness is the level byte."""
        if remember:
            self.color = (r, g, b)
        await self.send(color_cmd(r, g, b, self.brightness))

    async def set_brightness(self, level: int) -> None:
        """Brightness 0-255 is the level byte on this controller."""
        if not 0 <= level <= 255:
            raise ValueError("brightness must be between 0 and 255")
        self.brightness = level
        r, g, b = self.color
        await self.send(color_cmd(r, g, b, level))

    async def set_mode(self, mode: int, speed: int = 1) -> None:
        await self.send(mode_cmd(mode, speed))


# --------------------------------------------------------------------------- #
# Device discovery
# --------------------------------------------------------------------------- #
async def scan(timeout: float = 8.0, wait: float = 0.0) -> list[dict]:
    """Scan for BLE devices. With ``wait``, keep rescanning until a likely
    controller shows up or the time budget runs out."""
    import time

    print(f"Scanning for Bluetooth devices ({timeout:.0f}s) ...")
    deadline = time.monotonic() + max(wait, timeout)
    merged: dict[str, dict] = {}

    while True:
        found = await BleakScanner.discover(timeout=timeout, return_adv=True)
        for address, (device, adv) in found.items():
            name = device.name or adv.local_name or ""
            existing = merged.get(address)
            rssi = getattr(adv, "rssi", None)
            if existing is None or (rssi or -999) > (existing["rssi"] or -999):
                merged[address] = {
                    "address": address,
                    "name": name,
                    "rssi": rssi,
                    "likely": is_likely_light(name),
                    "device": device,
                }
        if any(d["likely"] for d in merged.values()):
            break
        if time.monotonic() >= deadline:
            break
        print("  no controller yet - still looking ...")

    devices = list(merged.values())
    devices.sort(key=lambda d: (not d["likely"], -(d["rssi"] or -999)))
    return devices


def print_devices(devices: list[dict]) -> None:
    if not devices:
        print("No Bluetooth devices found. Is the light powered on?")
        return
    print("\n  #  Name                            RSSI   Address")
    print("  " + "-" * 58)
    for i, d in enumerate(devices):
        mark = "*" if d["likely"] else " "
        name = (d["name"] or "(unnamed)")[:30]
        rssi = f"{d['rssi']} dBm" if d["rssi"] is not None else "   ?"
        print(f" {mark}{i:>2}  {name:<30}  {rssi:>7}  {d['address']}")
    print("\n  * = looks like a Bojia / MohuanLED controller")


async def resolve_device(args) -> dict | None:
    """Pick the device from --device, --name/--index, saved config, or a prompt."""
    config = load_config()

    # Try a short scan first so we get a reliable scanned BLEDevice handle.
    # Fall back to a Windows direct connect by address if the controller is
    # not currently advertising (common after a session).
    saved = config.get("address")
    if (
        saved
        and not args.scan
        and not getattr(args, "name", None)
        and getattr(args, "index", None) is None
        and not getattr(args, "serve", False)
    ):
        devices = await scan(min(args.timeout, 5.0), 0.0)
        for d in devices:
            if d["address"].lower() == str(saved).lower():
                print(f"Using saved device: {d['name'] or 'unnamed'} ({d['address']})")
                return d
        print(
            f"Saved device {saved} is not advertising; "
            "trying a Windows direct connect by address ..."
        )
        return {"address": saved, "name": config.get("name") or "BJ_LED_M", "device": None}

    devices = await scan(args.timeout, getattr(args, "wait", 0.0))

    if args.name:
        needle = args.name.lower()
        devices = [d for d in devices if needle in (d["name"] or "").lower()]

    if not devices:
        saved = config.get("address")
        if saved:
            print("No device advertising; trying a Windows direct connect ...")
            return {"address": saved, "name": "BJ_LED_M", "device": None}
        print("No matching device. Power-cycle the light and try again.")
        return None

    if args.device:
        for d in devices:
            if d["address"].lower() == args.device.lower():
                return d
        # A random BLE address can rotate between power cycles.
        likely = [d for d in devices if d["likely"]]
        if len(likely) == 1:
            print(
                f"{args.device} not seen; using {likely[0]['name']} "
                f"({likely[0]['address']}) instead."
            )
            return likely[0]
        # Nothing matched by scan - but Windows can often still reach the
        # controller directly by address even when it isn't advertising.
        if args.device or config.get("address"):
            target_addr = args.device or config.get("address")
            print(
                f"{target_addr} is not advertising right now; "
                "trying a Windows direct connect by address ..."
            )
            return {"address": target_addr, "name": "BJ_LED_M", "device": None}
        print(f"Device {args.device} is not advertising right now.")
        print_devices(devices)
        return None

    if args.index is not None:
        if not 0 <= args.index < len(devices):
            print(f"--index out of range (0-{len(devices) - 1})")
            return None
        return devices[args.index]

    saved = config.get("address")
    if saved:
        for d in devices:
            if d["address"].lower() == str(saved).lower():
                print(f"Using saved device: {d['name'] or 'unnamed'} ({d['address']})")
                return d

    likely = [d for d in devices if d["likely"]]
    if len(likely) == 1:
        d = likely[0]
        print(f"Found one likely controller: {d['name']} ({d['address']})")
        return d

    # Fall back to the remembered device via a Windows direct connect, even
    # when it is not currently advertising.
    saved = config.get("address")
    if saved and not any(d["address"].lower() == str(saved).lower() for d in devices):
        print(
            f"Saved device {saved} is not advertising; "
            "trying a Windows direct connect by address ..."
        )
        return {"address": saved, "name": config.get("name") or "BJ_LED_M", "device": None}

    print_devices(devices)

    if args.on or args.off or args.color or args.brightness is not None or args.mode is not None:
        print("\nSeveral candidates - re-run with --index N, --name TEXT or --device MAC.")
        return None

    try:
        raw = await asyncio.to_thread(input, "\nEnter the number of your light: ")
        idx = int(raw.strip())
    except (ValueError, EOFError, KeyboardInterrupt):
        print("Invalid selection.")
        return None

    if not 0 <= idx < len(devices):
        print("Invalid selection.")
        return None
    return {"address": devices[idx]["address"], "name": devices[idx]["name"]}


# --------------------------------------------------------------------------- #
# Parsing helpers
# --------------------------------------------------------------------------- #
# Channel order for this strip. "rgb" = standard; "grb" = green/red/blue (common
# on WS2812-based strips). Set via --grb or saved in the config file.
CHANNEL_ORDER = "rgb"


def parse_color(value: str, order: str | None = None) -> tuple[int, int, int]:
    order = (order or CHANNEL_ORDER).lower()
    value = value.strip().lstrip("#")
    if "," in value:
        parts = [int(p) for p in value.split(",")]
        if len(parts) != 3:
            raise ValueError("expected R,G,B")
        rgb = tuple(parts)
    elif len(value) == 6:
        rgb = tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))
    elif len(value) == 3:
        rgb = tuple(int(c * 2, 16) for c in value)
    else:
        raise ValueError("use RRGGBB, #RRGGBB or R,G,B")
    if any(not 0 <= c <= 255 for c in rgb):
        raise ValueError("RGB values must be 0-255")
    if order == "grb":
        r, g, b = rgb
        rgb = (g, r, b)
    return rgb  # type: ignore[return-value]


async def ask_int(prompt: str, low: int, high: int) -> int | None:
    try:
        raw = await asyncio.to_thread(input, prompt)
        value = int(raw.strip())
    except (ValueError, EOFError, KeyboardInterrupt):
        print("Invalid number.")
        return None
    if not low <= value <= high:
        print(f"Enter a number between {low} and {high}.")
        return None
    return value


# --------------------------------------------------------------------------- #
# Interactive menu
# --------------------------------------------------------------------------- #
MENU = """
========================================
  Bojia LED Controller
========================================
 1. Turn ON
 2. Turn OFF
 3. Set custom RGB colour
 4. Brightness
 5. Colour presets
 6. Effect modes
 7. Rescan / switch device
 0. Exit
----------------------------------------"""


async def interactive(light: Light) -> bool:
    """Run the menu. Returns True when the user wants to rescan for a device."""
    while True:
        print(MENU)
        try:
            choice = (await asyncio.to_thread(input, "Choose option: ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return False

        try:
            if choice == "1":
                await light.on()
                print("-> Lights ON")
            elif choice == "2":
                await light.off()
                print("-> Lights OFF")
            elif choice == "3":
                rgb = parse_color(
                    (await asyncio.to_thread(input, "Enter RRGGBB (or R,G,B): ")).strip()
                )
                await light.set_color(*rgb)
                print(f"-> Colour set to RGB{rgb}")
            elif choice == "4":
                level = await ask_int("Brightness 0-255: ", 0, 255)
                if level is not None:
                    await light.set_brightness(level)
                    print(f"-> Brightness {level}")
            elif choice == "5":
                print()
                for key, (label, rgb) in PRESETS.items():
                    print(f"  {key}. {label:<12} RGB{rgb}")
                key = (await asyncio.to_thread(input, "Preset: ")).strip()
                if key in PRESETS:
                    label, rgb = PRESETS[key]
                    await light.set_color(*rgb)
                    print(f"-> {label}")
                else:
                    print("Unknown preset.")
            elif choice == "6":
                print("\n  Modes 0-21, speed 1 (fast) - 10 (slow).")
                mode = await ask_int("Mode: ", 0, 0x15)
                if mode is None:
                    continue
                speed = await ask_int("Speed: ", 1, 10)
                if speed is None:
                    continue
                await light.set_mode(mode, speed)
                print(f"-> Mode {mode}, speed {speed}")
            elif choice == "7":
                return True  # caller rescans
            elif choice == "0":
                print("Disconnecting...")
                return False
            else:
                print("Invalid choice.")
        except Exception as exc:
            print(f"Error sending command: {exc}")


# --------------------------------------------------------------------------- #
# Serve mode: hold one connection and apply commands from a file
# --------------------------------------------------------------------------- #
def read_command_lines() -> list[str]:
    try:
        text = COMMAND_PATH.read_text(encoding="utf-8")
    except OSError:
        return []
    return text.splitlines()


async def apply_command(light: Light, line: str) -> bool:
    """Returns False when the user asked to quit."""
    line = line.split("#", 1)[0].strip()
    if not line:
        return True

    parts = line.split()
    cmd = parts[0].lower()
    try:
        if cmd == "on":
            await light.on()
            print("  -> ON")
        elif cmd == "off":
            await light.off()
            print("  -> OFF")
        elif cmd == "color":
            rgb = parse_color(parts[1])
            await light.set_color(*rgb)
            print(f"  -> colour RGB{rgb}")
        elif cmd == "brightness":
            await light.set_brightness(int(parts[1]))
            print(f"  -> brightness {light.brightness}")
        elif cmd == "mode":
            mode = int(parts[1])
            speed = int(parts[2]) if len(parts) > 2 else 1
            await light.set_mode(mode, speed)
            print(f"  -> mode {mode} speed {speed}")
        elif cmd == "wait":
            seconds = float(parts[1])
            print(f"  .. waiting {seconds:g}s")
            await asyncio.sleep(seconds)
        elif cmd in ("quit", "exit", "stop"):
            return False
        else:
            print(f"  ?? unknown command: {line}")
    except Exception as exc:
        print(f"  !! {line}: {exc}")
    return True


async def serve(args) -> int:
    """Keep a session open and apply lines appended to bojia_commands.txt."""
    if not COMMAND_PATH.exists():
        COMMAND_PATH.write_text(
            "# one command per line: on | off | color ff0000 | brightness 128 | mode 3 5 | quit\n",
            encoding="utf-8",
        )

    processed = 0
    print(f"Serving. Commands file: {COMMAND_PATH}")

    while True:
        chosen = await resolve_device(args)
        if not chosen:
            print("Light not visible; retrying in 10s ...")
            await asyncio.sleep(10)
            continue

        light = Light(chosen["address"], chosen["name"], chosen.get("device"))
        try:
            await light.connect()
        except Exception as exc:
            print(f"connect failed: {exc}; retrying in 10s")
            await asyncio.sleep(10)
            continue

        if not args.no_save:
            save_config(light.address, light.name)

        print("Session open. Append commands to the file to control it.")
        try:
            while light.client and light.client.is_connected:
                lines = read_command_lines()
                if len(lines) < processed:  # file rewritten
                    processed = 0
                for line in lines[processed:]:
                    if not await apply_command(light, line):
                        print("quit requested; closing session")
                        await light.disconnect()
                        return 0
                processed = len(lines)
                await asyncio.sleep(0.4)
            print("Link dropped; reconnecting ...")
        except Exception as exc:
            print(f"link error: {exc}")
        finally:
            await light.disconnect()
        await asyncio.sleep(3)


# --------------------------------------------------------------------------- #
# Reactive music mode
# --------------------------------------------------------------------------- #
async def reactive_mode(sensitivity: float = 1.0, use_mic: bool = False) -> None:
    """Capture audio and drive the light reactively. Runs until bojia_stop.txt appears."""
    try:
        import numpy as np
        import soundcard as sc
    except ImportError as exc:
        print(f"Missing dependency for reactive mode: {exc}")
        print("Install with: py -m pip install numpy soundcard")
        return

    stop_file = CONFIG_PATH.with_name("bojia_stop.txt")
    # Clear any stale stop signal.
    try:
        stop_file.unlink()
    except FileNotFoundError:
        pass

    # Load channel order from config.
    global CHANNEL_ORDER
    if load_config().get("grb"):
        CHANNEL_ORDER = "grb"
    if use_mic:
        mic = sc.default_microphone()
    else:
        spk = sc.default_speaker()
        mic = sc.get_microphone(spk.name, include_loopback=True)

    sr = 44100
    chunk = 2048
    print(f"Reactive mode: source = {mic.name}, sr={sr}, chunk={chunk}")

    # Connect to the light.
    cfg = load_config()
    addr = cfg.get("address")
    if not addr:
        print("No saved device. Run --on first.")
        return

    async def connect_light():
        light = Light(addr, cfg.get("name") or "BJ_LED_M", None)
        await light.connect()
        return light

    light = await connect_light()
    print("Connected to light.")

    # Smoothing state.
    bass_smooth = 0.0
    mid_smooth = 0.0
    treb_smooth = 0.0
    alpha = 0.3  # smoothing factor

    # Frequency band edges (Hz).
    bass_lo, bass_hi = 20, 250
    mid_lo, mid_hi = 250, 2000
    treb_lo, treb_hi = 2000, 8000

    freqs = np.fft.rfftfreq(chunk, d=1.0 / sr)

    bass_mask = (freqs >= bass_lo) & (freqs < bass_hi)
    mid_mask = (freqs >= mid_lo) & (freqs < mid_hi)
    treb_mask = (freqs >= treb_lo) & (freqs < treb_hi)

    frame_count = 0
    with mic.recorder(samplerate=sr) as rec:
        while not stop_file.exists():
            data = rec.record(numframes=chunk)
            if data.ndim > 1:
                data = data.mean(axis=1)  # mono

            # FFT.
            spectrum = np.abs(np.fft.rfft(data))
            # Normalize by chunk size.
            spectrum = spectrum / chunk

            bass_e = float(spectrum[bass_mask].sum()) if bass_mask.any() else 0.0
            mid_e = float(spectrum[mid_mask].sum()) if mid_mask.any() else 0.0
            treb_e = float(spectrum[treb_mask].sum()) if treb_mask.any() else 0.0

            # Apply sensitivity.
            bass_e *= sensitivity
            mid_e *= sensitivity
            treb_e *= sensitivity

            # Smooth.
            bass_smooth = alpha * bass_e + (1 - alpha) * bass_smooth
            mid_smooth = alpha * mid_e + (1 - alpha) * mid_smooth
            treb_smooth = alpha * treb_e + (1 - alpha) * treb_smooth

            # Scale to 0-255. Use a gain factor; tune as needed.
            gain = 4000.0
            r = min(255, int(bass_smooth * gain))
            g = min(255, int(mid_smooth * gain))
            b = min(255, int(treb_smooth * gain))
            # Keep a minimum brightness when there's any sound so it's visible.
            total = bass_smooth + mid_smooth + treb_smooth
            if total > 0.0005:
                floor = 30
                r = max(r, floor if bass_smooth > 0.0002 else 0)
                g = max(g, floor if mid_smooth > 0.0002 else 0)
                b = max(b, floor if treb_smooth > 0.0002 else 0)

            # Apply channel order (strip is GRB).
            if CHANNEL_ORDER == "grb":
                r, g = g, r

            # Send color (fire and forget, don't await to keep framerate).
            try:
                await light.set_color(r, g, b)
            except Exception as exc:
                print(f"send error: {exc}")
                break

            frame_count += 1
            if frame_count % 50 == 0:
                print(f"frame {frame_count}: RGB({r},{g},{b})")

    print("Reactive mode stopping...")
    try:
        stop_file.unlink()
    except FileNotFoundError:
        pass
    try:
        await light.off()
    except Exception:
        pass
    try:
        await light.disconnect()
    except Exception:
        pass
    print("Reactive mode stopped.")
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Control Bojia / MohuanLED Bluetooth lights.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--scan", action="store_true", help="list nearby devices and exit")
    parser.add_argument("--device", help="Bluetooth address (skips scanning)")
    parser.add_argument("--name", help="only consider devices whose name contains TEXT")
    parser.add_argument("--index", type=int, help="pick device by scan-list number")
    parser.add_argument("--timeout", type=float, default=8.0, help="scan seconds (default 8)")
    parser.add_argument(
        "--wait",
        type=float,
        default=0.0,
        help="keep scanning up to N seconds until the light advertises",
    )
    parser.add_argument("--on", action="store_true", help="turn the light on")
    parser.add_argument("--off", action="store_true", help="turn the light off")
    parser.add_argument("--color", help="set colour: RRGGBB, #RRGGBB or R,G,B")
    parser.add_argument("--brightness", type=int, help="brightness 0-255")
    parser.add_argument("--mode", type=int, help="effect mode 0-21")
    parser.add_argument("--speed", type=int, default=1, help="effect speed 1-10 (default 1)")
    parser.add_argument("--no-save", action="store_true", help="do not remember the device")
    parser.add_argument(
        "--grb",
        action="store_true",
        help="strip uses green/red/blue channel order (swap R and G)",
    )
    parser.add_argument("--reactive", action="store_true", help="music-reactive mode")
    parser.add_argument("--reactive-mic", action="store_true", help="use microphone instead of system audio")
    parser.add_argument(
        "--reactive-sensitivity",
        type=float,
        default=1.0,
        help="reactive mode sensitivity (default 1.0)",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help=f"hold one session and apply commands from {COMMAND_PATH.name}",
    )
    return parser


async def run(args) -> int:
    global CHANNEL_ORDER
    if getattr(args, "grb", False):
        CHANNEL_ORDER = "grb"
    elif load_config().get("grb"):
        CHANNEL_ORDER = "grb"

    if args.reactive:
        await reactive_mode(
            sensitivity=args.reactive_sensitivity,
            use_mic=args.reactive_mic,
        )
        return 0

    if args.serve:
        return await serve(args)

    has_action = any(
        (args.on, args.off, args.color, args.brightness is not None, args.mode is not None)
    )

    while True:
        chosen = await resolve_device(args)
        if not chosen:
            return 1

        try:
            async with Light(
                chosen["address"], chosen["name"], chosen.get("device")
            ) as light:
                if not args.no_save:
                    save_config(light.address, light.name)

                if has_action:
                    if args.on:
                        await light.on()
                        print("-> Lights ON")
                    if args.off:
                        await light.off()
                        print("-> Lights OFF")
                    if args.brightness is not None:
                        await light.set_brightness(args.brightness)
                        print(f"-> Brightness {args.brightness}")
                    if args.color:
                        rgb = parse_color(args.color)
                        await light.set_color(*rgb)
                        print(f"-> Colour RGB{rgb}")
                    if args.mode is not None:
                        await light.set_mode(args.mode, args.speed)
                        print(f"-> Mode {args.mode}, speed {args.speed}")
                    return 0

                if await interactive(light):
                    args.device = None
                    args.index = None
                    args.name = None
                    continue
                return 0
        except Exception as exc:
            print(f"Connection error: {exc}")
            return 1


def main() -> None:
    args = build_parser().parse_args()
    try:
        sys.exit(asyncio.run(run(args)))
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(130)


if __name__ == "__main__":
    main()
