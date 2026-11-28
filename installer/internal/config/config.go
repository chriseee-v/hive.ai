package config

// Config holds installer configuration.
type Config struct {
	// Tailscale
	TailscaleAuthKey string
	TailnetName      string

	// Repository
	RepoURL     string
	InstallDir  string
	Branch      string

	// Backend
	BackendPort int
	FrontendPort int

	// Agent
	AgentID string

	// GitHub (for auto-update)
	GitHubOwner string
	GitHubRepo  string
}

// Default returns the default configuration.
func Default() Config {
	return Config{
		TailscaleAuthKey: "", // Must be set by user or embedded at build time
		TailnetName:      "tail1cd369.ts.net",
		RepoURL:          "https://github.com/chriseee-v/hive.ai.git",
		InstallDir:       "", // Set based on OS
		Branch:           "main",
		BackendPort:      8001,
		FrontendPort:     3001,
		AgentID:          "",
		GitHubOwner:      "chriseee-v",
		GitHubRepo:       "hive.ai",
	}
}

// Validate checks that required config values are set.
func (c Config) Validate() error {
	if c.TailscaleAuthKey == "" {
		return nil // Auth key is optional; user can authenticate manually
	}
	if c.RepoURL == "" {
		return &ConfigError{Field: "RepoURL", Message: "repository URL is required"}
	}
	return nil
}

// ConfigError represents a configuration error.
type ConfigError struct {
	Field   string
	Message string
}

func (e *ConfigError) Error() string {
	return e.Field + ": " + e.Message
}
