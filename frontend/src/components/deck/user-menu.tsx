import { useEffect, useState } from "react";
import { LogOut, RefreshCw, UserRound } from "lucide-react";
import { supabase } from "@/integrations/supabase/client";
import { Button } from "@/components/ui/button";

export function UserMenu() {
  const [email, setEmail] = useState("");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    supabase.auth.getUser().then(({ data }) => {
      if (alive) setEmail(data.user?.email || "");
    }).catch(() => {});
    return () => { alive = false; };
  }, []);

  const signOut = async () => {
    setBusy(true);
    try {
      await supabase.auth.signOut();
      await fetch("/auth/logout");
      window.location.replace("/auth");
    } finally {
      setBusy(false);
    }
  };

  const switchAccount = async () => {
    setBusy(true);
    try {
      await supabase.auth.signOut();
      await fetch("/auth/logout");
      const { error } = await supabase.auth.signInWithOAuth({
        provider: "google",
        options: {
          redirectTo: window.location.origin + "/auth/callback",
          queryParams: { prompt: "select_account" },
        },
      });
      if (error) throw error;
    } catch {
      window.location.replace("/auth");
    }
  };

  return (
    <div className="relative">
      <Button variant="ghost" size="icon" className="h-11 w-11 shrink-0 rounded-full"
        aria-label="Account menu" title={email || "Account"} onClick={() => setOpen(!open)}>
        <UserRound />
      </Button>
      {open && (
        <>
          <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />
          <div className="absolute right-0 top-12 z-50 w-64 space-y-2 border border-border bg-popover p-3 shadow-xl">
            <p className="truncate font-mono text-[11px] text-muted-foreground" title={email}>
              {email || "Signed in"}
            </p>
            <button disabled={busy} onClick={() => void switchAccount()}
              className="flex h-11 w-full items-center gap-2 border border-border px-3 text-xs disabled:opacity-40">
              <RefreshCw /> Switch account
            </button>
            <button disabled={busy} onClick={() => void signOut()}
              className="flex h-11 w-full items-center gap-2 border border-border px-3 text-xs text-destructive disabled:opacity-40">
              <LogOut /> Sign out
            </button>
          </div>
        </>
      )}
    </div>
  );
}
