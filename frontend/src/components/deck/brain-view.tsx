import { useEffect, useMemo, useState } from "react";
import { Brain, BookOpen, FileText, Network, Plus, RefreshCw, Search, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { commandCentreApi } from "@/lib/command-centre-api";

const API = commandCentreApi();

type Fact = { id: string; text: string; kind: string; source: string; tags?: string[]; created_at?: string };
type Note = { id: string; area: string; title: string; snippet?: string; content?: string; updated_at?: number };

async function j(method: string, path: string, body?: any) {
  const init: RequestInit = { method, credentials: "include" };
  if (body !== undefined) {
    init.headers = { "Content-Type": "application/json" };
    init.body = JSON.stringify(body);
  }
  const res = await fetch(`${API}${path}`, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((data as any)?.detail || (data as any)?.error || `Request failed (${res.status})`);
  return data;
}

export function BrainView() {
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [brain, setBrain] = useState<any>({ facts: [], sources: [], wiki: [], stats: {} });
  const [factText, setFactText] = useState("");
  const [noteTitle, setNoteTitle] = useState("");
  const [noteContent, setNoteContent] = useState("");
  const [noteArea, setNoteArea] = useState<"sources" | "wiki">("sources");
  const [selected, setSelected] = useState<Note | null>(null);

  const load = async (query = q) => {
    setLoading(true); setError("");
    try { setBrain(await j("GET", `/api/brain?q=${encodeURIComponent(query)}`)); }
    catch (e: any) { setError(e?.message || "Failed to load brain"); }
    finally { setLoading(false); }
  };

  useEffect(() => { void load(""); }, []);

  const remember = async () => {
    if (!factText.trim()) return;
    setLoading(true); setError("");
    try { const d = await j("POST", "/api/brain/remember", { text: factText, kind: "fact", source: "manual" }); setBrain(d.brain); setFactText(""); }
    catch (e: any) { setError(e?.message || "Failed to save memory"); }
    finally { setLoading(false); }
  };

  const ingest = async () => {
    if (!noteTitle.trim() || !noteContent.trim()) return;
    setLoading(true); setError("");
    try {
      const d = await j("POST", "/api/brain/ingest", { title: noteTitle, content: noteContent, remember: true });
      setBrain(d.brain); setNoteTitle(""); setNoteContent(""); setNoteArea("sources");
    } catch (e: any) { setError(e?.message || "Failed to ingest note"); }
    finally { setLoading(false); }
  };

  const saveNote = async () => {
    if (!noteTitle.trim() || !noteContent.trim()) return;
    setLoading(true); setError("");
    try { const d = await j("POST", "/api/brain/notes", { area: noteArea, title: noteTitle, content: noteContent }); setBrain(d.brain); setNoteTitle(""); setNoteContent(""); }
    catch (e: any) { setError(e?.message || "Failed to save note"); }
    finally { setLoading(false); }
  };

  const openNote = async (n: Note) => {
    try { setSelected(await j("GET", `/api/brain/notes/${n.area}/${encodeURIComponent(n.id)}`)); }
    catch (e: any) { setError(e?.message || "Failed to open note"); }
  };

  const stats = brain.stats || {};
  const graph = useMemo(() => {
    const facts: Fact[] = (brain.facts || []).slice(0, 48);
    const notes: Note[] = [...(brain.sources || []), ...(brain.wiki || [])].slice(0, 24);
    const nodes = [
      ...facts.map((f, i) => ({ id: f.id, label: f.kind || "fact", text: f.text })),
      ...notes.map((n, i) => ({ id: n.id, label: n.area, text: n.title })),
    ];
    return nodes.map((n, i) => {
      const angle = (i / Math.max(1, nodes.length)) * Math.PI * 2;
      const ring = 45 + (i % 4) * 18;
      return { ...n, x: 130 + Math.cos(angle) * ring, y: 78 + Math.sin(angle) * ring * 0.55 };
    });
  }, [brain.facts, brain.sources, brain.wiki]);
  return (
    <div className="flex h-full min-h-0 flex-1 flex-col gap-3 overflow-hidden">
      <div className="border border-border bg-card p-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2">
            <Brain size={18} className="text-primary" />
            <div>
              <div className="font-mono text-[10px] tracking-widest text-muted-foreground">SECOND BRAIN</div>
              <div className="text-sm text-muted-foreground">Memory, sources, and wiki knowledge for your Hivedeck.</div>
            </div>
          </div>
          <div className="ml-auto flex items-center gap-2 text-[10px] font-mono text-muted-foreground">
            <span>{stats.facts || 0} facts</span><span>{stats.sources || 0} sources</span><span>{stats.wiki || 0} wiki</span>
          </div>
        </div>
        <div className="mt-3 flex gap-2">
          <div className="relative flex-1">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e)=>{ if(e.key==='Enter') void load(q); }}
              placeholder="Search memory, sources, wiki..." className="h-9 w-full rounded-md border border-border bg-background pl-9 pr-3 text-sm outline-none focus:border-primary" />
          </div>
          <Button variant="outline" size="sm" onClick={() => void load(q)} disabled={loading}><RefreshCw size={14} className={loading?"animate-spin":""} />Refresh</Button>
        </div>
        {error && <p className="mt-2 text-xs text-destructive">{error}</p>}
      </div>

      <div className="flex h-[180px] shrink-0 items-center gap-4 border border-border bg-card px-4 py-2">
        <div className="shrink-0">
          <div className="flex items-center gap-2 font-mono text-[10px] tracking-widest text-muted-foreground"><Network size={13}/>NEURAL NETWORK</div>
          <div className="mt-1 text-lg font-semibold">{graph.length} nodes</div>
          <div className="text-xs text-muted-foreground">Auto-captured from your actions</div>
          <div className="mt-2 flex gap-3 font-mono text-[10px] text-muted-foreground"><span>{stats.facts || 0} facts</span><span>{stats.sources || 0} sources</span><span>{stats.wiki || 0} wiki</span></div>
        </div>
        <svg viewBox="0 0 260 156" className="h-full min-w-0 flex-1" aria-label="Second brain knowledge graph">
          <g opacity="0.35">
            {graph.map((n, i) => i > 0 && <line key={`l${n.id}`} x1={130} y1={78} x2={n.x} y2={n.y} stroke="currentColor" strokeWidth="0.6" className="text-primary"/>)}
            {graph.slice(0, 12).map((n, i) => <line key={`e${n.id}`} x1={n.x} y1={n.y} x2={graph[(i + 3) % graph.length]?.x ?? 130} y2={graph[(i + 3) % graph.length]?.y ?? 78} stroke="currentColor" strokeWidth="0.4" className="text-muted-foreground"/>)}
          </g>
          {graph.map((n) => <circle key={n.id} cx={n.x} cy={n.y} r={n.label === "wiki" ? 3.2 : 2} className={n.label === "activity" ? "fill-primary" : "fill-muted-foreground"}><title>{n.text.slice(0, 160)}</title></circle>)}
          <circle cx="130" cy="78" r="6" className="fill-primary" />
        </svg>
      </div>

      <div className="grid min-h-0 flex-1 gap-3 overflow-hidden xl:grid-cols-[1.1fr_1fr]">
        <div className="flex min-h-0 flex-col gap-3 overflow-hidden">
          <div className="border border-border bg-card p-3">
            <div className="mb-2 flex items-center gap-2 font-mono text-[10px] tracking-widest text-muted-foreground"><Sparkles size={13}/>REMEMBER A FACT</div>
            <div className="flex gap-2">
              <input value={factText} onChange={(e)=>setFactText(e.target.value)} onKeyDown={(e)=>{ if(e.key==='Enter') void remember(); }}
                placeholder="e.g. My EC2 is in eu-north-1 and runs Hivedeck..." className="h-9 flex-1 rounded-md border border-border bg-background px-3 text-sm outline-none focus:border-primary" />
              <Button size="sm" onClick={() => void remember()} disabled={loading || !factText.trim()}><Plus size={14}/>Remember</Button>
            </div>
          </div>

          <div className="min-h-0 flex-1 overflow-auto border border-border bg-card p-3">
            <div className="mb-2 flex items-center gap-2 font-mono text-[10px] tracking-widest text-muted-foreground"><Brain size={13}/>MEMORY</div>
            <div className="space-y-2">
              {(brain.facts || []).length === 0 && <div className="text-sm text-muted-foreground">No memories yet. Add a fact or ingest a source.</div>}
              {(brain.facts || []).map((f: Fact) => (
                <div key={f.id} className="rounded-md border border-border bg-background/40 p-2">
                  <div className="text-sm">{f.text}</div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-[10px] text-muted-foreground">
                    <span>{f.kind}</span><span>{f.source}</span>
                    {(f.tags || []).includes("auto") && <span className="rounded-full border border-primary/40 px-1.5 py-0.5 text-primary">auto-captured</span>}
                    <span>{f.created_at ? new Date(f.created_at).toLocaleString() : ""}</span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="flex min-h-0 flex-col gap-3 overflow-hidden">
          <div className="border border-border bg-card p-3">
            <div className="mb-2 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-mono text-[10px] tracking-widest text-muted-foreground"><FileText size={13}/>ADD SOURCE / WIKI NOTE</div>
              <select value={noteArea} onChange={(e)=>setNoteArea(e.target.value as any)} className="h-8 rounded-md border border-border bg-background px-2 text-xs">
                <option value="sources">source</option>
                <option value="wiki">wiki</option>
              </select>
            </div>
            <input value={noteTitle} onChange={(e)=>setNoteTitle(e.target.value)} placeholder="Title" className="mb-2 h-9 w-full rounded-md border border-border bg-background px-3 text-sm outline-none focus:border-primary" />
            <textarea value={noteContent} onChange={(e)=>setNoteContent(e.target.value)} placeholder="Paste notes, docs, or anything Hivedeck should remember..." className="min-h-[120px] w-full rounded-md border border-border bg-background p-3 text-sm outline-none focus:border-primary" />
            <div className="mt-2 flex gap-2">
              <Button size="sm" onClick={() => void ingest()} disabled={loading || !noteTitle.trim() || !noteContent.trim()}><Sparkles size={14}/>Ingest to Brain</Button>
              <Button variant="outline" size="sm" onClick={() => void saveNote()} disabled={loading || !noteTitle.trim() || !noteContent.trim()}>Save note</Button>
            </div>
          </div>

          <div className="grid min-h-0 flex-1 grid-cols-2 gap-3 overflow-hidden">
            <div className="min-h-0 overflow-auto border border-border bg-card p-3">
              <div className="mb-2 flex items-center gap-2 font-mono text-[10px] tracking-widest text-muted-foreground"><FileText size={13}/>SOURCES</div>
              <div className="space-y-2">
                {(brain.sources||[]).map((n: Note) => (
                  <button key={n.id} onClick={()=>void openNote(n)} className="w-full rounded-md border border-border bg-background/40 p-2 text-left hover:border-primary/40">
                    <div className="text-sm font-medium truncate">{n.title}</div>
                    <div className="mt-1 text-xs text-muted-foreground line-clamp-2">{n.snippet}</div>
                  </button>
                ))}
                {(brain.sources||[]).length===0 && <div className="text-sm text-muted-foreground">No sources yet.</div>}
              </div>
            </div>
            <div className="min-h-0 overflow-auto border border-border bg-card p-3">
              <div className="mb-2 flex items-center gap-2 font-mono text-[10px] tracking-widest text-muted-foreground"><BookOpen size={13}/>WIKI</div>
              <div className="space-y-2">
                {(brain.wiki||[]).map((n: Note) => (
                  <button key={n.id} onClick={()=>void openNote(n)} className="w-full rounded-md border border-border bg-background/40 p-2 text-left hover:border-primary/40">
                    <div className="text-sm font-medium truncate">{n.title}</div>
                    <div className="mt-1 text-xs text-muted-foreground line-clamp-2">{n.snippet}</div>
                  </button>
                ))}
                {(brain.wiki||[]).length===0 && <div className="text-sm text-muted-foreground">No wiki notes yet.</div>}
              </div>
            </div>
          </div>
        </div>
      </div>

      {selected && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4" onClick={()=>setSelected(null)}>
          <div className="max-h-[80vh] w-full max-w-3xl overflow-auto border border-border bg-card p-4" onClick={(e)=>e.stopPropagation()}>
            <div className="mb-2 flex items-center justify-between gap-3">
              <div>
                <div className="font-mono text-[10px] tracking-widest text-muted-foreground">{selected.area.toUpperCase()}</div>
                <h3 className="text-lg font-semibold">{selected.title}</h3>
              </div>
              <Button variant="outline" size="sm" onClick={()=>setSelected(null)}>Close</Button>
            </div>
            <pre className="whitespace-pre-wrap text-sm text-muted-foreground font-sans">{selected.content}</pre>
          </div>
        </div>
      )}
    </div>
  );
}
