import { useEffect, useState } from "react";
import { Bot, LoaderCircle, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { agentBuildRequest, type AgentBuildInput } from "@/lib/agent-build";
import { supabase } from "@/integrations/supabase/client";

export function AgentBuilder({ api, open, onOpenChange }: { api: string; open: boolean; onOpenChange: (open: boolean) => void }) {
  const [form, setForm] = useState<AgentBuildInput>({ name: "", description: "", instructions: "", provider: "opencode", model: "", machine_id: "local", tools: [] });
  const [machines, setMachines] = useState<{ id: string; name: string }[]>([]);
  const [tools, setTools] = useState<{ name: string }[]>([]);
  const [loadingCatalog, setLoadingCatalog] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<{ id: string; status: string } | null>(null);
  const apiInit = async (): Promise<RequestInit> => {
    const { data } = await supabase.auth.getSession();
    const token = data.session?.access_token
      ?? window.localStorage.getItem("command-centre-remote-token")
      ?? window.sessionStorage.getItem("command-centre-remote-token");
    return {
      credentials: "include",
      ...(token ? { headers: { Authorization: `Bearer ${token}` } } : {}),
    };
  };
  useEffect(() => {
    if (!open) return;
    let alive = true;
    const load = async () => {
      setLoadingCatalog(true);
      try {
        setError("");
        const init = await apiInit();
        const [machineResponse, toolResponse] = await Promise.all([
          fetch(`${api}/api/machines`, init),
          fetch(`${api}/api/tools`, init),
        ]);
        if (!machineResponse.ok || !toolResponse.ok) {
          const failed = !machineResponse.ok ? machineResponse : toolResponse;
          const body = await failed.json().catch(() => ({}));
          throw new Error(typeof body.detail === "string" ? body.detail : `Could not load agent tools (${failed.status}). Pair this browser with Command Centre and try again.`);
        }
        const [m, t] = await Promise.all([machineResponse.json(), toolResponse.json()]);
        const catalog = Array.isArray(t) ? t : Array.isArray(t.tools) ? t.tools : [];
        if (alive) { setMachines(Array.isArray(m.machines) ? m.machines : []); setTools(catalog.filter((tool: unknown): tool is { name: string } => typeof tool === "object" && tool !== null && "name" in tool && typeof tool.name === "string")); }
      } catch (reason) { if (alive) setError(reason instanceof Error ? reason.message : "Machines and tools are unavailable. Connect your Command Centre before building."); }
      finally { if (alive) setLoadingCatalog(false); }
    };
    void load(); return () => { alive = false; };
  }, [open, api]);
  const field = "h-11 w-full rounded-md border border-border bg-background px-3 text-sm outline-none focus:border-primary";
  return <Dialog open={open} onOpenChange={onOpenChange}><DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-xl"><DialogHeader><DialogTitle className="flex items-center gap-2"><Bot />Build an agent</DialogTitle><DialogDescription>Agent specification</DialogDescription></DialogHeader>
    <form className="space-y-4" onSubmit={async (event) => {
      event.preventDefault(); setError(""); setResult(null);
      try {
        const payload = agentBuildRequest(form); setBusy(true);
        const init = await apiInit();
        const headers = new Headers(init.headers);
        headers.set("Content-Type", "application/json");
        const response = await fetch(`${api}/api/agents/build`, { ...init, method: "POST", headers, body: JSON.stringify(payload) });
        if (response.status === 404 || response.status === 405) throw new Error("Your Command Centre does not support agent building yet. The build specification is ready, but its build endpoint must be added.");
        const value = await response.json();
        if (!response.ok) throw new Error(typeof value.detail === "string" ? value.detail : "Agent build was not accepted.");
        const id = value.id ?? value.task_id;
        if (typeof id !== "string" || typeof value.status !== "string") throw new Error("The build service returned an invalid receipt.");
        setResult({ id, status: value.status });
        try {
          await fetch(`${api}/api/agents/${encodeURIComponent(id)}/start`, { ...init, method: "POST" });
          window.dispatchEvent(new Event("hivedeck:agents-changed"));
        } catch { /* the agent can still be started from its Swarm card */ }

      } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not submit agent build."); } finally { setBusy(false); }
    }}>
      <label className="block space-y-2 text-xs">Agent name<Input required aria-label="Agent name" maxLength={80} className="h-11" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
      <label className="block space-y-2 text-xs">Purpose<Input required aria-label="Agent purpose" maxLength={500} className="h-11" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></label>
      <label className="block space-y-2 text-xs">Instructions<textarea required aria-label="Agent instructions" maxLength={8000} value={form.instructions} onChange={(e) => setForm({ ...form, instructions: e.target.value })} className={`${field} min-h-28 py-3`} /></label>
      <div className="grid gap-3 sm:grid-cols-2"><label className="space-y-2 text-xs">Provider<select aria-label="Agent provider" className={field} value={form.provider} onChange={(e) => setForm({ ...form, provider: e.target.value as AgentBuildInput["provider"] })}>{["ollama", "codex", "claude", "opencode"].map((p) => <option key={p}>{p}</option>)}</select></label><label className="space-y-2 text-xs">Model<Input aria-label="Agent model" value={form.model} className="h-11" placeholder="Provider default" maxLength={120} onChange={(e) => setForm({ ...form, model: e.target.value })} /></label></div>
      <label className="block space-y-2 text-xs">Target machine<select required aria-label="Target machine" className={field} value={form.machine_id} onChange={(e) => setForm({ ...form, machine_id: e.target.value })}><option value="local">hivedeck · this instance (EC2)</option>{machines.map((m) => <option value={m.id} key={m.id}>{m.name}</option>)}</select></label>
      <fieldset className="space-y-2"><legend className="mb-2 text-xs">Allowed tools</legend><div className="grid max-h-40 gap-1 overflow-y-auto sm:grid-cols-2">{tools.map((tool) => <label key={tool.name} className="flex min-h-11 items-center gap-2 rounded-md border border-border px-3 text-xs"><input type="checkbox" checked={form.tools.includes(tool.name)} onChange={(e) => setForm({ ...form, tools: e.target.checked ? [...form.tools, tool.name] : form.tools.filter((t) => t !== tool.name) })} /><span className="truncate">{tool.name}</span></label>)}</div>{loadingCatalog ? <p className="text-xs text-muted-foreground">Loading tools from this instance…</p> : !tools.length && <p className="text-xs text-muted-foreground">This instance returned no available Command Centre tools.</p>}</fieldset>
      <p className="font-mono text-[10px] text-muted-foreground">INITIAL STATE: DISABLED · APPROVAL REQUIRED · START FROM THE SWARM CARD</p>
      {error && <p role="alert" className="border border-border bg-secondary p-3 text-sm">{error}</p>}
      {result && <div role="status" className="border border-border p-3 text-sm"><p>Build request: {result.status}</p><p className="mt-1 break-all font-mono text-xs text-muted-foreground">{result.id}</p></div>}
      <div className="flex justify-end gap-2"><Button type="button" variant="outline" className="h-11" onClick={() => onOpenChange(false)}>Close</Button><Button type="submit" className="h-11" disabled={busy || !machines.length}>{busy ? <LoaderCircle className="animate-spin" /> : <Plus />}{busy ? "Submitting…" : "Build agent"}</Button></div>
    </form>
  </DialogContent></Dialog>;
}
