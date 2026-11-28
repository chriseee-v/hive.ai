package main

import (
	"flag"
	"fmt"
	"os"
	"runtime"

	"github.com/chriseee-v/hivedeck-installer/internal/config"
	"github.com/chriseee-v/hivedeck-installer/internal/deps"
	"github.com/chriseee-v/hivedeck-installer/internal/platform"
	"github.com/chriseee-v/hivedeck-installer/internal/service"
	"github.com/chriseee-v/hivedeck-installer/internal/setup"
	"github.com/chriseee-v/hivedeck-installer/internal/tailscale"
)

var (
	version = "0.1.0"
)

func main() {
	// CLI flags
	authKey := flag.String("auth-key", os.Getenv("TAILSCALE_AUTH_KEY"), "Tailscale auth key for automatic enrollment")
	installDir := flag.String("install-dir", "", "Installation directory")
	repoURL := flag.String("repo", "https://github.com/chriseee-v/hive.ai.git", "Git repository URL")
	branch := flag.String("branch", "main", "Git branch to clone")
	skipTailscale := flag.Bool("skip-tailscale", false, "Skip Tailscale installation")
	skipDeps := flag.Bool("skip-deps", false, "Skip dependency installation")
	uninstall := flag.Bool("uninstall", false, "Uninstall Hivedeck services")
	showVersion := flag.Bool("version", false, "Show version")
	flag.Parse()

	if *showVersion {
		fmt.Printf("Hivedeck Installer v%s (%s/%s)\n", version, runtime.GOOS, runtime.GOARCH)
		return
	}

	p := platform.Detect()
	fmt.Printf("Hivedeck Installer v%s\n", version)
	fmt.Printf("Platform: %s\n\n", p)

	if *uninstall {
		fmt.Println("Uninstalling Hivedeck services...")
		if err := service.Unregister(); err != nil {
			fmt.Fprintf(os.Stderr, "Error: %v\n", err)
			os.Exit(1)
		}
		fmt.Println("Done.")
		return
	}

	cfg := config.Default()
	if *authKey != "" {
		cfg.TailscaleAuthKey = *authKey
	}
	if *installDir != "" {
		cfg.InstallDir = *installDir
	}
	if *repoURL != "" {
		cfg.RepoURL = *repoURL
	}
	if *branch != "" {
		cfg.Branch = *branch
	}

	// Step 1: Tailscale
	if !*skipTailscale {
		fmt.Println("[1/5] Tailscale setup")
		if err := tailscale.EnsureInstalled(p); err != nil {
			fmt.Fprintf(os.Stderr, "  Warning: %v\n", err)
			fmt.Println("  Continuing without Tailscale...")
		} else {
			hostname := "hivedeck-" + sanitizeHostname()
			if err := tailscale.EnsureConnected(cfg.TailscaleAuthKey, hostname); err != nil {
				fmt.Fprintf(os.Stderr, "  Warning: %v\n", err)
				fmt.Println("  You may need to authenticate manually: tailscale up")
			} else {
				status := tailscale.Check()
				if status.IP != "" {
					fmt.Printf("  Tailscale IP: %s\n", status.IP)
				}
			}
		}
		fmt.Println()
	} else {
		fmt.Println("[1/5] Skipping Tailscale setup\n")
	}

	// Step 2: Dependencies
	if !*skipDeps {
		fmt.Println("[2/5] Checking dependencies")
		if err := deps.EnsureAll(p); err != nil {
			fmt.Fprintf(os.Stderr, "  Error: %v\n", err)
			fmt.Println("  Please install missing dependencies manually and re-run.")
			os.Exit(1)
		}
		fmt.Println()
	} else {
		fmt.Println("[2/5] Skipping dependency check\n")
	}

	// Step 3: Setup (clone, build)
	fmt.Println("[3/5] Setting up Hivedeck")
	if err := setup.Setup(cfg, p); err != nil {
		fmt.Fprintf(os.Stderr, "  Error: %v\n", err)
		os.Exit(1)
	}
	fmt.Println()

	// Step 4: Register services
	fmt.Println("[4/5] Registering services")
	if err := service.Register(cfg, cfg.InstallDir); err != nil {
		fmt.Fprintf(os.Stderr, "  Warning: %v\n", err)
		fmt.Println("  Services may need manual registration.")
	}
	fmt.Println()

	// Step 5: Summary
	fmt.Println("[5/5] Installation complete!")
	fmt.Println()
	fmt.Println("  Hivedeck has been installed successfully.")
	fmt.Println()
	fmt.Println("  Next steps:")
	fmt.Println("    1. Start the services (or reboot for auto-start)")
	if p.IsWindows() {
		fmt.Println("       Backend:  powershell -File backend-watchdog.ps1")
		fmt.Println("       Frontend: powershell -File frontend-watchdog.ps1")
	} else {
		fmt.Println("       sudo systemctl start hivedeck-backend hivedeck-frontend hivedeck-agent")
	}
	fmt.Println()
	status := tailscale.Check()
	if status.IP != "" {
		fmt.Printf("  Access Hivedeck at: https://%s/\n", status.IP)
	} else {
		fmt.Println("  Access Hivedeck at: http://localhost:3001")
	}
	fmt.Println()
	fmt.Println("  To uninstall: hivedeck-installer --uninstall")
}

func sanitizeHostname() string {
	hostname, _ := os.Hostname()
	// Remove invalid characters
	result := ""
	for _, c := range hostname {
		if (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '-' {
			result += string(c)
		}
	}
	if result == "" {
		result = "pc"
	}
	return result
}
