import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { toast } from "sonner";

export const Route = createFileRoute("/invite")({
  head: () => ({
    meta: [
      { title: "Join Hivedeck" },
      { name: "description", content: "Pair this device with your Hivedeck command centre." },
    ],
  }),
  component: InvitePage,
});

function InvitePage() {
  const params = new URLSearchParams(typeof window === "undefined" ? "" : window.location.search);
  const code = (params.get("code") || "").trim();
  const [os, setOs] = useState<"windows" | "linux">("windows");

  const command = os === "windows"
    ? `$env:HIVEDECK_PAIRING_CODE = '${code}'\nirm https://raw.githubusercontent.com/chriseee-v/hive.ai/main/installer/join.ps1 | iex`
    : `export HIVEDECK_PAIRING_CODE='${code}'\ncurl -fsSL https://raw.githubusercontent.com/chriseee-v/hive.ai/main/installer/join.sh | bash`;

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-10 text-foreground">
      <div className="w-full max-w-2xl border border-border bg-card p-6">
        <div className="font-mono text-[11px] uppercase tracking-widest text-muted-foreground">HIVEDECK · DEVICE INVITE</div>
        <h1 className="mt-2 text-3xl font-semibold">Join this Hivedeck</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          This invite pairs a new machine with the Hivedeck hub. Run the command below on the device you want to add.
        </p>

        {code ? (
          <>
            <div className="mt-5 border border-border bg-background p-4">
              <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Pairing code</div>
              <code className="mt-1 block break-all text-lg">{code}</code>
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
            <button
              onClick={() => navigator.clipboard.writeText(command).then(() => toast.success("Command copied")).catch(() => toast.error("Copy failed"))}
              className="mt-3 border border-border px-4 py-2 font-mono text-[11px]"
            >
              Copy command
            </button>

            <p className="mt-5 text-xs text-muted-foreground">
              After installation, the device appears in the Machines map. You can also install the Hivedeck MCP server from that device with:
            </p>
            <pre className="mt-2 overflow-x-auto border border-border bg-background p-3 font-mono text-[10px]">
              {os === "windows"
                ? `irm https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/install-mcp.ps1 | iex`
                : `curl -fsSL https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/install-mcp.sh | bash`}
            </pre>
          </>
        ) : (
          <p className="mt-5 border border-destructive/50 bg-destructive/10 p-4 text-sm text-destructive">
            This invite is missing a pairing code. Ask for a fresh invite link from the Connect tab.
          </p>
        )}
      </div>
    </div>
  );
}
