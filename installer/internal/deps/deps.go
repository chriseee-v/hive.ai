package deps

import (
	"fmt"
	"strings"

	"github.com/chriseee-v/hivedeck-installer/internal/exec"
	"github.com/chriseee-v/hivedeck-installer/internal/platform"
)

// Dependency represents a required tool.
type Dependency struct {
	Name        string
	Command     string
	MinVersion  string
	InstallHint string
}

// CheckResult holds the result of checking a dependency.
type CheckResult struct {
	Name      string
	Installed bool
	Version   string
	Path      string
}

// Required returns the list of required dependencies.
func Required() []Dependency {
	return []Dependency{
		{Name: "git", Command: "git", InstallHint: "https://git-scm.com/downloads"},
		{Name: "node", Command: "node", InstallHint: "https://nodejs.org/"},
		{Name: "npm", Command: "npm", InstallHint: "Included with Node.js"},
		{Name: "python", Command: "python", InstallHint: "https://www.python.org/downloads/"},
	}
}

// CheckAll checks all required dependencies.
func CheckAll() []CheckResult {
	var results []CheckResult
	for _, dep := range Required() {
		res := Check(dep)
		results = append(results, res)
	}
	return results
}

// Check checks a single dependency.
func Check(dep Dependency) CheckResult {
	res := CheckResult{Name: dep.Name}
	path, err := exec.LookPath(dep.Command)
	if err != nil {
		// Try python3 on Unix
		if dep.Command == "python" {
			path, err = exec.LookPath("python3")
			if err == nil {
				dep.Command = "python3"
			}
		}
	}
	if err != nil {
		return res
	}
	res.Installed = true
	res.Path = path

	// Get version
	versionResult, _ := exec.Run(dep.Command, "--version")
	if versionResult.ExitCode == 0 {
		res.Version = strings.TrimSpace(versionResult.Stdout + versionResult.Stderr)
	}
	return res
}

// Missing returns dependencies that are not installed.
func Missing() []Dependency {
	var missing []Dependency
	for _, dep := range Required() {
		res := Check(dep)
		if !res.Installed {
			missing = append(missing, dep)
		}
	}
	return missing
}

// Install attempts to install a dependency on the current platform.
func Install(dep Dependency, p platform.Info) error {
	fmt.Printf("  Installing %s...\n", dep.Name)

	switch p.OS {
	case platform.Windows:
		return installWindows(dep)
	case platform.MacOS:
		return installMac(dep)
	case platform.Linux:
		return installLinux(dep)
	default:
		return fmt.Errorf("unsupported OS: %s", p.OS)
	}
}

func installWindows(dep Dependency) error {
	if !exec.CommandExists("winget") {
		return fmt.Errorf("winget not available; please install %s manually: %s", dep.Name, dep.InstallHint)
	}

	pkgID := ""
	switch dep.Name {
	case "git":
		pkgID = "Git.Git"
	case "node":
		pkgID = "OpenJS.NodeJS.LTS"
	case "python":
		pkgID = "Python.Python.3.12"
	}

	if pkgID == "" {
		return fmt.Errorf("no winget package for %s", dep.Name)
	}

	result, err := exec.Run("winget", "install", "--id", pkgID, "--silent", "--accept-package-agreements", "--accept-source-agreements")
	if err != nil {
		return err
	}
	if result.ExitCode != 0 {
		return fmt.Errorf("winget install failed (exit %d): %s", result.ExitCode, result.Stderr)
	}
	return nil
}

func installMac(dep Dependency) error {
	if !exec.CommandExists("brew") {
		return fmt.Errorf("brew not available; please install %s manually: %s", dep.Name, dep.InstallHint)
	}

	brewPkg := dep.Name
	if dep.Name == "node" {
		brewPkg = "node"
	}

	result, err := exec.Run("brew", "install", brewPkg)
	if err != nil {
		return err
	}
	if result.ExitCode != 0 {
		return fmt.Errorf("brew install failed (exit %d): %s", result.ExitCode, result.Stderr)
	}
	return nil
}

func installLinux(dep Dependency) error {
	// Try apt first, then yum
	if exec.CommandExists("apt-get") {
		pkgName := dep.Name
		if dep.Name == "node" {
			// Node.js needs special repo
			fmt.Println("  Setting up NodeSource repository...")
			exec.RunLive("sh", "-c", "curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -")
			pkgName = "nodejs"
		}
		if dep.Name == "python" {
			pkgName = "python3"
		}
		result, err := exec.Run("sudo", "apt-get", "install", "-y", pkgName)
		if err != nil {
			return err
		}
		if result.ExitCode != 0 {
			return fmt.Errorf("apt-get install failed (exit %d): %s", result.ExitCode, result.Stderr)
		}
		return nil
	}

	if exec.CommandExists("yum") {
		pkgName := dep.Name
		if dep.Name == "python" {
			pkgName = "python3"
		}
		result, err := exec.Run("sudo", "yum", "install", "-y", pkgName)
		if err != nil {
			return err
		}
		if result.ExitCode != 0 {
			return fmt.Errorf("yum install failed (exit %d): %s", result.ExitCode, result.Stderr)
		}
		return nil
	}

	return fmt.Errorf("no supported package manager found; install %s manually: %s", dep.Name, dep.InstallHint)
}

// EnsureAll checks and installs all missing dependencies.
func EnsureAll(p platform.Info) error {
	missing := Missing()
	if len(missing) == 0 {
		fmt.Println("  All dependencies are installed.")
		return nil
	}

	fmt.Printf("  Missing %d dependencies: ", len(missing))
	for i, dep := range missing {
		if i > 0 {
			fmt.Print(", ")
		}
		fmt.Print(dep.Name)
	}
	fmt.Println()

	for _, dep := range missing {
		if err := Install(dep, p); err != nil {
			return fmt.Errorf("failed to install %s: %w", dep.Name, err)
		}
	}
	return nil
}

