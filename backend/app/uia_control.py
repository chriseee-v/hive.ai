"""Read and invoke controls through Windows UI Automation.

This is intentionally a narrow, allow-listed bridge.  It never accepts a
PowerShell command from a request; callers may only inspect a window and
invoke/set-value on a named control returned by this module.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
from typing import Any

from .errors import WorkerError


def _require_windows() -> None:
    if os.name != "nt":
        raise WorkerError("UI Automation is available only on Windows")


def _valid_handle(value: int | str) -> int:
    try:
        handle = int(value)
    except (TypeError, ValueError) as exc:
        raise WorkerError("A valid window handle is required") from exc
    if handle <= 0:
        raise WorkerError("A valid window handle is required")
    return handle


def _run(script: str, timeout: float = 12.0) -> Any:
    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise WorkerError("PowerShell is required for Windows UI Automation") from exc
    except subprocess.TimeoutExpired as exc:
        raise WorkerError("Windows UI Automation timed out") from exc
    output = (proc.stdout or "").strip()
    if proc.returncode != 0:
        detail = (proc.stderr or output or "UI Automation failed").strip()
        raise WorkerError(detail[-800:])
    if not output:
        return []
    try:
        return json.loads(output)
    except json.JSONDecodeError as exc:
        raise WorkerError("Windows UI Automation returned invalid JSON") from exc


def list_controls(handle: int | str) -> list[dict[str, Any]]:
    _require_windows()
    hwnd = _valid_handle(handle)
    # The handle is validated as an integer before interpolation.  The script
    # is fixed and does not contain a user-provided command or expression.
    script = f'''$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]{hwnd})
if (-not $root) {{ throw 'Window not found' }}
$items = @()
$all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$limit = [Math]::Min($all.Count, 250)
for ($i = 0; $i -lt $limit; $i++) {{
  $e = $all.Item($i)
  try {{
    $r = $e.Current.BoundingRectangle
    $items += [pscustomobject]@{{
      index = $i
      name = [string]$e.Current.Name
      automation_id = [string]$e.Current.AutomationId
      control_type = [string]$e.Current.ControlType.ProgrammaticName
      enabled = [bool]$e.Current.IsEnabled
      offscreen = [bool]$e.Current.IsOffscreen
      rect = [pscustomobject]@{{ left = [int]$r.Left; top = [int]$r.Top; width = [int]$r.Width; height = [int]$r.Height }}
    }}
  }} catch {{}}
}}
@($items) | ConvertTo-Json -Depth 5 -Compress'''
    result = _run(script)
    if isinstance(result, dict):
        return [result]
    return result if isinstance(result, list) else []


def invoke_control(handle: int | str, *, name: str = "", automation_id: str = "", value: str | None = None) -> dict[str, Any]:
    _require_windows()
    hwnd = _valid_handle(handle)
    safe_name = json.dumps(name[:200])
    safe_id = json.dumps(automation_id[:200])
    safe_value = json.dumps(value[:2000]) if value is not None else "$null"
    script = f'''$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]{hwnd})
if (-not $root) {{ throw 'Window not found' }}
$all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$target = $null
foreach ($e in $all) {{
  if ('{safe_id}' -ne '""' -and $e.Current.AutomationId -eq {safe_id}) {{ $target = $e; break }}
  if ('{safe_name}' -ne '""' -and $e.Current.Name -eq {safe_name}) {{ $target = $e; break }}
}}
if (-not $target) {{ throw 'Control was not found' }}
if (-not $target.Current.IsEnabled) {{ throw 'Control is disabled' }}
if ({'$true' if value is not None else '$false'}) {{
  $pattern = $null
  if ($target.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) {{ $pattern.SetValue({safe_value}); [pscustomobject]@{{ ok = $true; action = 'set_value'; name = $target.Current.Name }} | ConvertTo-Json -Compress; exit 0 }}
  throw 'Control does not support text/value input'
}}
$pattern = $null
if ($target.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pattern)) {{ $pattern.Invoke(); [pscustomobject]@{{ ok = $true; action = 'invoke'; name = $target.Current.Name }} | ConvertTo-Json -Compress; exit 0 }}
throw 'Control does not support invocation' '''
    result = _run(script)
    return result if isinstance(result, dict) else {"ok": True, "result": result}


async def controls(handle: int | str) -> list[dict[str, Any]]:
    return await asyncio.to_thread(list_controls, handle)


async def invoke(handle: int | str, *, name: str = "", automation_id: str = "", value: str | None = None) -> dict[str, Any]:
    return await asyncio.to_thread(invoke_control, handle, name=name, automation_id=automation_id, value=value)
