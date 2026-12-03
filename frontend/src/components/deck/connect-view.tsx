import { useCallback, useEffect, useState, type FormEvent } from "react";
import { toast } from "sonner";
import { commandCentreApi } from "@/lib/command-centre-api";

const API = commandCentreApi();

type ShareInfo = {
  public_url: string;
  tailnet_url: string;
  password_configured: boolean;
  login_user: string;
  login_url: string;
  share_url: string;
};

type Host = { ip: string; mac: string; name: string; type: string };

type ScanResult = {
  hosts: Host[];
  subnets: string[];
  scanned: number;
  at: number;
  error?: string;
};

type Invite = {
  code: string;
  url: string;
  expires_at?: string;
  qr: string;
  commands: { windows: string; linux: string };
};

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API}${path}`, init);
  const data = (await r.json().catch(() => ({}))) as { detail?: string; error?: string };
  if (!r.ok) throw new Error(data?.detail || data?.error || `Request failed (${r.status})`);
  return data as T;
}

const post = <T,>(path: string, body: unknown) =>
  call<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

function copy(text: string, label: string) {
  navigator.clipboard.writeText(text).then(() => toast.success(`${label} copied`)).catch(() => toast.error("Copy failed"));
}

function downloadWindowsSetup(code: string) {
  const script = `$ErrorActionPreference = 'Stop'\n$env:HIVEDECK_PAIRING_CODE = '${code.replaceAll("'", "''")}'\nirm https://raw.githubusercontent.com/chriseee-v/hive.ai/main/installer/join.ps1 | iex\n`;
  const url = URL.createObjectURL(new Blob([script], { type: "text/plain" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "hivedeck-setup.ps1";
  link.click();
  URL.revokeObjectURL(url);
  toast.success("Windows setup script downloaded");
}

function localUrl(path = "") {
  if (typeof window === "undefined") return path;
  return `${window.location.origin}${path}`;
}

function localInviteUrl(code: string) {
  return localUrl(`/invite?code=${encodeURIComponent(code)}`);
}

function QR({ src, caption }: { src: string; caption: string }) {
  return (
    <div className="flex flex-col items-center gap-2">
      <div className="bg-white p-3">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={src} alt="QR code" className="h-44 w-44" />
      </div>
      <span className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">{caption}</span>
    </div>
  );
}

export function ConnectView() {
  const [info, setInfo] = useState<ShareInfo | null>(null);
  const [deckQR, setDeckQR] = useState("");
  const [scan, setScan] = useState<ScanResult | null>(null);
  const [scanning, setScanning] = useState(false);
  const [invite, setInvite] = useState<Invite | null>(null);
  const [inviting, setInviting] = useState(false);
  const [inviteQR, setInviteQR] = useState("");
  const [minutes, setMinutes] = useState(1440);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const data = await call<ShareInfo>("/api/share/info");
        if (alive) setInfo(data);
        if (alive) {
          const qr = await call<{ qr: string }>("/api/share/qr?text=" + encodeURIComponent(localUrl("/")));
          if (alive) setDeckQR(qr.qr);
        }
      } catch (e) {
        if (alive) setError(e instanceof Error ? e.message : "Share info unavailable");
      }
    })();
    return () => { alive = false; };
  }, []);

  const runScan = async () => {
    setScanning(true);
    setError(null);
    try {
      const result = await post<ScanResult>("/api/network/scan", {});
      setScan(result);
      if (result.error) toast.error(result.error);
      else toast.success(`${result.hosts.length} device(s) found`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Network scan failed");
    } finally {
      setScanning(false);
    }
  };

  const createInvite = async (event?: FormEvent) => {
    event?.preventDefault();
    setInviting(true);
    setError(null);
    try {
      const result = await post<Invite>("/api/invite/create", { expires_minutes: minutes });
      setInvite(result);
      if (result.qr) setInviteQR(result.qr);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not create invite");
    } finally {
      setInviting(false);
    }
  };

  // Generate a QR for the invite URL once we have it
  useEffect(() => {
    let alive = true;
    if (invite?.url) {
      call<{ qr: string }>("/api/share/qr?text=" + encodeURIComponent(localInviteUrl(invite.code)))
        .then((d) => { if (alive) setInviteQR(d.qr); })
        .catch(() => {});
    }
    return () => { alive = false; };
  }, [invite?.url]);

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
      {error && <div role="alert" className="border border-destructive/50 bg-destructive/10 p-3 text-sm text-destructive">{error}</div>}

      <div className="grid gap-4 lg:grid-cols-2">
        {/* QR share card */}
        <div className="border border-border bg-card p-5">
          <div className="font-mono text-[11px] uppercase tracking-widest text-muted-foreground">SHARE THIS DECK</div>
          <p className="mt-1 text-sm text-muted-foreground">Scan from any device to open Hivedeck in its browser.</p>
          <div className="mt-4 flex flex-wrap items-center gap-6">
            {deckQR ? <QR src={deckQR} caption="scan to open" /> : <div className="h-44 w-44 animate-pulse bg-muted" />}
            <div className="min-w-0 flex-1 space-y-3">
              <div>
                <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Local LAN URL</div>
                <div className="flex items-center gap-2">
                  <code className="min-w-0 flex-1 truncate text-xs">{localUrl("/")}</code>
                  <button onClick={() => copy(localUrl("/"), "URL")} className="shrink-0 border border-border px-2 py-1 font-mono text-[10px]">copy</button>
                </div>
              </div>
              <div>
                <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Tailnet URL</div>
                <code className="block truncate text-xs">{info?.tailnet_url || "—"}</code>
              </div>
              <div>
                <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Login</div>
                <code className="block text-xs">{info?.login_user || "chris.hive"} · {info?.password_configured ? "password set" : "no password"}</code>
                <p className="mt-1 text-[11px] text-muted-foreground">The public link asks for the deck password set on EC2.</p>
              </div>
            </div>
          </div>
        </div>

        {/* Network scan card */}
        <div className="border border-border bg-card p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="font-mono text-[11px] uppercase tracking-widest text-muted-foreground">DEVICES ON THIS WIFI</div>
              <p className="mt-1 text-sm text-muted-foreground">Scanned by the Windows agent on your local network.</p>
            </div>
            <button onClick={() => void runScan()} disabled={scanning} className="border border-border px-3 py-2 font-mono text-[11px] disabled:opacity-40">
              {scanning ? "Scanning…" : "Scan network"}
            </button>
          </div>
          {scan && (
            <>
              <p className="mt-3 font-mono text-[10px] text-muted-foreground">
                {scan.scanned} addresses checked · {scan.subnets.join(", ")} · {new Date(scan.at * 1000).toLocaleTimeString()}
              </p>
              <div className="mt-3 max-h-64 space-y-1 overflow-y-auto">
                {scan.hosts.map((host) => (
                  <div key={host.ip} className="flex flex-wrap items-center gap-2 border border-border bg-background px-3 py-2 font-mono text-[11px]">
                    <span className="text-foreground">{host.name || host.ip}</span>
                    {host.name && <span className="text-muted-foreground">{host.ip}</span>}
                    {host.mac && <span className="text-muted-foreground">{host.mac}</span>}
                    <button onClick={() => { setMinutes(1440); void createInvite(); }} className="ml-auto border border-border px-2 py-1 text-[10px]">invite</button>
                  </div>
                ))}
                {!scan.hosts.length && <p className="text-sm text-muted-foreground">No devices responded.</p>}
              </div>
            </>
          )}
          {!scan && <p className="mt-4 text-sm text-muted-foreground">Run a scan to see phones, laptops and other devices on the network.</p>}
        </div>
      </div>

      {/* Invite card */}
      <div className="border border-border bg-card p-5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <div className="font-mono text-[11px] uppercase tracking-widest text-muted-foreground">DEVICE INVITE</div>
            <p className="mt-1 text-sm text-muted-foreground">Creates a one-time pairing code so another device can join Hivedeck.</p>
          </div>
          <form onSubmit={createInvite} className="flex items-center gap-2">
            <select value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} className="border border-border bg-background px-2 py-2 font-mono text-[11px]">
              <option value={60}>1 hour</option>
              <option value={360}>6 hours</option>
              <option value={1440}>24 hours</option>
            </select>
            <button type="submit" disabled={inviting} className="border border-border px-3 py-2 font-mono text-[11px] disabled:opacity-40">
              {inviting ? "Creating…" : "Create invite"}
            </button>
          </form>
        </div>

        {invite && (
          <div className="mt-4 grid gap-5 lg:grid-cols-[180px_1fr]">
            {inviteQR ? <QR src={inviteQR} caption="invite QR" /> : <div className="h-44 w-44 animate-pulse bg-muted" />}
            <div className="min-w-0 space-y-3">
              <div>
                <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Invite link</div>
                <div className="flex items-center gap-2">
                  <code className="min-w-0 flex-1 truncate text-xs">{localInviteUrl(invite.code)}</code>
                  <button onClick={() => copy(localInviteUrl(invite.code), "Invite link")} className="border border-border px-2 py-1 font-mono text-[10px]">copy</button>
                </div>
              </div>
              <div>
                <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Pairing code</div>
                <div className="flex items-center gap-2">
                  <code className="text-sm">{invite.code}</code>
                  <button onClick={() => copy(invite.code, "Pairing code")} className="border border-border px-2 py-1 font-mono text-[10px]">copy</button>
                  <button onClick={() => downloadWindowsSetup(invite.code)} className="border border-border px-2 py-1 font-mono text-[10px]">download Windows setup</button>
                </div>
                {invite.expires_at && <p className="mt-1 text-[11px] text-muted-foreground">Expires {String(invite.expires_at).slice(0, 16).replace("T", " ")}</p>}
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                <div>
                  <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">windows</div>
                  <button onClick={() => downloadWindowsSetup(invite.code)} className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-[11px] hover:bg-muted/40">Download Windows setup</button>
                  <p className="mt-1 text-[10px] text-muted-foreground">Downloads a .ps1 that sets the pairing code and runs the installer.</p>
                </div>
                <div>
                  <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">linux</div>
                  <pre className="mt-1 overflow-x-auto border border-border bg-background p-2 font-mono text-[10px] whitespace-pre-wrap">{invite.commands.linux}</pre>
                  <button onClick={() => copy(invite.commands.linux, "linux command")} className="mt-1 border border-border px-2 py-1 font-mono text-[10px]">copy</button>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
