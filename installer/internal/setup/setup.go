package setup

import (
	"fmt"
	"os"
	"path/filepath"

	"github.com/chriseee-v/hivedeck-installer/internal/config"
	"github.com/chriseee-v/hivedeck-installer/internal/exec"
	"github.com/chriseee-v/hivedeck-installer/internal/platform"
)

// findPython locates the Python executable, checking PATH and common install locations.
func findPython() string {
	if p, err := exec.LookPath("python"); err == nil {
		return p
	}
	if p, err := exec.LookPath("python3"); err == nil {
		return p
	}
	commonPaths := []string{
		`C:\Users\` + os.Getenv("USERNAME") + `\AppData\Local\Programs\Python\Python311\python.exe`,
		`C:\Users\` + os.Getenv("USERNAME") + `\AppData\Local\Programs\Python\Python312\python.exe`,
		`C:\Users\` + os.Getenv("USERNAME") + `\AppData\Local\Programs\Python\Python310\python.exe`,
		`C:\Python311\python.exe`,
		`C:\Python312\python.exe`,
		`C:\Python310\python.exe`,
	}
	for _, p := range commonPaths {
		if _, err := os.Stat(p); err == nil {
			return p
		}
	}
	return ""
}

// Setup clones the repository, installs dependencies, and builds the project.
func Setup(cfg config.Config, p platform.Info) error {
	installDir := cfg.InstallDir
	if installDir == "" {
		installDir = defaultInstallDir(p)
	}
	cfg.InstallDir = installDir

	fmt.Printf("  Install directory: %s\n", installDir)
	if err := os.MkdirAll(installDir, 0755); err != nil {
		return fmt.Errorf("failed to create install directory: %w", err)
	}

	if err := cloneOrUpdate(cfg, installDir); err != nil {
		return fmt.Errorf("repository setup failed: %w", err)
	}

	if err := installBackendDeps(cfg, installDir); err != nil {
		return fmt.Errorf("backend deps failed: %w", err)
	}

	if err := installFrontend(cfg, installDir); err != nil {
		return fmt.Errorf("frontend setup failed: %w", err)
	}

	if err := createEnv(cfg, installDir); err != nil {
		return fmt.Errorf("env file creation failed: %w", err)
	}

	fmt.Println("  Setup complete!")
	return nil
}

func defaultInstallDir(p platform.Info) string {
	switch p.OS {
	case platform.Windows:
		return filepath.Join(os.Getenv("USERPROFILE"), "hivedeck")
	case platform.MacOS, platform.Linux:
		return filepath.Join(os.Getenv("HOME"), "hivedeck")
	default:
		return "./hivedeck"
	}
}

func cloneOrUpdate(cfg config.Config, installDir string) error {
	repoDir := filepath.Join(installDir, "app")
	gitDir := filepath.Join(repoDir, ".git")

	if _, err := os.Stat(gitDir); err == nil {
		fmt.Println("  Repository already cloned, pulling latest...")
		result, err := exec.Run("git", "-C", repoDir, "pull", "--ff-only")
		if err != nil {
			return err
		}
		if result.ExitCode != 0 {
			return fmt.Errorf("git pull failed: %s", result.Stderr)
		}
		return nil
	}

	fmt.Printf("  Cloning %s...\n", cfg.RepoURL)
	result, err := exec.Run("git", "clone", "--branch", cfg.Branch, cfg.RepoURL, repoDir)
	if err != nil {
		return err
	}
	if result.ExitCode != 0 {
		return fmt.Errorf("git clone failed: %s", result.Stderr)
	}
	return nil
}

func installBackendDeps(cfg config.Config, installDir string) error {
	repoDir := filepath.Join(installDir, "app")
	backendDir := filepath.Join(repoDir, "backend")
	venvDir := filepath.Join(backendDir, ".venv")

	fmt.Println("  Setting up Python virtual environment...")

	python := findPython()
	if python == "" {
		return fmt.Errorf("python not found; install Python 3.10+ and re-run")
	}

	result, err := exec.Run(python, "-m", "venv", venvDir)
	if err != nil {
		return err
	}
	if result.ExitCode != 0 {
		return fmt.Errorf("venv creation failed: %s", result.Stderr)
	}

	pip := filepath.Join(venvDir, "bin", "pip")
	if platform.Detect().IsWindows() {
		pip = filepath.Join(venvDir, "Scripts", "pip.exe")
	}

	reqFile := filepath.Join(backendDir, "requirements.txt")
	if _, err := os.Stat(reqFile); err == nil {
		fmt.Println("  Installing Python dependencies...")
		for attempt := 1; attempt <= 3; attempt++ {
			result, err := exec.Run(pip, "install", "-r", reqFile, "--no-cache-dir")
			if err == nil && result.ExitCode == 0 {
				break
			}
			if attempt < 3 {
				fmt.Printf("  Attempt %d failed, retrying...\n", attempt)
			} else {
				if err != nil {
					return err
				}
				return fmt.Errorf("pip install failed: %s", result.Stderr)
			}
		}
	}

	return nil
}

func installFrontend(cfg config.Config, installDir string) error {
	repoDir := filepath.Join(installDir, "app")
	frontendDir := filepath.Join(repoDir, "frontend")

	fmt.Println("  Installing frontend dependencies...")
	result, err := exec.Run("npm", "ci", "--prefix", frontendDir, "--no-audit", "--no-fund")
	if err != nil {
		return err
	}
	if result.ExitCode != 0 {
		result, err = exec.Run("npm", "install", "--prefix", frontendDir, "--no-audit", "--no-fund")
		if err != nil {
			return err
		}
		if result.ExitCode != 0 {
			return fmt.Errorf("npm install failed: %s", result.Stderr)
		}
	}

	fmt.Println("  Building frontend...")
	var buildErr error
	if platform.Detect().IsWindows() {
		buildErr = exec.RunLive("cmd", "/c", fmt.Sprintf("cd /d %s && set VITE_COMMAND_CENTRE_API_PORT=%d && npm run build", frontendDir, cfg.BackendPort))
	} else {
		buildErr = exec.RunLive("sh", "-c", fmt.Sprintf("cd %s && VITE_COMMAND_CENTRE_API_PORT=%d npm run build", frontendDir, cfg.BackendPort))
	}
	if buildErr != nil {
		return fmt.Errorf("frontend build failed: %w", buildErr)
	}

	return nil
}

func createEnv(cfg config.Config, installDir string) error {
	repoDir := filepath.Join(installDir, "app")
	envFile := filepath.Join(repoDir, ".env")

	content := fmt.Sprintf("# Hivedeck Configuration (auto-generated by installer)\nCOMMAND_CENTRE_PS5_SPEED=fast\nCOMMAND_CENTRE_API_PORT=%d\nVITE_COMMAND_CENTRE_API_PORT=%d\n", cfg.BackendPort, cfg.BackendPort)

	if cfg.TailscaleAuthKey != "" {
		content += fmt.Sprintf("TAILSCALE_AUTH_KEY=%s\n", cfg.TailscaleAuthKey)
	}

	return os.WriteFile(envFile, []byte(content), 0644)
}
