import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Brain, BookOpen, ChevronDown, ChevronRight, FileText, Network, Plus, RefreshCw, Search, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { commandCentreApi } from "@/lib/command-centre-api";
import type { GlobeConfig } from "@/components/ui/globe";

const World = lazy(() => import("@/components/ui/globe").then((m) => ({ default: m.World })));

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
  const [mounted, setMounted] = useState(false);
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [shown, setShown] = useState<Record<string, number>>({});

  const load = async (query = q) => {
    setLoading(true); setError("");
    try { setBrain(await j("GET", `/api/brain?q=${encodeURIComponent(query)}`)); }
    catch (e: any) { setError(e?.message || "Failed to load brain"); }
    finally { setLoading(false); }
  };

  useEffect(() => { void load(""); }, []);
  useEffect(() => { setMounted(true); }, []);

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

  const CATEGORIES = [
    { key: "activity", label: "Activity", color: "fill-primary", dot: "bg-primary", hex: "#ffffff", opacity: 1 },
    { key: "task_outcome", label: "Outcomes", color: "fill-foreground", dot: "bg-foreground", hex: "#d4d4d4", opacity: 0.75 },
    { key: "voice_fact", label: "Voice", color: "fill-foreground", dot: "bg-foreground", hex: "#a3a3a3", opacity: 0.45 },
    { key: "fact", label: "Facts", color: "fill-muted-foreground", dot: "bg-muted-foreground", hex: "#8a8a8a", opacity: 1 },
    { key: "source", label: "Sources", color: "fill-muted-foreground", dot: "bg-muted-foreground", hex: "#737373", opacity: 0.65 },
    { key: "wiki", label: "Wiki", color: "fill-muted-foreground", dot: "bg-muted-foreground", hex: "#5c5c5c", opacity: 0.35 },
  ] as const;
  const categoryOf = (label: string) => CATEGORIES.find((c) => c.key === label) || CATEGORIES[3]!;

  const graph = useMemo(() => {
    const facts: Fact[] = (brain.facts || []).slice(0, 60);
    const notes: Note[] = [...(brain.sources || []), ...(brain.wiki || [])].slice(0, 30);
    const nodes = [
      ...facts.map((f) => ({ id: f.id, label: f.kind || "fact", text: f.text })),
      ...notes.map((n) => ({ id: n.id, label: n.area, text: n.title })),
    ];
    return nodes.map((n, i) => {
      // Golden-angle spiral: organic spread without random jitter.
      const angle = i * 2.399963;
      const radius = 26 + Math.sqrt((i + 1) / nodes.length) * 118;
      return {
        ...n,
        x: 260 + Math.cos(angle) * radius,
        y: 122 + Math.sin(angle) * radius * 0.58,
        r: n.label === "activity" ? 3.4 : n.label === "task_outcome" ? 2.8 : n.label === "wiki" ? 3 : 2.2,
      };
    });
  }, [brain.facts, brain.sources, brain.wiki]);

  const globeArcs = useMemo(() => {
    const geo = (id: string, salt: number) => {
      let h = (2166136261 ^ salt) >>> 0;
      for (let i = 0; i < id.length; i++) { h ^= id.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
      return h / 4294967295;
    };
    const pos = (id: string) => ({ lat: -62 + geo(id, 1) * 124, lng: -180 + geo(id, 2) * 360 });
    return graph.slice(0, 36).map((n, i) => {
      const start = pos(n.id);
      const end = pos(graph[(i + 5) % graph.length]?.id || n.id);
      return {
        order: i % 9,
        startLat: start.lat,
        startLng: start.lng,
        endLat: end.lat,
        endLng: end.lng,
        arcAlt: 0.15 + geo(n.id, 3) * 0.55,
        color: categoryOf(n.label).hex,
      };
    });
  }, [graph]);

  const globeConfig: GlobeConfig = {
    pointSize: 3,
    globeColor: "#0b0b0b",
    showAtmosphere: true,
    atmosphereColor: "#ffffff",
    atmosphereAltitude: 0.12,
    emissive: "#111111",
    emissiveIntensity: 0.15,
    shininess: 0.9,
    polygonColor: "rgba(255,255,255,0.45)",
    ambientLight: "#ffffff",
    directionalLeftLight: "#ffffff",
    directionalTopLight: "#ffffff",
    pointLight: "#ffffff",
    arcTime: 1200,
    arcLength: 0.9,
    rings: 1,
    maxRings: 3,
    initialPosition: { lat: 20, lng: 0 },
    autoRotate: false,
    autoRotateSpeed: 0.5,
  };

  const factGroups = useMemo(() => {
    const map = new Map<string, Fact[]>();
    for (const f of (brain.facts || []) as Fact[]) {
      const key = f.kind || "fact";
      map.set(key, [...(map.get(key) || []), f]);
    }
    return [...map.entries()].sort((a, b) => b[1].length - a[1].length);
  }, [brain.facts]);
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

      <div className="flex min-h-[320px] shrink-0 items-stretch gap-4 border border-border bg-card p-4 xl:min-h-[420px]">
        <div className="flex w-[180px] shrink-0 flex-col justify-center">
          <div className="flex items-center gap-2 font-mono text-[10px] tracking-widest text-muted-foreground"><Network size={13}/>NEURAL GLOBE</div>
          <div className="mt-1 text-2xl font-semibold">{graph.length} nodes</div>
          <div className="text-xs text-muted-foreground">Drag the globe to spin it</div>
          <ul className="mt-3 space-y-1.5">
            {CATEGORIES.map((c) => {
              const count = c.key === "source" || c.key === "wiki"
                ? (c.key === "source" ? (brain.sources || []).length : (brain.wiki || []).length)
                : ((brain.facts || []) as Fact[]).filter((f) => (f.kind || "fact") === c.key).length;
              return (
                <li key={c.key} className="flex items-center gap-2 font-mono text-[10px] text-muted-foreground" title={`${c.label}: ${count}`}>
                  <span className={`h-2 w-2 rounded-full ${c.dot}`} style={{ opacity: c.opacity }} />
                  <span>{c.label}</span><span className="ml-auto">{count}</span>
                </li>
              );
            })}
          </ul>
        </div>
        <div className="relative min-w-0 flex-1 overflow-hidden">
          {mounted && (
            <Suspense fallback={<div className="grid h-full place-items-center font-mono text-[10px] text-muted-foreground">Loading globe...</div>}>
              <World data={globeArcs} globeConfig={globeConfig} />
            </Suspense>
          )}
        </div>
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
            <div className="mb-2 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-mono text-[10px] tracking-widest text-muted-foreground"><Brain size={13}/>MEMORY</div>
              <span className="font-mono text-[10px] text-muted-foreground">{factGroups.reduce((n, [, rows]) => n + rows.length, 0)} facts • {factGroups.length} categories</span>
            </div>
            {(brain.facts || []).length === 0 && <div className="text-sm text-muted-foreground">No memories yet. Add a fact or ingest a source.</div>}
            <div className="space-y-2">
              {factGroups.map(([kind, rows]) => {
                const open = !collapsed[kind];
                const limit = shown[kind] ?? 5;
                const visible = rows.slice(0, limit);
                return (
                  <section key={kind} className="rounded-md border border-border bg-background/30">
                    <button type="button" onClick={() => setCollapsed((m) => ({ ...m, [kind]: !m[kind] }))} className="flex w-full items-center gap-2 px-2 py-1.5 text-left hover:bg-muted/20">
                      {open ? <ChevronDown size={13} className="text-muted-foreground" /> : <ChevronRight size={13} className="text-muted-foreground" />}
                      <span className="font-mono text-[10px] uppercase tracking-widest text-foreground">{kind.replaceAll("_", " ")}</span>
                      <span className="ml-auto rounded-full border border-border px-1.5 py-0.5 font-mono text-[9px] text-muted-foreground">{rows.length}</span>
                    </button>
                    {open && (
                      <div className="space-y-1 px-2 pb-2">
                        {visible.map((f) => (
                          <div key={f.id} title={f.text} className="rounded-md border border-border/60 bg-background/50 px-2 py-1.5">
                            <div className="line-clamp-2 text-xs">{f.text}</div>
                            <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-[9px] text-muted-foreground">
                              <span>{f.source}</span>
                              {(f.tags || []).includes("auto") && <span className="rounded-full border border-primary/40 px-1.5 py-0.5 text-primary">auto</span>}
                              <span>{f.created_at ? new Date(f.created_at).toLocaleString() : ""}</span>
                            </div>
                          </div>
                        ))}
                        {rows.length > limit && (
                          <button type="button" onClick={() => setShown((m) => ({ ...m, [kind]: limit + 10 }))} className="w-full rounded-md border border-dashed border-border px-2 py-1 text-[10px] text-muted-foreground hover:border-primary/40 hover:text-foreground">
                            Show {Math.min(10, rows.length - limit)} more ({rows.length - limit} hidden)
                          </button>
                        )}
                      </div>
                    )}
                  </section>
                );
              })}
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
