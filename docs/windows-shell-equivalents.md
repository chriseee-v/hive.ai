# Windows-Use tool → Windows shell equivalent

Every tool the Windows-Use desktop agent can call, the shell equivalent, and how it must be used.

The rule of thumb: **if a shell command can produce the same observable end state, use the shell
command.** It costs one agent step instead of five to eight, which keeps the request small enough
for the free provider tiers (Groq rejects anything over 8000 tokens/minute). Use the GUI tool only
when the target exists nowhere but on screen.

`shell_tool` runs PowerShell in the user's HOME directory and returns output plus an exit code.

Machine maintenance (disk, events, services, network, printers, repair, Defender, backups, winget,
the IT-toolkit scripts cloned in `tools/`) is covered separately in
[`windows-maintenance-scripts.md`](windows-maintenance-scripts.md).

---

## 1. `app_tool` — launch / switch / resize windows

| Mode | Shell equivalent |
| --- | --- |
| `launch` | `Start-Process 'notepad'` |
| `launch` (Store app) | `Start-Process 'shell:AppsFolder\Microsoft.WindowsCalculator_8wekyb3d8bbwe!App'` |
| `launch` (URL in default browser) | `Start-Process 'https://www.google.com/search?q=liverpool'` |
| `switch` | `(New-Object -ComObject WScript.Shell).AppActivate('Liverpool - Google Search - Personal - Microsoft Edge')` |
| `resize` | See the Win32 snippet below |

```powershell
# Bring a window forward by (partial) title
$shell = New-Object -ComObject WScript.Shell
$shell.AppActivate('Microsoft Edge') | Out-Null
```

```powershell
# Move + resize the foreground window (x, y, width, height)
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Win {
  [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr h, int x, int y, int w, int hh, bool r);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
}
"@
[Win]::MoveWindow([Win]::GetForegroundWindow(), 0, 0, 1280, 800, $true)
```

**Use when:** opening an app, opening a URL, raising a window you know the title of.
**Verify:** `Get-Process msedge | Select-Object Id, MainWindowTitle`
**Limits:** `AppActivate` matches on a title prefix; the window must not be minimised to a tray icon.

---

## 2. `type_tool` — type into a field

There is no dependable shell equivalent for arbitrary text entry into an arbitrary app. The closest
is `SendKeys`, which types into whatever window currently has focus:

```powershell
(New-Object -ComObject WScript.Shell).SendKeys('liverpool{ENTER}')
```

```powershell
# Safer: clipboard + paste, handles unicode and special characters
Set-Clipboard -Value 'liverpool'
(New-Object -ComObject WScript.Shell).SendKeys('^v')
```

**Use when:** you already put the right window in the foreground and only need keystrokes.
**Rules:**
- Activate the target window first; `SendKeys` has no target argument.
- `+ ^ % ~ ( ) { } [ ]` are control characters. Escape them by wrapping in braces, e.g. `{+}`.
- Unicode outside the current keyboard layout does not survive `SendKeys` — use the clipboard.
- If the text must land in a *specific* control, prefer the GUI `type_tool` (it targets the control
  via UI Automation and does not depend on focus).
**Verify:** read the field back with the GUI `scrape_tool`, or read the value with
`Get-Clipboard` after `^a ^c`.

---

## 3. `click_tool` — click at a point

```powershell
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Mouse {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, int e);
}
"@
[Mouse]::SetCursorPos(640, 360) | Out-Null
[Mouse]::mouse_event(0x0002, 0, 0, 0, 0)   # left down
[Mouse]::mouse_event(0x0004, 0, 0, 0, 0)   # left up
```

Flags: left down `0x0002`, left up `0x0004`, right down `0x0008`, right up `0x0010`.
Double click = two down/up pairs ~100 ms apart (`Start-Sleep -Milliseconds 100`).
Hover only = `SetCursorPos` with no events.

**Use when:** there is no UI Automation route and no shortcut. This is the last resort.
**Rules:** never guess coordinates — take them from a fresh Desktop State. After clicking something
that changes the screen, re-read the state before the next click.
**Verify:** the expected window/element is now visible or focused.

---

## 4. `shell_tool` — run a command

Equivalent to:

```powershell
powershell -NoProfile -NonInteractive -Command "<command>"
```

**Rules for how it must be used:**
- Non-interactive only. No `Read-Host`, no `Pause`, no commands that block for input.
- Quote every path that can contain spaces: `"C:\Users\thech\My File.txt"`.
- Prefer cmdlets over aliases in anything you keep: `Get-ChildItem`, not `ls`.
- Check the exit code: `if ($LASTEXITCODE -ne 0) { ... }` and surface the error instead of claiming success.
- Never run destructive or irreversible commands (`Remove-Item -Recurse`, `Stop-Computer`,
  `Format-Volume`) unless the user asked for exactly that.
- Keep it short. Each extra step and each long output costs tokens against the provider's per-minute cap.

---

## 5. `done_tool` — talk to the user

No shell equivalent. `done_tool(answer=...)` is the only way the agent can return anything to the
user, and it must be called exactly once per task, including for failures and plain questions.

Shell analogue when scripting standalone: `Write-Output "<summary>"`.

**Rules:** describe what the desktop now shows, not what you intended to do. If a step failed,
say so in the answer instead of reporting success.

---

## 6. `shortcut_tool` — keyboard shortcut

```powershell
$w = New-Object -ComObject WScript.Shell
$w.SendKeys('^c')
```

| Shortcut | SendKeys form |
| --- | --- |
| `ctrl+c` / `v` / `x` / `a` / `f` / `s` / `w` / `t` / `n` | `^c` `^v` `^x` `^a` `^f` `^s` `^w` `^t` `^n` |
| `ctrl+shift+n` | `^+n` |
| `alt+tab` | `%{TAB}` |
| `alt+f4` | `%{F4}` |
| `enter` / `escape` / `tab` / `backspace` | `{ENTER}` `{ESC}` `{TAB}` `{BACKSPACE}` |
| `win`, `win+d`, media keys | **not supported by SendKeys** — use `keybd_event` P/Invoke or the GUI tool |

```powershell
# For Win-key combinations
Add-Type @"
using System.Runtime.InteropServices;
public class Keys {
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, int extra);
}
"@
[Keys]::keybd_event(0x5B, 0, 0, 0)   # LWIN down
[Keys]::keybd_event(0x44, 0, 0, 0)   # 'D' down
[Keys]::keybd_event(0x44, 0, 2, 0)   # 'D' up
[Keys]::keybd_event(0x5B, 0, 2, 0)   # LWIN up
```

**Use when:** the operation is unambiguous (`^s` to save, `^l` to focus the address bar).
**Verify:** the visible result changed as expected.

---

## 7. `scroll_tool` — scroll a pane or page

```powershell
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Wheel {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, int e);
}
"@
[Wheel]::SetCursorPos(960, 500) | Out-Null
for ($i = 0; $i -lt 3; $i++) { [Wheel]::mouse_event(0x0800, 0, 0, [uint32]4294967176, 0) }  # 3 notches down
```

Positive delta scrolls up (`120`), negative scrolls down (`-120`, or `4294967176` unsigned).
One notch ≈ 3–5 lines.

```powershell
# Page-level alternative in a browser window
(New-Object -ComObject WScript.Shell).SendKeys('{PGDN}')
```

**Verify:** re-read the state / scroll percentage, or scrape the visible text.

---

## 8. `move_tool` — move cursor / drag

```powershell
# Hover
[Mouse]::SetCursorPos(800, 400) | Out-Null

# Drag from A to B (hold left button while moving)
[Mouse]::SetCursorPos(300, 300) | Out-Null
[Mouse]::mouse_event(0x0002, 0, 0, 0, 0)
foreach ($x in 320, 360, 400, 440) { [Mouse]::SetCursorPos($x, 300) | Out-Null; Start-Sleep -Milliseconds 60 }
[Mouse]::mouse_event(0x0004, 0, 0, 0, 0)
```

**Use when:** dragging sliders, selecting text ranges, moving files between windows.
**Rules:** move in several steps while dragging; a single jump often drops the drag.
**Verify:** the target moved / the text is highlighted.

---

## 9. `wait_tool` — pause

```powershell
Start-Sleep -Seconds 2
```

Better than blind sleeps:

```powershell
Wait-Process -Name msedge -Timeout 30 -ErrorAction SilentlyContinue
# or poll for the condition you actually need
$deadline = (Get-Date).AddSeconds(30)
while (-not (Test-Path 'C:\Users\thech\Downloads\report.pdf') -and (Get-Date) -lt $deadline) {
  Start-Sleep -Milliseconds 500
}
```

**Use when:** an app or page needs time. Prefer polling a condition; a fixed sleep either wastes
time or is too short.

---

## 10. `scrape_tool` — read the page

```powershell
# Static HTML (no JavaScript executed)
$html = (Invoke-WebRequest -UseBasicParsing 'https://example.com').Content
($html -replace '(?s)<script.*?</script>', '' -replace '(?s)<style.*?</style>', '' -replace '<[^>]+>', ' ') `
  -replace '\s+', ' ' | ForEach-Object { $_.Trim().Substring(0, [Math]::Min(4000, $_.Trim().Length)) }
```

```powershell
# Status / headers only
(Invoke-WebRequest -UseBasicParsing 'https://example.com' -Method Head).StatusCode
```

**Limits:** the shell sees the HTML the server returned, not what the browser rendered. For
JavaScript-heavy pages, or content behind a login, use the GUI `scrape_tool` (accessibility tree of
the live page) instead.
**Verify:** the text you expected is present before acting on it.

---

## 11. `desktop_tool` — virtual desktops

| Action | Shell equivalent |
| --- | --- |
| create | `Win+Ctrl+D` (keybd_event snippet above) |
| switch left / right | `Win+Ctrl+Left` / `Win+Ctrl+Right` |
| remove current | `Win+Ctrl+F4` |
| rename | no shell/API equivalent — GUI only |

There is no supported PowerShell or COM API for virtual desktop management on Windows 11. Use the
Win-key `keybd_event` snippet, or the GUI `desktop_tool` when you need names.

---

## Full-task recipes

One-liners that replace a multi-step GUI sequence:

| User request | Command |
| --- | --- |
| open browser and search for X | `Start-Process "https://www.google.com/search?q=liverpool"` |
| open an app | `Start-Process notepad` |
| open a folder | `explorer.exe "$HOME\Downloads"` |
| open a file with its default app | `Invoke-Item "C:\Users\thech\Desktop\notes.txt"` |
| create a folder / file | `New-Item -ItemType Directory -Force "$HOME\Desktop\Project"` |
| list running apps | `Get-Process | Where-Object { $_.MainWindowTitle } | Select-Object Name, MainWindowTitle` |
| take a screenshot | `Add-Type -AssemblyName System.Windows.Forms,System.Drawing; $b=[System.Windows.Forms.Screen]::PrimaryScreen.Bounds; $bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height; [System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($b.Location,[System.Drawing.Point]::Empty,$b.Size); $bmp.Save("$HOME\Desktop\shot.png")` |
| volume up/down/mute | `keybd_event` VK 0xAF / 0xAE / 0xAD |
| lock the PC | `rundll32.exe user32.dll,LockWorkStation` |
| sleep / shut down | `Stop-Computer -ComputerName localhost` (needs approval) |
| check the weather | `(Invoke-RestMethod 'https://wttr.in/Liverpool?format=j1').current_condition[0]` |
| set a timer | **not scriptable** — the Clock app has no CLI; use the GUI tools |

---

## Verification rule

Every shell action must be verified before the agent reports completion:

```powershell
Start-Process 'https://www.google.com/search?q=liverpool'
Start-Sleep -Seconds 2
Get-Process msedge | Select-Object -First 1 MainWindowTitle
```

Then state the observed result in `done_tool`. "I ran the command" is not a result.

## Safety rules

- No hidden destructive operations. Broad or irreversible deletion needs the user's explicit request.
- No `-Force` / `-Recurse` removals on paths that were not named by the user.
- Do not touch the project's own `.env`, `.venv`, logs, or git state unless asked.
- Never send the user's data to a third-party endpoint as a shortcut.
