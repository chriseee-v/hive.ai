package tailscale

import (
	"fmt"
	"os"
	"runtime"
	"strings"

	xexec "github.com/chriseee-v/hivedeck-installer/internal/exec"
	"github.com/chriseee-v/hivedeck-installer/internal/platform"
)

// Status represents the Tailscale connection status.
type Status struct {
	Installed bool
	Running   bool
	IP        string
	Hostname  string
	LoggedIn  bool
}

// Check returns the current Tailscale status.
func Check() Status {
	s := Status{}
	if !xexec.CommandExists("tailscale") {
		return s
	}
	s.Installed = true

	result, err := xexec.Run("tailscale", "status", "--json")
	if err != nil {
		return s
	}
	if result.ExitCode != 0 {
		// Might not be logged in
		if strings.Contains(result.Stderr, "not logged in") || strings.Contains(result.Stderr, "NeedsLogin") {
			return s
		}
		return s
	}

	s.Running = true
	s.LoggedIn = true

	// Get IP
	ipResult, _ := xexec.Run("tailscale", "ip", "-4")
	if ipResult.ExitCode == 0 {
		s.IP = strings.TrimSpace(ipResult.Stdout)
	}

	// Get hostname from status
	if strings.Contains(result.Stdout, "Self") {
		// Parse hostname from JSON-ish output
		lines := strings.Split(result.Stdout, "\n")
		for _, line := range lines {
			if strings.Contains(line, "HostName") || strings.Contains(line, "hostname") {
				parts := strings.SplitN(line, ":", 2)
				if len(parts) == 2 {
					s.Hostname = strings.Trim(strings.TrimSpace(parts[1]), `",`)
				}
			}
		}
	}

	return s
}

// Install installs Tailscale on the current platform.
func Install(p platform.Info) error {
	fmt.Println("  Installing Tailscale...")

	switch p.OS {
	case platform.Windows:
		return installWindows()
	case platform.MacOS:
		return installMac()
	case platform.Linux:
		return installLinux(p)
	default:
		return fmt.Errorf("unsupported OS: %s", p.OS)
	}
}

func installWindows() error {
	// Try winget first
	if xexec.CommandExists("winget") {
		result, err := xexec.Run("winget", "install", "--id", "Tailscale.Tailscale", "--silent", "--accept-package-agreements", "--accept-source-agreements")
		if err == nil && result.ExitCode == 0 {
			return nil
		}
	}

	// Fall back to direct MSI download
	fmt.Println("  Downloading Tailscale MSI...")
	msiURL := "https://pkgs.tailscale.com/stable/tailscale-setup-latest-amd64.msi"
	tmpFile := os.TempDir() + "\\tailscale-setup.msi"
	if err := downloadFile(msiURL, tmpFile); err != nil {
		return fmt.Errorf("failed to download Tailscale: %w", err)
	}

	result, err := xexec.Run("msiexec", "/i", tmpFile, "/quiet", "/norestart")
	if err != nil {
		return fmt.Errorf("msiexec failed: %w", err)
	}
	if result.ExitCode != 0 && result.ExitCode != 3010 {
		return fmt.Errorf("Tailscale install failed (exit %d): %s", result.ExitCode, result.Stderr)
	}
	return nil
}

func installMac() error {
	if xexec.CommandExists("brew") {
		result, err := xexec.Run("brew", "install", "--cask", "tailscale")
		if err == nil && result.ExitCode == 0 {
			return nil
		}
	}
	// Fall back to direct download
	fmt.Println("  Please install Tailscale from https://tailscale.com/download/mac")
	return fmt.Errorf("manual installation required on macOS (brew not found)")
}

func installLinux(p platform.Info) error {
	// Use official install script
	fmt.Println("  Running Tailscale install script...")
	if err := xexec.RunLive("sh", "-c", "curl -fsSL https://tailscale.com/install.sh | sh"); err != nil {
		return fmt.Errorf("Tailscale install script failed: %w", err)
	}
	return nil
}

// Join connects to the tailnet using an auth key.
func Join(authKey string, hostname string) error {
	if authKey == "" {
		// Interactive login
		fmt.Println("  Opening browser for Tailscale login...")
		return xexec.RunLive("tailscale", "up")
	}

	args := []string{"up", "--authkey=" + authKey}
	if hostname != "" {
		args = append(args, "--hostname="+hostname)
	}
	args = append(args, "--accept-routes")

	result, err := xexec.Run("tailscale", args...)
	if err != nil {
		return fmt.Errorf("tailscale up failed: %w", err)
	}
	if result.ExitCode != 0 {
		return fmt.Errorf("tailscale up failed (exit %d): %s", result.ExitCode, result.Stderr)
	}
	return nil
}

// EnsureInstalled checks if Tailscale is installed and installs it if not.
func EnsureInstalled(p platform.Info) error {
	if xexec.CommandExists("tailscale") {
		fmt.Println("  Tailscale already installed.")
		return nil
	}
	return Install(p)
}

// EnsureConnected ensures Tailscale is connected to the tailnet.
func EnsureConnected(authKey string, hostname string) error {
	status := Check()
	if status.LoggedIn && status.Running {
		fmt.Printf("  Tailscale already connected (IP: %s)\n", status.IP)
		return nil
	}

	if !status.Installed {
		return fmt.Errorf("Tailscale is not installed")
	}

	fmt.Println("  Connecting to tailnet...")
	return Join(authKey, hostname)
}

func downloadFile(url string, dest string) error {
	// Use PowerShell on Windows, curl on others
	if runtime.GOOS == "windows" {
		cmd := fmt.Sprintf(`powershell -Command "Invoke-WebRequest -Uri '%s' -OutFile '%s' -UseBasicParsing"`, url, dest)
		return xexec.RunLive("cmd", "/c", cmd)
	}
	return xexec.RunLive("curl", "-fsSL", "-o", dest, url)
}
