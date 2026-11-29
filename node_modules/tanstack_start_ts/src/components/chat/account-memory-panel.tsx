import { useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { listAccountMemories, saveAccountMemory, forgetAccountMemory } from "@/lib/account-memory";

export function AccountMemoryPanel({ threadId }: { threadId: string | undefined }) {
  const [items, setItems] = useState<Awaited<ReturnType<typeof listAccountMemories>>>([]);
  const [name, setName] = useState("");
  const [content, setContent] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function refresh() { setItems(await listAccountMemories()); }
  useEffect(() => { void refresh().catch((e) => setError(String(e.message))); }, []);
  async function save() {
    setBusy(true); setError("");
    try { await saveAccountMemory(name, content, threadId ?? null); await refresh(); setName(""); setContent(""); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not save memory"); }
    finally { setBusy(false); }
  }
  return <div className="space-y-3 border-t border-border pt-4">
    <h3 className="font-mono text-sm uppercase">Account memory</h3>
    {items.map((item) => <div key={item.id} className="flex items-start gap-3 border-b border-border py-3">
      <div className="min-w-0 flex-1"><div className="font-mono text-xs text-primary">{item.memory_key}</div><p className="break-words text-sm">{item.content}</p></div>
      <Button variant="ghost" size="icon" aria-label={`Forget ${item.memory_key}`} disabled={busy} onClick={async () => { setBusy(true); try { await forgetAccountMemory(item.id); await refresh(); } catch(e) { setError(e instanceof Error ? e.message : "Could not forget memory"); } finally { setBusy(false); } }}><Trash2 size={16}/></Button>
    </div>)}
    <input aria-label="Memory name" placeholder="Memory name" value={name} onChange={(e) => setName(e.target.value)} className="h-11 w-full border border-border bg-background px-3" />
    <textarea aria-label="Memory content" placeholder="Remember…" value={content} onChange={(e) => setContent(e.target.value)} className="min-h-20 w-full border border-border bg-background p-3" />
    <Button className="h-11 rounded-none" disabled={busy || !name.trim() || !content.trim()} onClick={() => void save()}>Save memory</Button>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
  </div>;
}
