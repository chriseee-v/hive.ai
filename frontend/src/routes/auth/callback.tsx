import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useState } from "react";

export const Route = createFileRoute("/auth/callback")({
  component: AuthCallback,
});

function AuthCallback() {
  const [status, setStatus] = useState("Completing Google sign-in…");

  useEffect(() => {
    let alive = true;
    const finish = async () => {
      try {
        const query = new URLSearchParams(window.location.search);
        const hash = new URLSearchParams(window.location.hash.replace(/^#/, ""));
        const inviteToken = query.get("invite") || "";

        let token = hash.get("access_token") || "";

        // PKCE callbacks arrive as ?code=... — exchange it with Supabase.
        if (!token && query.get("code")) {
          setStatus("Exchanging sign-in code…");
          const { supabase } = await import("@/integrations/supabase/client");
          const result = await supabase.auth.exchangeCodeForSession(query.get("code")!);
          if (result.error) throw result.error;
          token = result.data.session?.access_token || "";
        }

        if (!token) {
          const reason = query.get("error_description") || query.get("error") || hash.get("error_description");
          throw new Error(reason || "No access token in the Google callback");
        }

        setStatus("Creating your Hivedeck session…");
        const response = await fetch("/auth/session", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ access_token: token, invite_token: inviteToken }),
        });
        if (!response.ok) {
          const body = await response.text().catch(() => "");
          throw new Error(`Session rejected (${response.status}): ${body.slice(0, 120)}`);
        }
        const next = query.get("next") || "/";
        if (alive) window.location.replace(next.startsWith("/") && !next.startsWith("//") ? next : "/");
      } catch (e) {
        if (alive) {
          const message = e instanceof Error ? e.message : "Google sign-in failed";
          setStatus(message);
          window.setTimeout(() => window.location.replace("/auth"), 4000);
        }
      }
    };
    void finish();
    return () => { alive = false; };
  }, []);

  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-background p-6 text-center text-foreground">
      <div className="h-8 w-8 animate-spin rounded-full border-2 border-border border-t-primary" />
      <p className="max-w-lg break-words font-mono text-xs text-muted-foreground">{status}</p>
      <a href="/auth" className="font-mono text-[10px] text-muted-foreground underline">Back to sign in</a>
    </div>
  );
}
