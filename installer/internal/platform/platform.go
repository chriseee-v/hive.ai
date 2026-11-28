package platform

import (
	"fmt"
	"runtime"
)

// OS represents the operating system.
type OS string

const (
	Windows OS = "windows"
	MacOS   OS = "darwin"
	Linux   OS = "linux"
)

// Arch represents the CPU architecture.
type Arch string

const (
	AMD64 Arch = "amd64"
	ARM64 Arch = "arm64"
)

// Info holds detected platform information.
type Info struct {
	OS   OS
	Arch Arch
}

// Detect returns the current platform.
func Detect() Info {
	return Info{
		OS:   OS(runtime.GOOS),
		Arch: Arch(runtime.GOARCH),
	}
}

// String returns a human-readable platform string.
func (i Info) String() string {
	return fmt.Sprintf("%s/%s", i.OS, i.Arch)
}

// IsWindows returns true if running on Windows.
func (i Info) IsWindows() bool { return i.OS == Windows }

// IsMac returns true if running on macOS.
func (i Info) IsMac() bool { return i.OS == MacOS }

// IsLinux returns true if running on Linux.
func (i Info) IsLinux() bool { return i.OS == Linux }

// IsARM returns true if running on ARM architecture.
func (i Info) IsARM() bool { return i.Arch == ARM64 }
