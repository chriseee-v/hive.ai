import { useSignIn, useUser } from "@clerk/tanstack-react-start";
import { GrainGradient } from "@paper-design/shaders-react";
import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useState } from "react";

export const Route = createFileRoute("/desktop-auth")({
  head: () => ({ meta: [{ title: "Desktop sign-in · Hivedeck" }] }),
  component: Page,
});

/**
 * System-browser sign-in entry point for the Hivedeck desktop app.
 *
 * OAuth is initiated in THIS browser (where Google/GitHub accounts are
 * already signed in) with a custom-scheme redirect back to the app:
 * Clerk completes the handshake in this browser, then redirects to
 * hivedeck://auth-callback?<handshake params>, which the OS delivers to
 * the running desktop app. The app replays those params on the hosted
 * deck origin so ClerkJS establishes the same session there.
 *
 * If ClerkJS itself never loads in this browser (ad-blocker / Shields
 * fingerprinting protection can block clerk-js), fall back to driving
 * Clerk's FAPI directly: create the sign-in attempt, prepare the OAuth
 * first factor with the same custom-scheme redirect, then navigate to
 * the provider authorization URL Clerk returns.
 */
const DESKTOP_REDIRECT = "hivedeck://auth-callback";
const FAPI_BASE = "https://clerk.hivedeck.online";

type ClerkFapiError = { errors?: { longMessage?: string; message?: string }[]; message?: string };

function clerkErrorMessage(e: unknown): string {
  const err = e as ClerkFapiError;
  return err.errors?.[0]?.longMessage || err.errors?.[0]?.message || err.message || String(e);
}

async function startDirect(strategy: "oauth_google" | "oauth_github"): Promise<void> {
  const script = Array.from(document.scripts).find((s) => s.dataset.clerkPublishableKey);
  const publishableKey =
    script?.dataset.clerkPublishableKey ||
    (window as unknown as { Clerk?: { publishableKey?: string } }).Clerk?.publishableKey ||
    "";
  // Simple-request form encoding only: setting Content-Type (or any custom
  // header) triggers a CORS preflight that Clerk's FAPI rejects
  // ("content-type is not allowed by Access-Control-Allow-Headers").
  // URLSearchParams sends application/x-www-form-urlencoded implicitly,
  // which is a simple request and needs no preflight.
  const pkQuery = publishableKey ? `?publishable_key=${encodeURIComponent(publishableKey)}` : "";

  const createRes = await fetch(`${FAPI_BASE}/v1/client/sign_ins${pkQuery}`, {
    method: "POST",
    credentials: "include",
    body: new URLSearchParams({ strategy }),
  });
  const createBody = (await createRes.json().catch(() => ({}))) as {
    response?: { id?: string };
  } & ClerkFapiError;
  if (!createRes.ok || !createBody.response?.id) {
    throw new Error(clerkErrorMessage(createBody) || `Clerk sign-in create failed (${createRes.status})`);
  }

  const prepRes = await fetch(`${FAPI_BASE}/v1/client/sign_ins/${createBody.response.id}/prepare_first_factor${pkQuery}`, {
    method: "POST",
    credentials: "include",
    body: new URLSearchParams({ strategy, redirect_url: DESKTOP_REDIRECT }),
  });
  const prepBody = (await prepRes.json().catch(() => ({}))) as {
    response?: { first_factor_verification?: { external_redirect_url?: string } };
  } & ClerkFapiError;
  const externalUrl = prepBody.response?.first_factor_verification?.external_redirect_url;
  if (!prepRes.ok || !externalUrl) {
    throw new Error(clerkErrorMessage(prepBody) || `Clerk OAuth prepare failed (${prepRes.status})`);
  }
  window.location.href = externalUrl;
}

function Page() {
  const { isLoaded: signInLoaded, signIn } = useSignIn();
  const { isLoaded: userLoaded, isSignedIn, user } = useUser();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [timedOut, setTimedOut] = useState(false);

  const ready = signInLoaded && userLoaded;

  useEffect(() => {
    if (ready) return;
    const t = window.setTimeout(() => setTimedOut(true), 8000);
    return () => window.clearTimeout(t);
  }, [ready]);

  const start = async (strategy: "oauth_google" | "oauth_github") => {
    setError("");
    setBusy(true);
    try {
      if (ready) {
        await signIn.authenticateWithRedirect({
          strategy,
          redirectUrl: DESKTOP_REDIRECT,
          redirectUrlComplete: DESKTOP_REDIRECT,
        });
      } else {
        await startDirect(strategy);
      }
    } catch (e) {
      setError(clerkErrorMessage(e));
      setBusy(false);
    }
  };

  const sendTokenToApp = async () => {
    setError("");
    try {
      const clerk = (window as unknown as { Clerk?: { session?: { getToken?: () => Promise<string | null> } } }).Clerk;
      const token = await clerk?.session?.getToken?.();
      if (!token) throw new Error("No active session token in this browser yet — sign in above first.");
      window.location.href = `hivedeck://auth-token?token=${encodeURIComponent(token)}`;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const email = user?.primaryEmailAddress?.emailAddress;

  const btn =
    "flex w-full items-center justify-center gap-2 rounded-md border border-white/20 bg-white/10 px-4 py-3 text-sm font-medium text-white backdrop-blur transition hover:bg-white/20 disabled:cursor-not-allowed disabled:opacity-50";

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-black p-6 text-white">
      <GrainGradient
        speed={1}
        scale={1}
        rotation={0}
        offsetX={0}
        offsetY={0}
        intensity={0.5}
        noise={0.25}
        shape="corners"
        frame={2854.5}
        colors={["#FFFFFF", "#FC7819", "#FC7819", "#FFFFFF"]}
        colorBack="#00000000"
        className="absolute inset-0 bg-black"
      />
      <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-black/70 via-black/30 to-black/50" />
      <div className="relative z-10 w-full max-w-md space-y-4">
        <div className="text-center">
          <h1 className="text-2xl font-semibold">Hivedeck desktop app</h1>
          <p className="mt-2 text-sm text-white/70">
            Sign in with your already signed-in Google or GitHub account in this browser.
            You'll be returned to the desktop app automatically when it's done.
          </p>
        </div>

        {isSignedIn ? (
          <div className="space-y-3">
            <p className="text-center text-sm text-white/80">
              Signed in{email ? ` as ${email}` : ""} in this browser.
            </p>
            <button type="button" className={btn} onClick={() => void sendTokenToApp()}>
              Send my sign-in to the desktop app
            </button>
            <p className="text-center text-xs text-white/50">
              If the app didn't open automatically, open the Hivedeck app first, then click this again.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            <button type="button" className={btn} disabled={busy} onClick={() => void start("oauth_google")}>
              Continue with Google
            </button>
            <button type="button" className={btn} disabled={busy} onClick={() => void start("oauth_github")}>
              Continue with GitHub
            </button>
            {!ready && !timedOut && <p className="text-center text-xs text-white/60">Loading sign-in…</p>}
            {!ready && timedOut && (
              <p className="text-center text-xs text-white/60">
                The sign-in component didn't load in this browser (an ad-blocker/Shields may be blocking it) —
                the buttons above talk to Clerk directly instead.
              </p>
            )}
            {busy && <p className="text-center text-xs text-white/60">Opening your provider…</p>}
          </div>
        )}

        {error && (
          <p role="alert" className="rounded-md border border-red-400/40 bg-red-500/10 p-3 text-center text-xs text-red-200">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}
