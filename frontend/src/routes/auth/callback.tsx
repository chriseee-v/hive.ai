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
        // Supabase handles both fragment (implicit) and ?code (PKCE) callbacks.
        const { data, error } = await supabase.auth.exchangeCodeForSession(window.location.href);
        if (error) throw error;
        const token = data.session?.access_token;
        if (!token) throw new Error("No session was returned by Supabase");

        await fetch("/auth/session", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ access_token: token }),
        });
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
