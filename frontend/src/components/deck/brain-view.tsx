import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Brain, Network, RefreshCw, Search } from "lucide-react";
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
  const [mounted, setMounted] = useState(false);
  const [categoryOpen, setCategoryOpen] = useState<string | null>(null);
  const [openedNote, setOpenedNote] = useState<Note | null>(null);

  const load = async (query = q) => {
    setLoading(true); setError("");
    try { setBrain(await j("GET", `/api/brain?q=${encodeURIComponent(query)}`)); }
    catch (e: any) { setError(e?.message || "Failed to load brain"); }
    finally { setLoading(false); }
  };

  useEffect(() => { void load(""); }, []);
  useEffect(() => { setMounted(true); }, []);

  const openNote = async (n: Note) => {
    try { setOpenedNote(await j("GET", `/api/brain/notes/${n.area}/${encodeURIComponent(n.id)}`)); }
    catch (e: any) { setError(e?.message || "Failed to open note"); }
  };

  const stats = brain.stats || {};

  const CATEGORIES = [
    { key: "activity", label: "Activity", dot: "bg-primary", hex: "#ffffff", opacity: 1 },
    { key: "task_outcome", label: "Outcomes", dot: "bg-foreground", hex: "#d4d4d4", opacity: 0.75 },
    { key: "voice_fact", label: "Voice", dot: "bg-foreground", hex: "#a3a3a3", opacity: 0.45 },
    { key: "fact", label: "Facts", dot: "bg-muted-foreground", hex: "#8a8a8a", opacity: 1 },
    { key: "source", label: "Sources", dot: "bg-muted-foreground", hex: "#737373", opacity: 0.65 },
    { key: "wiki", label: "Wiki", dot: "bg-muted-foreground", hex: "#5c5c5c", opacity: 0.35 },
  ] as const;
  const categoryOf = (label: string) => CATEGORIES.find((c) => c.key === label) || CATEGORIES[3]!;

  const graph = useMemo(() => {
    const facts: Fact[] = (brain.facts || []).slice(0, 60);
    const notes: Note[] = [...(brain.sources || []), ...(brain.wiki || [])].slice(0, 30);
    return [
      ...facts.map((f) => ({ id: f.id, label: f.kind || "fact", text: f.text })),
      ...notes.map((n) => ({ id: n.id, label: n.area, text: n.title })),
    ];
  }, [brain.facts, brain.sources, brain.wiki]);

  const countFor = (key: string) => {
    if (key === "source") return (brain.sources || []).length;
    if (key === "wiki") return (brain.wiki || []).length;
    return ((brain.facts || []) as Fact[]).filter((f) => (f.kind || "fact") === key).length;
  };

  // 3D scatter: each node floats near its category anchor instead of sitting
  // flat on the globe surface, so clusters stay readable as the brain grows.
  const globeArcs = useMemo(() => {
    const geo = (id: string, salt: number) => {
      let h = (2166136261 ^ salt) >>> 0;
      for (let i = 0; i < id.length; i++) { h ^= id.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
      return h / 4294967295;
    };
    const ANCHORS: Record<string, { lat: number; lng: number }> = {
      activity: { lat: 35, lng: 0 },
      task_outcome: { lat: -25, lng: 45 },
      voice_fact: { lat: 15, lng: 100 },
      fact: { lat: -35, lng: 150 },
      source: { lat: 25, lng: -110 },
      wiki: { lat: -20, lng: -55 },
    };
    const anchorFor = (label: string) => ANCHORS[label] || ANCHORS["fact"] || { lat: 0, lng: 0 };
    const pos = (n: { id: string; label: string }) => {
      const a = anchorFor(n.label);
      return {
        lat: Math.max(-85, Math.min(85, a.lat + (geo(n.id, 1) - 0.5) * 36)),
        lng: a.lng + (geo(n.id, 2) - 0.5) * 50,
        alt: 0.06 + geo(n.id, 3) * 0.42,
      };
    };
    const byCategory = new Map<string, typeof graph>();
    for (const n of graph) byCategory.set(n.label, [...(byCategory.get(n.label) || []), n]);
    return graph.slice(0, 90).map((n, i) => {
      const siblings = byCategory.get(n.label) || [n];
      const idx = siblings.findIndex((x) => x.id === n.id);
      const next = siblings[(idx + 1) % siblings.length] || n;
      const start = pos(n);
      const end = pos(next);
      return {
        order: i % 9,
        startLat: start.lat,
        startLng: start.lng,
        endLat: end.lat,
        endLng: end.lng,
        arcAlt: 0.25 + geo(n.id, 4) * 0.55,
        color: categoryOf(n.label).hex,
        alt: start.alt,
      };
    });
  }, [graph]);

  const globeConfig: GlobeConfig = {
    pointSize: 2,
    globeColor: "#0b0b0b",
    showAtmosphere: true,
    atmosphereColor: "#ffffff",
    atmosphereAltitude: 0.1,
    emissive: "#111111",
    emissiveIntensity: 0.15,
    shininess: 0.9,
    polygonColor: "rgba(255,255,255,0.6)",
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

  const categoryItems = useMemo<{ id: string; title: string; text: string; meta: string; note?: Note }[]>(() => {
    if (!categoryOpen) return [];
    if (categoryOpen === "source" || categoryOpen === "wiki") {
      const rows: Note[] = categoryOpen === "source" ? brain.sources || [] : brain.wiki || [];
      return rows.map((n) => ({ id: n.id, title: n.title, text: n.snippet || "", meta: n.area, note: n }));
    }
    return ((brain.facts || []) as Fact[])
      .filter((f) => (f.kind || "fact") === categoryOpen)
      .map((f) => ({ id: f.id, title: f.kind, text: f.text, meta: `${f.source}${f.created_at ? ` • ${new Date(f.created_at).toLocaleString()}` : ""}` }));
  }, [categoryOpen, brain]);

  const openCategory = (key: string) => { setOpenedNote(null); setCategoryOpen(key); };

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
          <div className="ml-auto flex items-center gap-2 font-mono text-[10px] text-muted-foreground">
            <span>{stats.facts || 0} facts</span><span>{stats.sources || 0} sources</span><span>{stats.wiki || 0} wiki</span>
          </div>
        </div>
        <div className="mt-3 flex gap-2">
          <div className="relative flex-1">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground" />
            <input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void load(q); }}
              placeholder="Search memory, sources, wiki..." className="h-9 w-full rounded-md border border-border bg-background pl-9 pr-3 text-sm outline-none focus:border-primary" />
          </div>
          <Button variant="outline" size="sm" onClick={() => void load(q)} disabled={loading}><RefreshCw size={14} className={loading ? "animate-spin" : ""} />Refresh</Button>
        </div>
        {error && <p className="mt-2 text-xs text-destructive">{error}</p>}
      </div>

      <div className="flex min-h-[420px] flex-1 items-stretch gap-4 border border-border bg-card p-4">
        <div className="flex w-[170px] shrink-0 flex-col justify-center">
          <div className="flex items-center gap-2 font-mono text-[10px] tracking-widest text-muted-foreground"><Network size={13} />NEURAL GLOBE</div>
          <div className="mt-1 text-2xl font-semibold">{graph.length} nodes</div>
          <div className="text-xs text-muted-foreground">Drag the globe to spin it</div>
          <ul className="mt-4 space-y-1">
            {CATEGORIES.map((c) => (
              <li key={c.key}>
                <button
                  type="button"
                  onClick={() => openCategory(c.key)}
                  className="flex w-full items-center gap-2 rounded px-1 py-1 font-mono text-[10px] text-muted-foreground hover:bg-muted/30 hover:text-foreground"
                  title={`Open ${c.label}`}
                >
                  <span className={`h-2 w-2 rounded-full ${c.dot}`} style={{ opacity: c.opacity }} />
                  <span>{c.label}</span><span className="ml-auto">{countFor(c.key)}</span>
                </button>
              </li>
            ))}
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

      {categoryOpen && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/50 p-4" onClick={() => setCategoryOpen(null)}>
          <div className="max-h-[80vh] w-full max-w-2xl overflow-auto rounded-lg border border-border bg-card p-4" onClick={(e) => e.stopPropagation()}>
            <div className="mb-3 flex items-center justify-between gap-3">
              <div>
                <div className="font-mono text-[10px] tracking-widest text-muted-foreground">BRAIN CATEGORY</div>
                <h3 className="text-lg font-semibold capitalize">{categoryOpen.replaceAll("_", " ")} <span className="text-sm font-normal text-muted-foreground">({categoryItems.length})</span></h3>
              </div>
              <div className="flex gap-2">
                {openedNote && <Button variant="outline" size="sm" onClick={() => setOpenedNote(null)}>Back</Button>}
                <Button variant="outline" size="sm" onClick={() => setCategoryOpen(null)}>Close</Button>
              </div>
            </div>
            {openedNote ? (
              <div>
                <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">{openedNote.area}</div>
                <h4 className="mb-2 text-base font-semibold">{openedNote.title}</h4>
                <pre className="whitespace-pre-wrap font-sans text-sm text-muted-foreground">{openedNote.content}</pre>
              </div>
            ) : categoryItems.length === 0 ? (
              <div className="text-sm text-muted-foreground">Nothing in this category yet.</div>
            ) : (
              <div className="space-y-2">
                {categoryItems.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => { if (item.note) void openNote(item.note); }}
                    className={`w-full rounded-md border border-border bg-background/40 p-2 text-left ${item.note ? "hover:border-primary/40" : "cursor-default"}`}
                    title={item.text}
                  >
                    <div className="text-xs">{item.text}</div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 font-mono text-[9px] text-muted-foreground">
                      <span>{item.title}</span><span>{item.meta}</span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
