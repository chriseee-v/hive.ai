package service

import (
	"fmt"
	"os"
	"path/filepath"

	"github.com/chriseee-v/hivedeck-installer/internal/config"
	"github.com/chriseee-v/hivedeck-installer/internal/exec"
	"github.com/chriseee-v/hivedeck-installer/internal/platform"
)

// Register sets up the Hivedeck services to start on boot.
func Register(cfg config.Config, installDir string) error {
	p := platform.Detect()
	repoDir := filepath.Join(installDir, "app")

	switch p.OS {
	case platform.Windows:
		return registerWindows(cfg, repoDir, installDir)
	case platform.Linux:
		return registerLinux(cfg, repoDir, installDir)
	case platform.MacOS:
		return registerMac(cfg, repoDir, installDir)
	default:
		return fmt.Errorf("unsupported OS: %s", p.OS)
	}
}

func registerWindows(cfg config.Config, repoDir, installDir string) error {
	fmt.Println("  Registering Windows services...")

	backendDir := filepath.Join(repoDir, "backend")
	python := filepath.Join(backendDir, ".venv", "Scripts", "python.exe")
	frontendDir := filepath.Join(repoDir, "frontend")
	node := "C:\\Program Files\\nodejs\\node.exe"
	if _, err := os.Stat(node); err != nil {
		// Try to find node
		if p, err := exec.LookPath("node"); err == nil {
			node = p
		}
	}

	// Backend watchdog task
	backendScript := filepath.Join(installDir, "backend-watchdog.ps1")
	createWatchdogScript(backendScript, "backend", cfg.BackendPort, python, backendDir)

	backendArgs := fmt.Sprintf("-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File \"%s\"", backendScript)
	createScheduledTask("Hivedeck Backend", "conhost.exe", "--headless powershell.exe "+backendArgs)

	// Frontend watchdog task
	frontendScript := filepath.Join(installDir, "frontend-watchdog.ps1")
	createWatchdogScript(frontendScript, "frontend", cfg.FrontendPort, node, frontendDir)

	frontendArgs := fmt.Sprintf("-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File \"%s\"", frontendScript)
	createScheduledTask("Hivedeck Frontend", "conhost.exe", "--headless powershell.exe "+frontendArgs)

	// Agent task
	agentPython := filepath.Join(backendDir, ".venv", "Scripts", "pythonw.exe")
	createScheduledTask("Hivedeck Agent", agentPython, "agent.py")

	fmt.Println("  Windows services registered.")
	return nil
}

func createWatchdogScript(path, kind string, port int, runtime, workDir string) {
	var content string
	if kind == "backend" {
		content = fmt.Sprintf(`# Hivedeck Backend Watchdog (auto-generated)
$ErrorActionPreference = 'Stop'
$port = %d
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { exit 0 }
$python = "%s"
if (-not (Test-Path -LiteralPath $python)) { exit 0 }
$logs = "%s\logs"
if (-not (Test-Path -LiteralPath $logs)) { New-Item -ItemType Directory -Path $logs -Force | Out-Null }
$env:COMMAND_CENTRE_PROJECT_ROOT = "%s"
$env:COMMAND_CENTRE_API_HOST = "0.0.0.0"
$env:COMMAND_CENTRE_API_PORT = "%d"
Start-Process -FilePath 'conhost.exe' -ArgumentList @('--headless', ('"' + $python + '"'), '-m', 'uvicorn', 'app.main:app', '--host', '0.0.0.0', '--port', '%d') -WorkingDirectory "%s" -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'backend.out.log') -RedirectStandardError (Join-Path $logs 'backend.err.log')
`, port, runtime, workDir, workDir, port, port, workDir)
	} else {
		content = fmt.Sprintf(`# Hivedeck Frontend Watchdog (auto-generated)
$ErrorActionPreference = 'Stop'
$port = %d
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { exit 0 }
$node = "%s"
if (-not (Test-Path -LiteralPath $node)) { exit 0 }
$frontend = "%s"
$logs = "%s\logs"
if (-not (Test-Path -LiteralPath $logs)) { New-Item -ItemType Directory -Path $logs -Force | Out-Null }
$env:VITE_COMMAND_CENTRE_API_PORT = "%d"
$env:VITE_COMMAND_CENTRE_FRONTEND_PORT = "%d"
$env:VITE_COMMAND_CENTRE_FRONTEND_HOST = "0.0.0.0"
Start-Process -FilePath 'conhost.exe' -ArgumentList @('--headless', ('"' + $node + '"'), 'node_modules/vite/bin/vite.js', 'dev') -WorkingDirectory $frontend -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'frontend.out.log') -RedirectStandardError (Join-Path $logs 'frontend.err.log')
`, port, runtime, workDir, workDir, port, port)
	}
	os.WriteFile(path, []byte(content), 0644)
}

func createScheduledTask(name, exe, args string) {
	psCmd := fmt.Sprintf(`$a = New-ScheduledTaskAction -Execute '%s' -Argument '%s'; $t = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME; $s = New-ScheduledTaskSettingsSet -Hidden -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Days 3650) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable; $p = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited; Register-ScheduledTask -TaskName '%s' -Action $a -Trigger $t -Settings $s -Principal $p -Force | Out-Null`, exe, args, name)
	exec.Run("powershell", "-NoProfile", "-Command", psCmd)
}

func registerLinux(cfg config.Config, repoDir, installDir string) error {
	fmt.Println("  Registering systemd services...")

	// Backend service
	backendService := fmt.Sprintf(`[Unit]
Description=Hivedeck Backend
After=network.target

[Service]
Type=simple
User=%s
WorkingDirectory=%s/backend
Environment=COMMAND_CENTRE_API_HOST=0.0.0.0
Environment=COMMAND_CENTRE_API_PORT=%d
ExecStart=%s/backend/.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port %d
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
`, os.Getenv("USER"), repoDir, cfg.BackendPort, repoDir, cfg.BackendPort)

	os.WriteFile("/etc/systemd/system/hivedeck-backend.service", []byte(backendService), 0644)

	// Frontend service
	frontendService := fmt.Sprintf(`[Unit]
Description=Hivedeck Frontend
After=network.target

[Service]
Type=simple
User=%s
WorkingDirectory=%s/frontend
Environment=VITE_COMMAND_CENTRE_API_PORT=%d
Environment=VITE_COMMAND_CENTRE_FRONTEND_PORT=%d
ExecStart=/usr/bin/node %s/frontend/node_modules/.bin/vite dev
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
`, os.Getenv("USER"), repoDir, cfg.BackendPort, cfg.FrontendPort, repoDir)

	os.WriteFile("/etc/systemd/system/hivedeck-frontend.service", []byte(frontendService), 0644)

	// Agent service
	agentService := fmt.Sprintf(`[Unit]
Description=Hivedeck Agent
After=network.target

[Service]
Type=simple
User=%s
WorkingDirectory=%s/hub/agent
ExecStart=%s/backend/.venv/bin/pythonw agent.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
`, os.Getenv("USER"), repoDir, repoDir)

	os.WriteFile("/etc/systemd/system/hivedeck-agent.service", []byte(agentService), 0644)

	// Enable and start
	exec.Run("sudo", "systemctl", "daemon-reload")
	exec.Run("sudo", "systemctl", "enable", "hivedeck-backend", "hivedeck-frontend", "hivedeck-agent")
	exec.Run("sudo", "systemctl", "start", "hivedeck-backend", "hivedeck-frontend", "hivedeck-agent")

	fmt.Println("  Linux services registered.")
	return nil
}

func registerMac(cfg config.Config, repoDir, installDir string) error {
	fmt.Println("  macOS service registration not yet implemented.")
	fmt.Println("  Please start services manually or use launchd.")
	return nil
}

// Unregister removes the Hivedeck services.
func Unregister() error {
	p := platform.Detect()
	switch p.OS {
	case platform.Windows:
		exec.Run("powershell", "-NoProfile", "-Command", "Unregister-ScheduledTask -TaskName 'Hivedeck Backend' -Confirm:$false -ErrorAction SilentlyContinue")
		exec.Run("powershell", "-NoProfile", "-Command", "Unregister-ScheduledTask -TaskName 'Hivedeck Frontend' -Confirm:$false -ErrorAction SilentlyContinue")
		exec.Run("powershell", "-NoProfile", "-Command", "Unregister-ScheduledTask -TaskName 'Hivedeck Agent' -Confirm:$false -ErrorAction SilentlyContinue")
	case platform.Linux:
		exec.Run("sudo", "systemctl", "stop", "hivedeck-backend", "hivedeck-frontend", "hivedeck-agent")
		exec.Run("sudo", "systemctl", "disable", "hivedeck-backend", "hivedeck-frontend", "hivedeck-agent")
		os.Remove("/etc/systemd/system/hivedeck-backend.service")
		os.Remove("/etc/systemd/system/hivedeck-frontend.service")
		os.Remove("/etc/systemd/system/hivedeck-agent.service")
		exec.Run("sudo", "systemctl", "daemon-reload")
	}
	fmt.Println("  Services unregistered.")
	return nil
}
