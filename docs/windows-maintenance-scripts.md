# Windows maintenance and setup scripts

Non-interactive equivalents of the IT-maintenance toolkit at
[TecPlayBR/WindowsAutomationTool](https://github.com/TecPlayBR/WindowsAutomationTool),
plus how the desktop agent is allowed to use them.

Local clone (gitignored, not vendored into this repo):

```
C:\projects\hivedeck.ai\tools\WindowsAutomationTool
```

**License:** free for non-commercial use, no resale, attribution to Bryan Paim Garcia / Tecplay
required. Win11Debloat is MIT. Because of that the clone stays in `tools/` (gitignored) and is
called by path - it is never copied into project source.

---

## Why the `.bat` cannot be driven directly

`WindowsAutomation.bat` is an **interactive menu** that auto-elevates via UAC and waits on
`Read-Host`. `shell_tool` is non-interactive, so the menu would hang until the task timeout.

The part worth reusing is the commands underneath it. Call those directly.

---

## Callable as-is (read-only, no prompts)

These two are safe and already verified on this machine:

| What | Command | Time |
| --- | --- | --- |
| Machine inventory (serial, model, BIOS, CPU, RAM, Windows edition, activation, Office) | `powershell -NoProfile -ExecutionPolicy Bypass -File tools\WindowsAutomationTool\Scripts\Core\MachineInfo.ps1` | ~5 s |
| Health panel + ticket report | `powershell -NoProfile -ExecutionPolicy Bypass -File tools\WindowsAutomationTool\Scripts\HealthCheck\Health.ps1` | ~14 s |

`MachineInfo.ps1` prints `KEY=VALUE` lines and needs no admin. `Health.ps1` writes
`tools\WindowsAutomationTool\Logs\Health\<HOST>_<date>.txt`, which is the file to attach to a ticket.

Everything else in `Scripts\` either prompts for a choice or deletes things. Use the commands below
instead.

---

## The 17 maintenance modules, as non-interactive commands

Most of these need an elevated shell. `shell_tool` is **not** elevated - if a command fails with
access denied, say so rather than pretending it ran.

### Diagnostics

```powershell
# Hardware / drivers / problem devices
Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer, Model, TotalPhysicalMemory
Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, MaxClockSpeed
Get-PnpDevice | Where-Object Status -ne 'OK' | Select-Object Status, Class, FriendlyName

# BSOD / unexpected shutdowns
Get-WinEvent -FilterHashtable @{LogName='System'; Id=41,1001; StartTime=(Get-Date).AddDays(-7)} |
  Select-Object TimeCreated, Id, ProviderName | Format-Table -AutoSize
```

### Disk

```powershell
Get-Volume | Where-Object DriveLetter | Select-Object DriveLetter, FileSystemLabel,
  @{n='FreeGB';e={[math]::Round($_.SizeRemaining/1GB,1)}}, @{n='SizeGB';e={[math]::Round($_.Size/1GB,1)}}
Get-PhysicalDisk | Select-Object FriendlyName, MediaType, HealthStatus, OperationalStatus
Get-PhysicalDisk | Get-StorageReliabilityCounter | Select-Object DeviceId, Wear, Temperature, ReadErrorsTotal

# TRIM / optimize (SSD-aware, safe)
Optimize-Volume -DriveLetter C -ReTrim -Verbose

# Top space consumers
Get-ChildItem "$env:USERPROFILE" -Directory -Force -ErrorAction SilentlyContinue |
  ForEach-Object { [pscustomobject]@{ Folder = $_.Name
    GB = [math]::Round((Get-ChildItem $_.FullName -Recurse -File -Force -ErrorAction SilentlyContinue |
      Measure-Object Length -Sum).Sum / 1GB, 2) } } | Sort-Object GB -Descending | Select-Object -First 10
```

### Event log

```powershell
Get-WinEvent -FilterHashtable @{LogName='System','Application'; Level=1,2;
  StartTime=(Get-Date).AddHours(-24)} | Select-Object -First 30 TimeCreated, LevelDisplayName,
  ProviderName, Id, @{n='Msg';e={$_.Message -replace '\s+',' '}} | Format-Table -Wrap

# Export for a ticket
wevtutil epl System "$env:USERPROFILE\Desktop\System.evtx"
```

### Services

```powershell
Get-Service | Where-Object Status -ne 'Running' | Select-Object Status, StartType, Name, DisplayName
Get-Service <name> | Format-List *
Restart-Service <name> -Force
Set-Service <name> -StartupType Manual
```

### Network

```powershell
Get-NetIPConfiguration | Select-Object InterfaceAlias, IPv4Address, IPv4DefaultGateway, DNSServer
Test-NetConnection 8.8.8.8 -InformationLevel Detailed
tracert -d 8.8.8.8
Get-NetTCPConnection -State Established | Select-Object LocalPort, RemoteAddress, RemotePort, OwningProcess
Invoke-WebRequest -Uri https://example.com -Method Head -UseBasicParsing | Select-Object StatusCode
netsh wlan show profiles
```

Reading saved Wi-Fi passwords is a credential dump. Only do it when the user explicitly asks for
their own network, and never paste the result into a third-party service.

### Printers

```powershell
Get-Printer | Select-Object Name, DriverName, PortName, PrinterStatus
Get-PrintJob -PrinterName '<name>'
Restart-Service spooler -Force
Remove-PrintJob -PrinterName '<name>' -Id <id>
Add-PrinterPort -Name 'IP_10.0.0.50' -PrinterHostAddress '10.0.0.50'
Add-Printer -Name '<name>' -DriverName '<driver>' -PortName 'IP_10.0.0.50'
```

### Repair (elevated)

```powershell
sfc /scannow
DISM /Online /Cleanup-Image /RestoreHealth
chkdsk C: /scan
DISM /Online /Cleanup-Image /StartComponentCleanup
# Windows Update reset
net stop wuauserv; net stop bits
Remove-Item "$env:SystemRoot\SoftwareDistribution\Download\*" -Recurse -Force -ErrorAction SilentlyContinue
net start bits; net start wuauserv
```

These take 5-30 minutes. Raise the task timeout before starting one, or run it as a separate task.

### Security

```powershell
Get-MpComputerStatus | Select-Object AntivirusEnabled, RealTimeProtectionEnabled, AntivirusSignatureLastUpdated
Start-MpScan -ScanType QuickScan
Get-NetFirewallProfile | Select-Object Name, Enabled
Get-BitLockerVolume | Select-Object MountPoint, VolumeStatus, ProtectionStatus
Get-LocalGroupMember -Group Administrators
```

### Users (elevated)

```powershell
New-LocalUser -Name '<user>' -Password (Read-Host -AsSecureString 'Password')
Add-LocalGroupMember -Group Administrators -Member '<user>'
Set-LocalUser -Name '<user>' -PasswordNeverExpires $true
Disable-LocalUser -Name '<user>'
```

`Read-Host` blocks a non-interactive shell. Ask the user for the account details, or use
`Set-LocalUser` to change an existing password instead of creating one.

### Backup

```powershell
robocopy "$env:USERPROFILE" "D:\Backup\$env:USERNAME" /E /R:1 /W:1 /XJ /XD `
  "$env:USERPROFILE\AppData\Local\Temp" "$env:USERPROFILE\.cache"
```

`/E` mirrors, so point it at a destination that is meant to be overwritten.

### Cache cleaners (destructive - needs approval)

```powershell
Remove-Item "$env:LOCALAPPDATA\Temp\*" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item "$env:LOCALAPPDATA\Microsoft\Teams\Cache\*" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item "$env:LOCALAPPDATA\Microsoft\Edge\User Data\Default\Cache\*" -Recurse -Force -ErrorAction SilentlyContinue
```

Never point a `-Recurse -Force` at a path the user did not name.

### Battery report (laptops)

```powershell
powercfg /batteryreport /output "$env:USERPROFILE\Desktop\battery-report.html"
Start-Process "$env:USERPROFILE\Desktop\battery-report.html"
```

### Quick service reset (elevated)

```powershell
Restart-Service spooler -Force
Restart-Service wuauserv -Force; Restart-Service bits -Force
Restart-Service WSearch -Force
Restart-Service Themes -Force
Restart-Service Audiosrv -Force
netsh winsock reset
```

`netsh winsock reset` needs a reboot to take effect - say so instead of claiming it is fixed.

### Common shortcuts

```powershell
Start-Process devmgmt.msc        # Device Manager
Start-Process gpedit.msc         # Group Policy editor (Pro/Enterprise)
Start-Process msinfo32
Start-Process control            # Control Panel
Start-Process "$env:SystemRoot\System32\drivers\etc"   # hosts file folder
```

### Debloat, sector installs, deep uninstall

These three are the only parts of the toolkit that are genuinely interactive *and* destructive:

| Module | Why it is not agent-drivable | Use instead |
| --- | --- | --- |
| `Scripts\Debloat\Debloat.cmd` | Applies Win11Debloat with a confirm prompt | nothing - ask the user to run it |
| `Scripts\Setores\Setores.ps1` | Menu of sector profiles | `winget install` per app |
| `Scripts\Uninstall\Deep-Uninstall.ps1` | Prints findings and waits for the word `REMOVER` | `winget uninstall --id <ID> -e --silent` |

If a user explicitly asks for a debloat or a deep uninstall, tell them it is interactive, give them
the exact command to run themselves, and do not attempt it inside a task.

---

## Apps via winget

```powershell
winget upgrade                                       # what has updates
winget upgrade --all --silent --accept-package-agreements --accept-source-agreements
winget install --id Mozilla.Firefox -e --silent --accept-package-agreements --accept-source-agreements
winget uninstall --id Mozilla.Firefox -e --silent
winget list --name Firefox                           # confirm installed
```

The curated catalog is data, not code - it is safe to read:

```powershell
$catalog = Get-Content tools\WindowsAutomationTool\Scripts\Catalog\catalog.json -Raw | ConvertFrom-Json
$catalog.PSObject.Properties | Select-Object -First 5 Name
```

`winget` returns exit codes that matter: `0` installed/already present, `-1978335189`
(`0x8A15002B`) no applicable update, `-1978335135` package not found. Check
`$LASTEXITCODE` before reporting success.

---

## Rules for the desktop agent

1. **Read-only first.** `MachineInfo.ps1` and `Health.ps1` are safe to run unasked; they are also the
   fastest way to answer "is my machine healthy".
2. **One command, then verify.** A health or list command is not a fix. Read the output and act on
   the part that is actually broken.
3. **Elevation is not available.** `shell_tool` is not admin. If `sfc`, `DISM`, `Restart-Service`, or
   `Set-Service` fails with access denied, report that the user must run it in an elevated terminal.
4. **Long commands are separate tasks.** `sfc /scannow` and `DISM ... /RestoreHealth` exceed a normal
   task window. Warn the user and raise `COMMAND_CENTRE_WINDOWS_USE_TASK_TIMEOUT`.
5. **Destructive = explicit request.** Cache cleaning, uninstall, and the Windows Update download
   purge need the user to have asked for them by name. Approval policy already covers broad deletion.
6. **Report what the machine shows.** Quote the relevant output lines. "Ran the command" is not a
   result.
