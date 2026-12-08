import { useEffect, useMemo, useState } from "react";
import { CheckCircle2, Clock, Loader2, Play, XCircle, Ban, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { commandCentreApi } from "@/lib/command-centre-api";

const API = commandCentreApi();
type Task = { id: string; prompt: string; status: string; agent_id?: string; created_at?: string; updated_at?: string; result?: string|null; error?: string|null; mode?: string; reason?: string };

const COLS: { key: string; label: string; statuses: string[] }[] = [
  { key: "queued", label: "Queued", statuses: ["queued", "awaiting_approval"] },
  { key: "running", label: "Running", statuses: ["running", "planning"] },
  { key: "done", label: "Done", statuses: ["completed"] },
  { key: "failed", label: "Failed/Cancelled", statuses: ["failed", "cancelled"] },
];

async function j(method: string, path: string, body?: any) {
  const init: RequestInit = { method, credentials: "include" };
  if (body !== undefined) { init.headers = { "Content-Type": "application/json" }; init.body = JSON.stringify(body); }
  const res = await fetch(`${API}${path}`, init);
  const data = await res.json().catch(()=> ({}));
  if (!res.ok) throw new Error((data as any)?.detail || (data as any)?.error || `Request failed (${res.status})`);
  return data;
}

export function JobsView() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  const load = async () => {
    setLoading(true); setError("");
    try { const d = await j("GET", "/api/tasks"); setTasks(Array.isArray(d) ? d : []); }
    catch (e:any) { setError(e?.message || "Failed to load tasks"); }
    finally { setLoading(false); }
  };
  useEffect(() => { void load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, []);

  const act = async (id: string, action: "cancel" | "approve" | "deny") => {
    setBusy(id+action); setError("");
    try {
      if (action === "cancel") await j("POST", `/api/tasks/${id}/cancel`);
      else await j("POST", `/api/tasks/${id}/approval`, { approved: action === "approve" });
      await load();
    } catch (e:any) { setError(e?.message || "Action failed"); }
    finally { setBusy(""); }
  };

  const grouped = useMemo(() => {
    const by: Record<string, Task[]> = {};
    for (const c of COLS) by[c.key] = [];
    for (const t of tasks) {
      const col = COLS.find(c => c.statuses.includes(t.status))?.key || "queued";
      (by[col] ??= []).push(t);
    }
    for (const k of Object.keys(by)) (by[k] ?? []).sort((a,b)=> String(b.updated_at||b.created_at||"").localeCompare(String(a.updated_at||a.created_at||"")));
    return by;
  }, [tasks]);

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col gap-3 overflow-hidden">
      <div className="border border-border bg-card p-4 flex items-center gap-3">
        <div>
          <div className="font-mono text-[10px] tracking-widest text-muted-foreground">AGENT JOBS</div>
          <div className="text-sm text-muted-foreground">Background agent task queue (Jarvis-style jobs, replacing manual Work tracking).</div>
        </div>
        <div className="ml-auto"><Button variant="outline" size="sm" onClick={()=>void load()} disabled={loading}><RefreshCw size={14} className={loading?"animate-spin":""}/>Refresh</Button></div>
      </div>
      {error && <div className="border border-destructive/30 bg-destructive/5 p-2 text-xs text-destructive">{error}</div>}
      <div className="grid min-h-0 flex-1 gap-3 overflow-auto xl:grid-cols-4">
        {COLS.map(col => (
          <div key={col.key} className="min-h-[240px] min-w-0 border border-border bg-card p-3 flex flex-col">
            <div className="mb-2 flex items-center justify-between font-mono text-[10px] tracking-widest text-muted-foreground">
              <span>{col.label.toUpperCase()}</span>
              <span>{(grouped[col.key]||[]).length}</span>
            </div>
            <div className="space-y-2 overflow-auto min-h-0">
              {(grouped[col.key]||[]).map(t => (
                <div key={t.id} className="rounded-md border border-border bg-background/40 p-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-sm font-medium line-clamp-3">{t.prompt}</div>
                    <span className="shrink-0 rounded border border-border px-1.5 py-0.5 font-mono text-[9px] text-muted-foreground">{t.status}</span>
                  </div>
                  <div className="mt-1 font-mono text-[10px] text-muted-foreground">{t.agent_id || "agent"} {t.mode ? `• ${t.mode}` : ""}</div>
                  {t.reason && <div className="mt-1 text-[11px] text-muted-foreground line-clamp-2">{t.reason}</div>}
                  {t.error && <div className="mt-1 text-[11px] text-destructive line-clamp-3">{t.error}</div>}
                  {t.result && col.key==="done" && <div className="mt-1 text-[11px] text-muted-foreground line-clamp-3">{t.result}</div>}
                  <div className="mt-2 flex flex-wrap gap-1">
                    {t.status === "awaiting_approval" && <>
                      <Button size="sm" variant="outline" onClick={()=>void act(t.id,"approve")} disabled={busy===t.id+"approve"}>Approve</Button>
                      <Button size="sm" variant="outline" onClick={()=>void act(t.id,"deny")} disabled={busy===t.id+"deny"}>Deny</Button>
                    </>}
                    {["queued","running","planning","awaiting_approval"].includes(t.status) && (
                      <Button size="sm" variant="outline" onClick={()=>void act(t.id,"cancel")} disabled={busy===t.id+"cancel"}><Ban size={12}/>Cancel</Button>
                    )}
                  </div>
                </div>
              ))}
              {(grouped[col.key]||[]).length===0 && <div className="text-xs text-muted-foreground p-2">No jobs.</div>}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
