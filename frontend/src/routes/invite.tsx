import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { supabase } from "@/integrations/supabase/client";

export const Route = createFileRoute("/invite")({
  head: () => ({
    meta: [
      { title: "Join Hivedeck" },
      { name: "description", content: "Create an account and pair this device with your Hivedeck command centre." },
    ],
  }),
  component: InvitePage,
});

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : "http://127.0.0.1:8001";
const TOKEN_KEY = "hivedeck_invite_token";

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API}${path}`, init);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d?.error || d?.msg || `Request failed (${r.status})`);
  return d as T;
}

function InvitePage() {
  const params = new URLSearchParams(typeof window === "undefined" ? "" : window.location.search);
  const code = (params.get("code") || "").trim();
  const [mode, setMode] = useState<"signup" | "signin">("signup");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [authed, setAuthed] = useState(false);
  const [invite, setInvite] = useState<{ expires_at?: string; machine_label?: string } | null>(null);
  const [os, setOs] = useState<"windows" | "linux">("windows");
  const [error, setError] = useState("");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const oauthError = params.get("error_description") || params.get("error");
    if (oauthError) setError(oauthError);

    const finishOAuth = async () => {
      try {
        const { data } = await supabase.auth.getSession();
        const token = data.session?.access_token;
        if (!token) return;
        localStorage.setItem(TOKEN_KEY, token);
        await call("/api/account", { headers: { Authorization: "Bearer " + token } });
        setAuthed(true);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Google sign-in failed");
      }
    };
    void finishOAuth();
    const { data: sub } = supabase.auth.onAuthStateChange((_event, session) => {
      if (session?.access_token) {
        localStorage.setItem(TOKEN_KEY, session.access_token);
        setAuthed(true);
      }
    });
    return () => sub.subscription.unsubscribe();
  }, []);

  useEffect(() => {
    if (!code) return;
    call<{ expires_at?: string; machine_label?: string }>("/api/invite/" + encodeURIComponent(code))
      .then(setInvite)
      .catch((e) => setError(e instanceof Error ? e.message : "Invite unavailable"));
  }, [code]);

  const google = async () => {
    setError("");
    const { error: oauthError } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: window.location.origin + window.location.pathname + window.location.search },
    });
    if (oauthError) setError(oauthError.message);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (mode === "signup") {
        const { data, error: authError } = await supabase.auth.signUp({
          email,
          password,
          options: {
            data: { display_name: name || email.split("@")[0] },
            emailRedirectTo: window.location.origin + window.location.pathname + window.location.search,
          },
        });
        if (authError) throw authError;
        if (data.session?.access_token) {
          localStorage.setItem(TOKEN_KEY, data.session.access_token);
          setAuthed(true);
        } else {
          setError("Account created. Check your email to confirm, then sign in below.");
          setMode("signin");
        }
      } else {
        const { data, error: authError } = await supabase.auth.signInWithPassword({ email, password });
        if (authError) throw authError;
        if (data.session?.access_token) {
          localStorage.setItem(TOKEN_KEY, data.session.access_token);
          setAuthed(true);
        } else {
          setError("Sign in did not return a session. Try again.");
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not continue");
    } finally {
      setBusy(false);
    }
  };

  const command = os === "windows"
    ? `$env:HIVEDECK_PAIRING_CODE = '${code}'\nirm https://raw.githubusercontent.com/chriseee-v/hive.ai/main/installer/join.ps1 | iex`
    : `export HIVEDECK_PAIRING_CODE='${code}'\ncurl -fsSL https://raw.githubusercontent.com/chriseee-v/hive.ai/main/installer/join.sh | bash`;

  const expiry = invite?.expires_at ? new Date(invite.expires_at).toLocaleString() : null;

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-10 text-foreground">
      <div className="w-full max-w-2xl animate-[rise_.5s_ease-out_both] border border-border bg-card p-6 shadow-[0_24px_70px_rgba(0,0,0,.5)]">
        <div className="font-mono text-[11px] uppercase tracking-widest text-muted-foreground">HIVEDECK · DEVICE INVITE</div>
        <h1 className="mt-2 text-3xl font-semibold">Join this Hivedeck</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          {authed ? "Your account is ready. Pair this device below." : "Create or sign in to your account to reveal the pairing code and install command."}
        </p>

        {expiry && <p className="mt-3 font-mono text-[10px] text-muted-foreground">Invite expires: {expiry}</p>}
        {error && <div role="alert" className="mt-3 border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">{error}</div>}

        {!authed && (
          <form onSubmit={submit} className="mt-5 space-y-3">
            <button type="button" onClick={() => void google()}
              className="w-full border border-border bg-card px-4 py-3 text-sm transition hover:border-primary">
              Continue with Google
            </button>
            <div className="flex items-center gap-3 text-[10px] text-muted-foreground">
              <span className="h-px flex-1 bg-border"></span>or with email<span className="h-px flex-1 bg-border"></span>
            </div>
            <div className="flex gap-2">
              {(["signup", "signin"] as const).map((m) => (
                <button key={m} type="button" onClick={() => { setMode(m); setError(""); }}
                  className={`border px-4 py-2 font-mono text-[11px] ${mode === m ? "bg-foreground text-background" : "border-border"}`}>
                  {m === "signup" ? "Create account" : "Sign in"}
                </button>
              ))}
            </div>
            {mode === "signup" && (
              <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Display name (optional)"
                className="w-full border border-border bg-background px-3 py-2 text-sm outline-none" />
            )}
            <input value={email} onChange={(e) => setEmail(e.target.value)} type="email" placeholder="Email" required
              className="w-full border border-border bg-background px-3 py-2 font-mono text-sm outline-none" />
            <input value={password} onChange={(e) => setPassword(e.target.value)} type="password" placeholder="Password (6+ characters)" required minLength={6}
              className="w-full border border-border bg-background px-3 py-2 font-mono text-sm outline-none" />
            <button type="submit" disabled={busy} className="w-full border border-border bg-foreground px-4 py-2 text-sm text-background disabled:opacity-40">
              {busy ? "Please wait…" : mode === "signup" ? "Create account & continue" : "Sign in & continue"}
            </button>
            <p className="text-[11px] text-muted-foreground">Accounts are stored in Hivedeck's Supabase project.</p>
          </form>
        )}

        {authed && (
          <>
            <div className="mt-5 border border-border bg-background p-4">
              <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Pairing code</div>
              <code className="mt-1 block break-all text-lg">{code || "(missing)"}</code>
            </div>
            <div className="mt-5 flex gap-2">
              {(["windows", "linux"] as const).map((item) => (
                <button key={item} onClick={() => setOs(item)}
                  className={`border px-4 py-2 font-mono text-[11px] ${os === item ? "bg-foreground text-background" : "border-border"}`}>
                  {item}
                </button>
              ))}
            </div>
            <pre className="mt-3 overflow-x-auto border border-border bg-background p-4 font-mono text-xs whitespace-pre-wrap">{command}</pre>
            <button onClick={() => navigator.clipboard.writeText(command).then(() => toast.success("Command copied")).catch(() => toast.error("Copy failed"))}
              className="mt-3 border border-border px-4 py-2 font-mono text-[11px]">Copy command</button>
            <p className="mt-5 text-xs text-muted-foreground">After installation, the device appears in the Machines map. Install the MCP too:</p>
            <pre className="mt-2 overflow-x-auto border border-border bg-background p-3 font-mono text-[10px]">
              {os === "windows"
                ? `irm https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/install-mcp.ps1 | iex`
                : `curl -fsSL https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/install-mcp.sh | bash`}
            </pre>
          </>
        )}
      </div>
    </div>
  );
}
