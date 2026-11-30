import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { supabase } from "@/integrations/supabase/client";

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
        let session = null;

        const code = query.get("code");
        if (code) {
          const result = await supabase.auth.exchangeCodeForSession(code);
          if (result.error) throw result.error;
          session = result.data.session;
        } else {
          const accessToken = hash.get("access_token");
          const refreshToken = hash.get("refresh_token");
          if (accessToken && refreshToken) {
            const result = await supabase.auth.setSession({ access_token: accessToken, refresh_token: refreshToken });
            if (result.error) throw result.error;
            session = result.data.session;
          } else {
            const result = await supabase.auth.getSession();
            session = result.data.session;
          }
        }

        const token = session?.access_token;
        if (!token) throw new Error("No Supabase session was returned");

        const response = await fetch("/auth/session", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ access_token: token }),
        });
        if (!response.ok) throw new Error("Could not create the Hivedeck session");
        if (alive) window.location.replace("/");
      } catch (e) {
        if (alive) {
          setStatus(e instanceof Error ? e.message : "Google sign-in failed");
          window.setTimeout(() => window.location.replace("/auth"), 2500);
        }
      }
    };
    void finish();
    return () => { alive = false; };
  }, []);

  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-background p-6 text-center text-foreground">
      <div className="h-8 w-8 animate-spin rounded-full border-2 border-border border-t-primary" />
      <p className="font-mono text-xs text-muted-foreground">{status}</p>
    </div>
  );
}
