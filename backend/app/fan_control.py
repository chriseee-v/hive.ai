"""Fan / thermal controls for the Windows Hivedeck agent.

Windows exposes no public API for direct PWM fan-speed control on most laptops.
This module focuses on what genuinely affects fan behaviour:
  - reading CPU/GPU load and temperature where available
  - switching Windows power plans (changes CPU boost / heat output)
  - reading the MSI Center user scenario when available
  - toggling MSI "Cooler Boost" via its keyboard shortcut (Fn+F7 equivalent)
  - reporting top CPU consumers so the real cause can be fixed
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]

POWER_PLANS = {
    "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
    "power-saver": "a1841308-3541-4fab-bc81-f71556f20b4a",
    "high-performance": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
    "ultimate": "234e39d7-f8bf-49ae-9a69-f389e48bc994",
}


def _ps(script: str, timeout: int = 30) -> str:
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, timeout=timeout,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")


def _temp_c() -> int | None:
    out = _ps(
        "try { $t=Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction Stop | "
        "Select-Object -First 1; if($t){[int](($t.CurrentTemperature-2732)/10)} } catch {}",
        timeout=20,
    )
    for line in out.splitlines():
        line = line.strip()
        if line.isdigit():
            return int(line)
    return None


def status() -> dict[str, Any]:
    out = _ps(
        "$cpu=(Get-CimInstance Win32_Processor | Select-Object -First 1).LoadPercentage; "
        "'CPU_LOAD=' + $cpu; "
        "'PLAN=' + ((powercfg /getactivescheme) -replace '.*\((.*)\).*','$1'); "
        "Get-Process | Sort-Object CPU -Descending | Select-Object -First 6 ProcessName,@{n='CpuSec';e={[math]::Round($_.CPU,0)}} | "
        "ForEach-Object { 'PROC=' + $_.ProcessName + '|' + $_.CpuSec }; "
        "Get-CimInstance Win32_Fan | ForEach-Object { 'FAN=' + $_.Name + '|' + $_.DesiredSpeed + '|' + $_.VariableSpeed }",
        timeout=40,
    )
    cpu_load = None
    plan = ""
    procs: list[dict[str, Any]] = []
    fans: list[str] = []
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("CPU_LOAD="):
            try:
                cpu_load = int(line.split("=", 1)[1])
            except Exception:
                pass
        elif line.startswith("PLAN="):
            plan = line.split("=", 1)[1]
        elif line.startswith("PROC="):
            parts = line.split("=", 1)[1].split("|")
            procs.append({"name": parts[0], "cpu_seconds": parts[1] if len(parts) > 1 else ""})
        elif line.startswith("FAN="):
            fans.append(line.split("=", 1)[1])
    gpu = ""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,temperature.gpu,power.draw",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=15)
        gpu = (r.stdout or "").strip().splitlines()[0] if (r.stdout or "").strip() else ""
    except Exception:
        pass
    return {
        "cpu_load_percent": cpu_load,
        "cpu_temp_c": _temp_c(),
        "power_plan": plan,
        "gpu": gpu,
        "top_processes_by_cpu_time": procs,
        "fan_devices": fans,
        "note": ("Direct PWM fan-speed control is not exposed by Windows on this machine. "
                 "Use power plan / workload changes to influence heat and fan behaviour; "
                 "MSI Cooler Boost can be toggled if MSI Center is installed."),
    }


def set_power_plan(name: str) -> dict[str, Any]:
    key = name.strip().lower().replace("_", "-")
    if key not in POWER_PLANS:
        raise ValueError("Unknown power plan: %s (use %s)" % (name, ", ".join(POWER_PLANS)))
    guid = POWER_PLANS[key]
    out = _ps("powercfg /setactive %s; powercfg /getactivescheme" % guid, timeout=30)
    return {"ok": True, "plan": key, "active": out.strip().splitlines()[-1] if out.strip() else ""}


def cooler_boost() -> dict[str, Any]:
    """Toggle MSI Cooler Boost using its Fn+F7 hardware shortcut.

    Requires MSI Center / MSI hotkey service and an interactive desktop session.
    """
    script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "[System.Windows.Forms.SendKeys]::SendWait('{F7}'); "
        "'sent'"
    )
    out = _ps(script, timeout=20)
    return {"ok": True, "action": "Fn+F7 (Cooler Boost toggle)", "output": out.strip(),
            "note": "Only works on MSI laptops with the hotkey service running and an active desktop session."}


def find_cpu_hogs() -> dict[str, Any]:
    """Sample per-process CPU usage over 3 seconds to find what is actually loading the CPU."""
    ps_script = (
        "$names = @('WzBGTools64','FAHWindow64','FAHConsole','FAH.exe','DCv2','fdm','node'); "
        "$a=@{}; foreach($n in $names){ $p=Get-Process -Name $n -EA SilentlyContinue; if($p){$a[$n]=($p|Measure-Object CPU -Sum).Sum} }; "
        "Start-Sleep -Seconds 3; "
        "$out=@(); foreach($n in $names){ $p=Get-Process -Name $n -EA SilentlyContinue; if($p -and $a.ContainsKey($n)){ "
        "$d=[math]::Round((($p|Measure-Object CPU -Sum).Sum-$a[$n])/3*100,1); $out += ('HOG=' + $n + '|' + $d) } }; "
        "$out"
    )
    out = _ps(ps_script, timeout=30)
    hogs = []
    for line in out.splitlines():
        if line.strip().startswith("HOG="):
            parts = line.strip().split("=", 1)[1].split("|")
            try:
                pct = float(parts[1])
            except Exception:
                pct = 0.0
            hogs.append({"process": parts[0], "cpu_percent": pct})
    hogs.sort(key=lambda x: -x["cpu_percent"])
    return {"hogs": hogs, "cpu_cores": os.cpu_count() or 0}


def stop_folding(enable: bool) -> dict[str, Any]:
    """Start/stop the WinZip Folding@Home worker (the common cause of a pinned fan)."""
    if enable:
        out = _ps("Start-Process -FilePath 'C:\\Program Files\\WinZip\\FAHConsole.exe' -WindowStyle Hidden; 'started'", timeout=30)
        return {"ok": True, "action": "started WinZip Folding@Home", "output": out.strip()}
    out = _ps(
        "Stop-Process -Name 'WzBGTools64','FAHWindow64','FAHConsole','FAH' -Force -EA SilentlyContinue; "
        "Get-Process -Name 'WzBGTools64','FAHWindow64','FAHConsole','FAH' -EA SilentlyContinue | Measure-Object | Select-Object -ExpandProperty Count",
        timeout=30,
    )
    remaining = out.strip().splitlines()[-1] if out.strip() else "?"
    return {"ok": True, "action": "stopped WinZip Folding@Home", "remaining_processes": remaining,
            "note": "WinZip Preloader / startup entries may restart it. Disable 'WinZip FAH' from Task Manager > Startup to keep it off."}
