/**
 * Single identity source for the frontend: Clerk.
 *
 * These helpers work outside React components (data modules, fetch wrappers)
 * by using the Clerk browser singleton that ClerkProvider mounts. They never
 * read or write tokens to localStorage.
 */

type ClerkSession = {
  getToken: (options?: { template?: string }) => Promise<string | null>;
};

type ClerkBrowser = {
  session?: ClerkSession | null;
  user?: { id: string; primaryEmailAddress?: { emailAddress: string } | null } | null;
  signOut?: () => Promise<void>;
};

function clerkBrowser(): ClerkBrowser | undefined {
  if (typeof window === "undefined") return undefined;
  return (window as unknown as { Clerk?: ClerkBrowser }).Clerk;
}

// Clerk's React hooks know when the session is ready; the global singleton can
// lag. A mounted bridge registers the hook-backed getter here.
type TokenGetter = (options?: { template?: string }) => Promise<string | null>;
let tokenGetter: TokenGetter | null = null;

export function registerTokenGetter(getter: TokenGetter | null): void {
  tokenGetter = getter;
}

/** Short-lived Clerk session token, or null when signed out. */
export async function identityToken(options?: { template?: string }): Promise<string | null> {
  if (tokenGetter) {
    try {
      return await tokenGetter(options);
    } catch {
      return null;
    }
  }
  const clerk = clerkBrowser();
  if (!clerk?.session) {
    // Desktop-app fallback: a session token transferred from the system
    // browser sign-in flow (injected by the Electron shell, see
    // /desktop-auth). API calls authenticate; Clerk UI session remains
    // signed-out until a handshake completes in-app.
    const injected = (window as unknown as { __HIVEDECK_DESKTOP_TOKEN__?: string }).__HIVEDECK_DESKTOP_TOKEN__;
    return injected || null;
  }
  return clerk.session.getToken(options);
}

/** Clerk user id (the tenant/user key), or null when signed out. */
export function identityUserId(): string | null {
  return clerkBrowser()?.user?.id ?? null;
}

export function identityEmail(): string {
  return clerkBrowser()?.user?.primaryEmailAddress?.emailAddress?.toLowerCase() ?? "";
}

/** Sign out of the single identity provider. */
export async function identitySignOut(): Promise<void> {
  await clerkBrowser()?.signOut?.();
}

/** Bearer header for backend calls; empty object when signed out. */
export async function identityHeaders(): Promise<Record<string, string>> {
  const token = await identityToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}
