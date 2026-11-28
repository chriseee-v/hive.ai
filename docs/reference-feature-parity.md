# Reference feature parity

> Status note: this matrix predates the port work tracked in
> [reference-port-status.md](reference-port-status.md). Where the two disagree,
> that document and the code are authoritative.

This project uses `reference/admin-dashboard-share` as the product reference. The
reference is macOS-first; the Windows computer remains the execution host and an
iPad or other device is only a browser client.

## Runtime shape

```text
iPad / browser
  -> LAN or Tailscale HTTPS
  -> Command Centre frontend
  -> Command Centre backend on Windows
  -> Windows agents, collectors, OpenClaw, Ollama, Docker and desktop bridge
```

The frontend must display real backend state. Empty, unavailable, or unconfigured
features must say so rather than render sample agents, containers, machines, or
activity.

## Feature matrix

| Reference capability | Windows implementation | Current state |
| --- | --- | --- |
| Command Centre shell | React dashboard with responsive iPad layout | Implemented; LAN/Tailscale browser client with fixed Windows-host ports |
| Agent pool and live sessions | Ollama, OpenClaw, CLIProxyAPI and future remote workers | Implemented through live agents/task APIs; no seeded frontend state |
| Chat/Aide | Existing chat panel, Supabase persistence and task WebSocket | Implemented with anonymous Supabase sessions and persisted threads |
| Window wall | Win32 window enumeration now; UI Automation for richer controls | Implemented for real titled top-level windows |
| Window actions | Win32 focus/minimize/restore/close; UI Automation for richer controls | Implemented with explicit close confirmation |
| Browser tabs | Chrome/Edge DevTools Protocol | Existing for debug-enabled browsers |
| Projects and panes | VS Code state plus agent session registry | Implemented Windows equivalent: live browser CDP tabs, detected VS Code workspace folders, and active Command Centre task panes |
| Interactive remote desktop | Windows VNC/RDP/WebRTC bridge behind a short-lived ticket | JPEG preview plus authenticated virtual input endpoint; browser bridge pending |
| Screen preview | `mss` JPEG frames over WebSocket | Existing |
| Hardware telemetry | `psutil`, WMI/LibreHardwareMonitor adapter | CPU/memory/disk plus real NVIDIA GPU metrics when `nvidia-smi` is installed; unavailable sensors are explicit |
| Docker | Local Docker daemon API/CLI | Existing real status/actions |
| Servers/machines | Signed remote worker heartbeat and telemetry API | Local machine only |
| Realtime feed | Backend event hub over SSE/WebSocket | Implemented: task WebSocket, authenticated global SSE, and persisted audit viewer |
| Work/projects/hours | Windows-host SQLite records exposed through backend APIs | Implemented: projects, persistent timers, and entries |
| Review inbox | Supabase storage/database with attachment previews | Task approval inbox exists; attachment review pending |
| Blueprints | Port reference schema/linter and Canvas viewer | Implemented: validated local JSON store, editor, and live SVG graph preview |
| Alarms/timers | Windows Task Scheduler/notifications plus persistence | Partial through desktop agent |
| Notifications | Backend event feed and browser notifications | Partial toast UI |
| Music | Windows media session adapter | Not implemented; no Windows media-session SDK is installed on this host |
| VPN/device presence | Tailscale/WireGuard status and heartbeats | Implemented: real Tailscale/WireGuard detection and peer status; remote heartbeat workers pending |
| Audit trail | Append-only Supabase/backend audit records | Implemented: authenticated persistent local SQLite audit feed |
| Device pairing | One-time device tickets and revocation | Six-digit host-approved pairing with 30-day browser token plus Windows-host revoke command |
| Background collectors | Windows services/background workers | Launcher exists; collectors pending |

## macOS-only reference parts

These are not copied directly:

- Swift CC Helper and macOS Accessibility APIs -> Windows UI Automation service.
- Apple Screen Sharing -> Windows VNC/RDP/WebRTC bridge.
- Mission Control/Spaces -> Windows virtual desktops API where available.
- SMC/fanctl -> LibreHardwareMonitor or HWiNFO telemetry.
- AppleScript browser inspection -> Chrome/Edge CDP.
- launchd jobs -> Windows services or supervised background processes.
- macOS Keychain/TCC permissions -> Windows service identity and explicit capability checks.

## Remote desktop contract

The remote screen page must report one of these real states:

- `preview`: JPEG preview is available, but input is disabled.
- `interactive`: an authenticated VNC/RDP/WebRTC bridge is connected.
- `unconfigured`: no Windows remote-desktop bridge has been configured.
- `offline`: the configured bridge cannot be reached.

The dashboard must never label a JPEG preview as interactive control.

