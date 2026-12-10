import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { SignIn, useAuth } from "@clerk/tanstack-react-start";

export const Route = createFileRoute("/invite")({
  head: () => ({
    meta: [
      { title: "Join Hivedeck" },
      { name: "description", content: "Create an account and pair this device with your Hivedeck command centre." },
    ],
  }),
  component: InvitePage,
});

import { commandCentreApi } from "@/lib/command-centre-api";

const API = commandCentreApi();

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API}${path}`, init);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d?.error || d?.msg || `Request failed (${r.status})`);
  return d as T;
}

function InvitePage() {
  const params = new URLSearchParams(typeof window === "undefined" ? "" : window.location.search);
  const code = (params.get("code") || "").trim();
  const { isLoaded, isSignedIn } = useAuth();
  const [invite, setInvite] = useState<{ expires_at?: string; machine_label?: string } | null>(null);
  const [os, setOs] = useState<"windows" | "linux">("windows");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!code) return;
    call<{ expires_at?: string; machine_label?: string }>("/api/invite/" + encodeURIComponent(code))
      .then(setInvite)
      .catch((e) => setError(e instanceof Error ? e.message : "Invite unavailable"));
  }, [code]);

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
          {isSignedIn ? "Your account is ready. Pair this device below." : "Create or sign in to your account to reveal the pairing code and install command."}
        </p>

        {expiry && <p className="mt-3 font-mono text-[10px] text-muted-foreground">Invite expires: {expiry}</p>}
        {error && <div role="alert" className="mt-3 border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">{error}</div>}

        {isLoaded && !isSignedIn && (
          <div className="mt-5 flex justify-center">
            <SignIn />
          </div>
        )}

        {isSignedIn && (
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
