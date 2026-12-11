import { useEffect, useState } from "react";
import { Check, Copy, Link2, LogOut, RefreshCw, UserRound } from "lucide-react";
import { supabase } from "@/integrations/supabase/client";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";

const PUBLIC_APP_ORIGIN = "https://deck.hivedeck.online";

export function UserMenu() {
  const [email, setEmail] = useState("");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviteEmail, setInviteEmail] = useState("rohanmg21@gmail.com");
  const [inviteUrl, setInviteUrl] = useState("");
  const [inviteError, setInviteError] = useState("");
  const [inviteCopied, setInviteCopied] = useState(false);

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

  const createInvite = async () => {
    if (["localhost", "127.0.0.1", "::1"].includes(window.location.hostname)) {
      setInviteError(`Open the live deck at ${PUBLIC_APP_ORIGIN} to create a shareable invite. A localhost invite is stored only on this machine.`);
      return;
    }
    setBusy(true);
    setInviteError("");
    try {
      const response = await fetch("/auth/invites", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: inviteEmail }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || `Could not create invite (${response.status})`);
      const url = new URL("/auth", window.location.origin);
      url.searchParams.set("invite", data.token);
      setInviteUrl(url.toString());
      setInviteCopied(false);
    } catch (error) {
      setInviteError(error instanceof Error ? error.message : "Could not create invite");
    } finally {
      setBusy(false);
    }
  };

  const copyInvite = async () => {
    try {
      await navigator.clipboard.writeText(inviteUrl);
      setInviteError("");
      setInviteCopied(true);
    } catch {
      setInviteError("Copy failed. Select and copy the link below.");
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
            {email.toLowerCase() === "thechris241103@gmail.com" && <button onClick={() => { setOpen(false); setInviteOpen(true); setInviteUrl(""); setInviteError(""); }}
              className="flex h-11 w-full items-center gap-2 border border-border px-3 text-xs">
              <Link2 /> Invite account
            </button>}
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
      <Dialog open={inviteOpen} onOpenChange={setInviteOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Invite someone to Hivedeck</DialogTitle>
            <DialogDescription>This grants access to your Hivedeck and only works for this Google email. It expires in 7 days.</DialogDescription>
          </DialogHeader>
          <label className="space-y-2 text-sm">
            <span>Google email</span>
            <Input type="email" value={inviteEmail} onChange={(event) => setInviteEmail(event.target.value)} placeholder="friend@example.com" />
          </label>
          {inviteError && <p role="alert" className="text-sm text-destructive">{inviteError}</p>}
          {inviteUrl && <div className="flex gap-2">
            <Input aria-label="Invitation link" readOnly value={inviteUrl} />
            <Button type="button" variant="secondary" size="icon" aria-label="Copy invitation link" onClick={() => void copyInvite()}><Copy /></Button>
          </div>}
          <div className="flex justify-end">
            {inviteUrl ? <Button type="button" onClick={() => void copyInvite()}>{inviteCopied ? <Check /> : <Copy />}{inviteCopied ? "Copied" : "Copy link"}</Button> : <Button type="button" disabled={busy || !inviteEmail.trim()} onClick={() => void createInvite()}>{busy ? "Creating…" : "Create invite link"}</Button>}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
