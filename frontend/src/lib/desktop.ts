/**
 * Desktop companion bridge detection.
 *
 * When the deck runs inside the desktop companion app (see desktop/README.md),
 * the shell's deck preload exposes a narrow allowlisted bridge as
 * `window.hivedeckDesktop`. In a plain browser this is undefined and every
 * helper here is a no-op, so web behaviour is unchanged.
 */
export interface DesktopOllamaStatus {
  running: boolean;
  models: string[];
  contextLengthEnv: string | null;
  base: string;
  error?: string;
}

export interface HivedeckDesktopBridge {
  info: () => Promise<Record<string, unknown>>;
  browserOpen: (url: string) => Promise<Record<string, unknown>>;
  toggleBrowserPane?: () => Promise<Record<string, unknown>>;
  ollamaStatus: () => Promise<DesktopOllamaStatus>;
  openExternal?: (url: string) => Promise<Record<string, unknown>>;
}

declare global {
  interface Window {
    hivedeckDesktop?: HivedeckDesktopBridge;
  }
}

export function getDesktopBridge(): HivedeckDesktopBridge | undefined {
  return typeof window !== "undefined" ? window.hivedeckDesktop : undefined;
}

export function isDesktopCompanion(): boolean {
  return Boolean(getDesktopBridge());
}

export async function desktopOllamaStatus(): Promise<DesktopOllamaStatus | null> {
  const bridge = getDesktopBridge();
  if (!bridge) return null;
  try {
    return await bridge.ollamaStatus();
  } catch {
    return null;
  }
}

/** Ask the companion shell to open a URL in its browser pane (no-op on web). */
export async function desktopOpenBrowserUrl(url: string): Promise<boolean> {
  const bridge = getDesktopBridge();
  if (!bridge) return false;
  try {
    const res = await bridge.browserOpen(url);
    return res?.ok === true;
  } catch {
    return false;
  }
}

/** Open a URL in the user's default browser (companion only, http(s) only). */
export async function desktopOpenExternal(url: string): Promise<boolean> {
  const bridge = getDesktopBridge();
  if (!bridge?.openExternal) return false;
  try {
    const res = await bridge.openExternal(url);
    return res?.ok === true;
  } catch {
    return false;
  }
}
