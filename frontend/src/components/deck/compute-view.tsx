import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

const API =
  import.meta.env["VITE_COMMAND_CENTRE_API_URL"] ??
  (import.meta.env.DEV
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? 8001}`
    : window.location.origin);

type Status = {
  kaggle: { configured: boolean; username: string; key_masked: string };
  colab: { active_sessions: number; sessions: { id: string; label: string; last_seen: number; expires_at: number }[] };
  fly: { configured: boolean; token_masked: string };
  railway: { configured: boolean; token_masked: string };
};

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API}${path}`, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!r.ok) throw new Error((await r.text()) || `HTTP ${r.status}`);
  return (await r.json()) as T;
}

const copy = (text: string, label: string) =>
  navigator.clipboard.writeText(text).then(() => toast.success(`${label} copied`)).catch(() => toast.error("Copy failed"));

function Card({ title, kicker, children }: { title: string; kicker: string; children: React.ReactNode }) {
  return (
    <div className="border border-border bg-card p-5">
      <div className="font-mono text-[11px] uppercase tracking-widest text-muted-foreground">{kicker}</div>
      <h2 className="mt-1 text-lg font-semibold">{title}</h2>
      <div className="mt-3 space-y-3 text-sm">{children}</div>
    </div>
  );
}

function Block({ label, text }: { label: string; text: string }) {
  return (
    <div>
      <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">{label}</div>
      <div className="mt-1 flex items-start gap-2">
        <pre className="min-w-0 flex-1 overflow-x-auto border border-border bg-background p-2 font-mono text-[10px] whitespace-pre-wrap">{text}</pre>
        <button onClick={() => copy(text, label)} className="shrink-0 border border-border px-2 py-1 font-mono text-[10px]">copy</button>
      </div>
    </div>
  );
}

function Field({ label, value, onChange, type = "text" }: { label: string; value: string; onChange: (v: string) => void; type?: string }) {
  return (
    <label className="block">
      <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">{label}</div>
      <input value={value} onChange={(e) => onChange(e.target.value)} type={type}
        className="mt-1 w-full border border-border bg-background px-3 py-2 font-mono text-xs" />
    </label>
  );
}

function WakePanel() {
  const [targets, setTargets] = useState<Record<string, any>>({});
  const [name, setName] = useState("PC");
  const [mac, setMac] = useState("");
  const [result, setResult] = useState("");

  const load = useCallback(async () => {
    try { const r = await api<any>("/api/wol/targets"); setTargets(r.targets || {}); }
    catch (e: any) { toast.error(e.message); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const save = async () => {
    try {
      await api("/api/wol/targets", { method: "POST", body: JSON.stringify({ name, mac }) });
      toast.success("Wake target saved"); setMac(""); await load();
    } catch (e: any) { toast.error(e.message); }
  };
  const wake = async (targetName: string, targetMac: string) => {
    try {
      const r = await api<any>("/api/wol/wake", { method: "POST", body: JSON.stringify({ name: targetName, mac: targetMac }) });
      setResult(`Sent to ${r.mac || targetMac} via ${(r.sent_to || []).join(", ")}\n${r.note || ""}`);
      toast.success("Wake packet sent");
    } catch (e: any) { setResult(`Error: ${e.message}`); toast.error(e.message); }
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="Target name" value={name} onChange={setName} />
        <Field label="MAC address" value={mac} onChange={setMac} />
      </div>
      <div className="flex flex-wrap gap-2">
        <button onClick={() => void save()} className="border border-border px-3 py-2 font-mono text-[11px]">SAVE TARGET</button>
      </div>
      {Object.entries(targets).map(([key, val]: any) => (
        <div key={key} className="flex items-center justify-between border border-border p-3">
          <div className="font-mono text-xs">{key} · {val.mac}</div>
          <button onClick={() => void wake(key, "")} className="border border-border px-3 py-2 font-mono text-[11px]">WAKE</button>
        </div>
      ))}
      {mac && <button onClick={() => void wake("", mac)} className="border border-border px-3 py-2 font-mono text-[11px]">WAKE THIS MAC</button>}
      {result && <pre className="whitespace-pre-wrap border border-border bg-background p-2 font-mono text-[10px]">{result}</pre>}
      <div className="text-xs text-muted-foreground">
        The target PC must have WoL enabled in BIOS/UEFI and in its network adapter driver, and must be on the same LAN
        as the sender. Wi-Fi WoL (WoWLAN) is unreliable; use Ethernet where possible.
      </div>
    </div>
  );
}

export function ComputeView() {
  const [open, setOpen] = useState<"kaggle" | "colab" | "fly" | "railway" | "wake">("kaggle");
  const [status, setStatus] = useState<Status | null>(null);
  const [kaggleUser, setKaggleUser] = useState("");
  const [kaggleKey, setKaggleKey] = useState("");
  const [kaggleKernels, setKaggleKernels] = useState<any[]>([]);
  const [colabLabel, setColabLabel] = useState("Colab GPU");
  const [colabSession, setColabSession] = useState<{ session: any; token: string; snippet: string } | null>(null);
  const [colabJobs, setColabJobs] = useState<any[]>([]);
  const [colabCmd, setColabCmd] = useState("nvidia-smi");
  const [flyToken, setFlyToken] = useState("");
  const [railwayToken, setRailwayToken] = useState("");
  const [template, setTemplate] = useState<any>(null);

  const refresh = useCallback(async () => {
    try {
      const s = await api<Status>("/api/compute/status");
      setStatus(s);
      if (!kaggleUser && s.kaggle.username) setKaggleUser(s.kaggle.username);
    } catch (e: any) {
      toast.error(`Compute status: ${e.message}`);
    }
  }, [kaggleUser]);

  useEffect(() => { void refresh(); }, [refresh]);

  const saveKaggle = async () => {
    try {
      await api("/api/compute/kaggle/config", { method: "POST", body: JSON.stringify({ username: kaggleUser, key: kaggleKey }) });
      setKaggleKey("");
      toast.success("Kaggle config saved");
      await refresh();
    } catch (e: any) { toast.error(e.message); }
  };

  const testKaggle = async () => {
    try {
      const r = await api<any>("/api/compute/kaggle/test", { method: "POST" });
      toast.success(`Kaggle connected (${r.sample_count} kernels visible)`);
    } catch (e: any) { toast.error(e.message); }
  };

  const loadKernels = async () => {
    try {
      const r = await api<any>("/api/compute/kaggle/kernels?page_size=20");
      setKaggleKernels(r.kernels || []);
    } catch (e: any) { toast.error(e.message); }
  };

  const createColab = async () => {
    try {
      const r = await api<any>("/api/compute/colab/session", { method: "POST", body: JSON.stringify({ label: colabLabel }) });
      setColabSession(r);
      toast.success("Colab connector session created");
      await refresh();
    } catch (e: any) { toast.error(e.message); }
  };

  const loadColabJobs = async () => {
    if (!colabSession?.session?.id) return;
    try {
      const r = await api<any>(`/api/compute/colab/${colabSession.session.id}/jobs`);
      setColabJobs(r.jobs || []);
    } catch (e: any) { toast.error(e.message); }
  };

  const enqueueColab = async () => {
    if (!colabSession?.session?.id) return;
    try {
      await api(`/api/compute/colab/${colabSession.session.id}/enqueue`, { method: "POST", body: JSON.stringify({ command: colabCmd }) });
      toast.success("Job queued for Colab connector");
      await loadColabJobs();
    } catch (e: any) { toast.error(e.message); }
  };

  const saveProvider = async (provider: "fly" | "railway", token: string) => {
    try {
      await api(`/api/compute/${provider}/config`, { method: "POST", body: JSON.stringify({ token }) });
      toast.success(`${provider} config saved`);
      await refresh();
    } catch (e: any) { toast.error(e.message); }
  };

  const loadTemplate = async (provider: "fly" | "railway") => {
    try {
      const r = await api<any>(`/api/compute/${provider}/template`);
      setTemplate(r);
    } catch (e: any) { toast.error(e.message); }
  };

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
      <div className="border border-border bg-card p-4 text-sm text-muted-foreground">
        External compute integrations. Kaggle uses the Kaggle API for real job/kernel inspection. Colab connects as an
        ephemeral worker while your notebook runs the connector snippet. Fly.io/Railway are best for deploying a real
        always-on Hivedeck agent worker. Credentials are stored locally in <code>.run/compute-providers.json</code>.
      </div>

      <div className="flex flex-wrap gap-2">
        {(["kaggle", "colab", "fly", "railway", "wake"] as const).map((k) => (
          <button key={k} onClick={() => { setOpen(k); setTemplate(null); }}
            className={`border px-4 py-2 font-mono text-[11px] ${open === k ? "bg-foreground text-background" : "border-border"}`}>
            {k === "wake" ? "WAKE PC" : k.toUpperCase()}
          </button>
        ))}
        <button onClick={() => void refresh()} className="ml-auto border border-border px-4 py-2 font-mono text-[11px]">REFRESH</button>
      </div>

      {open === "kaggle" && (
        <Card kicker="GPU / JOBS · API" title="Kaggle">
          <p>Configured: {status?.kaggle.configured ? `yes (${status.kaggle.username}, key ${status.kaggle.key_masked})` : "no"}. Kaggle is best as an on-demand job runner, not a persistent Hivedeck agent.</p>
          <div className="grid gap-3 md:grid-cols-2">
            <Field label="Kaggle username" value={kaggleUser} onChange={setKaggleUser} />
            <Field label="Kaggle API key" value={kaggleKey} onChange={setKaggleKey} type="password" />
          </div>
          <div className="flex flex-wrap gap-2">
            <button onClick={() => void saveKaggle()} className="border border-border px-3 py-2 font-mono text-[11px]">SAVE</button>
            <button onClick={() => void testKaggle()} className="border border-border px-3 py-2 font-mono text-[11px]">TEST CONNECTION</button>
            <button onClick={() => void loadKernels()} className="border border-border px-3 py-2 font-mono text-[11px]">LIST KERNELS</button>
          </div>
          {kaggleKernels.length > 0 && (
            <div className="border border-border bg-background p-2 font-mono text-[10px]">
              {kaggleKernels.slice(0, 20).map((k: any, i: number) => (
                <div key={i} className="border-b border-border/50 py-1 last:border-b-0">
                  {(k.ref || k.title || JSON.stringify(k)).toString().slice(0, 140)}
                </div>
              ))}
            </div>
          )}
          <Block label="Kaggle API token source" text="https://www.kaggle.com/settings/account -> Create Legacy API Key (kaggle.json)" />
        </Card>
      )}

      {open === "colab" && (
        <Card kicker="EPHEMERAL WORKER · CONNECTOR" title="Google Colab">
          <p>Colab has no official remote-control API. This creates a Hivedeck connector session: run the snippet in Colab and it becomes a connected worker while the cell is running. It polls for commands you enqueue here.</p>
          <div className="flex flex-wrap gap-2 items-end">
            <div className="flex-1 min-w-48"><Field label="Session label" value={colabLabel} onChange={setColabLabel} /></div>
            <button onClick={() => void createColab()} className="border border-border px-3 py-2 font-mono text-[11px]">CREATE CONNECTOR SESSION</button>
          </div>
          {colabSession && (
            <>
              <Block label="Run this in a Colab cell" text={colabSession.snippet} />
              <div className="border border-border p-3">
                <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Enqueue command to connected Colab session</div>
                <div className="mt-2 flex gap-2">
                  <input value={colabCmd} onChange={(e) => setColabCmd(e.target.value)} className="flex-1 border border-border bg-background px-3 py-2 font-mono text-xs" />
                  <button onClick={() => void enqueueColab()} className="border border-border px-3 py-2 font-mono text-[11px]">ENQUEUE</button>
                  <button onClick={() => void loadColabJobs()} className="border border-border px-3 py-2 font-mono text-[11px]">REFRESH JOBS</button>
                </div>
                {colabJobs.length > 0 && (
                  <div className="mt-2 space-y-2">
                    {colabJobs.map((j) => (
                      <div key={j.id} className="border border-border bg-background p-2 font-mono text-[10px]">
                        <div>{j.id} · {j.status} · {j.command}</div>
                        {j.output && <pre className="mt-1 whitespace-pre-wrap text-muted-foreground">{j.output}</pre>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
          <div className="text-xs text-muted-foreground">Active sessions: {status?.colab.active_sessions ?? 0}</div>
        </Card>
      )}

      {open === "fly" && (
        <Card kicker="REAL WORKER · DEPLOY" title="Fly.io">
          <p>Best fit for a real remote Hivedeck worker. Deploy the hub agent as a service and pair it to the hub. Fly machines can sleep on free/small plans; keep EC2 as primary.</p>
          <Field label="Fly API token (optional, for future automation)" value={flyToken} onChange={setFlyToken} type="password" />
          <div className="flex flex-wrap gap-2">
            <button onClick={() => void saveProvider("fly", flyToken)} className="border border-border px-3 py-2 font-mono text-[11px]">SAVE TOKEN</button>
            <button onClick={() => void loadTemplate("fly")} className="border border-border px-3 py-2 font-mono text-[11px]">LOAD DEPLOY TEMPLATE</button>
          </div>
          {template?.provider === "fly" && (
            <>
              <p className="text-xs text-muted-foreground">{template.summary}</p>
              {template.steps?.map((s: string, i: number) => <div key={i} className="font-mono text-[10px]">{i + 1}. {s}</div>)}
              {template.files && Object.entries(template.files).map(([name, content]) => <Block key={name} label={name} text={String(content)} />)}
              <div className="text-xs text-muted-foreground">{template.note}</div>
            </>
          )}
        </Card>
      )}

      {open === "railway" && (
        <Card kicker="REAL WORKER · DEPLOY" title="Railway">
          <p>Deploy a lightweight Hivedeck agent worker on Railway. Good for a backup/remote worker; watch sleep/resource limits.</p>
          <Field label="Railway API token (optional, for future automation)" value={railwayToken} onChange={setRailwayToken} type="password" />
          <div className="flex flex-wrap gap-2">
            <button onClick={() => void saveProvider("railway", railwayToken)} className="border border-border px-3 py-2 font-mono text-[11px]">SAVE TOKEN</button>
            <button onClick={() => void loadTemplate("railway")} className="border border-border px-3 py-2 font-mono text-[11px]">LOAD DEPLOY TEMPLATE</button>
          </div>
          {template?.provider === "railway" && (
            <>
              <p className="text-xs text-muted-foreground">{template.summary}</p>
              {template.steps?.map((s: string, i: number) => <div key={i} className="font-mono text-[10px]">{i + 1}. {s}</div>)}
              <div className="text-xs text-muted-foreground">{template.note}</div>
            </>
          )}
        </Card>
      )}
      {open === "wake" && (
        <Card kicker="WAKE-ON-LAN · REMOTE POWER" title="Wake PC">
          <p className="text-xs text-muted-foreground">
            Sends a magic packet from the Hivedeck host. This only works when the sender is on the same physical LAN as
            the sleeping PC. Your EC2 hub is not on that LAN, so you need an always-on device at home running the sender.
          </p>
          <WakePanel />
        </Card>
      )}
    </section>
  );
}