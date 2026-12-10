import { useEffect, useMemo, useState } from "react";
import { Brain, Network, RefreshCw, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { commandCentreApi } from "@/lib/command-centre-api";
import { GeoGlobe } from "@/components/ui/geo-globe";
import { useApiQuery } from "@/lib/api-query";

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
  const [appliedQ, setAppliedQ] = useState("");
  const [error, setError] = useState("");
  const brainQuery = useApiQuery<any>(["brain", appliedQ], `/api/brain?q=${encodeURIComponent(appliedQ)}`, { staleTime: 30_000 });
  const brain = brainQuery.data ?? { facts: [], sources: [], wiki: [], stats: {}, graph: { entities: [], relations: [] } };
  const loading = brainQuery.isLoading;
  const [mounted, setMounted] = useState(false);
  const [categoryOpen, setCategoryOpen] = useState<string | null>(null);
  const [openedNote, setOpenedNote] = useState<Note | null>(null);
  const [hovered, setHovered] = useState<{ label: string; text: string } | null>(null);

  const load = async (query = q) => {
    setError("");
    if (query === appliedQ) { await brainQuery.refetch(); return; }
    setAppliedQ(query);
  };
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
    // Real knowledge-graph entities when available; facts/notes only as a
    // fallback for tenants whose graph is still empty.
    const entities: any[] = brain.graph?.entities || [];
    if (entities.length) {
      return entities.map((e) => ({ id: e.entity_key || e.id, label: e.entity_type || "entity", text: e.name }));
    }
    const facts: Fact[] = (brain.facts || []).filter((f) => f.kind !== "activity").slice(0, 60);
    const notes: Note[] = [...(brain.sources || []), ...(brain.wiki || [])].slice(0, 30);
    return [
      ...facts.map((f) => ({ id: f.id, label: f.kind || "fact", text: f.text })),
      ...notes.map((n) => ({ id: n.id, label: n.area, text: n.title })),
    ];
  }, [brain.facts, brain.sources, brain.wiki, brain.graph]);

  const countFor = (key: string) => {
    if (key === "source") return (brain.sources || []).length;
    if (key === "wiki") return (brain.wiki || []).length;
    return ((brain.facts || []) as Fact[]).filter((f) => (f.kind || "fact") === key).length;
  };

  // 3D particle sphere: each brain entry glows near its category anchor.
  const sphereDots = useMemo(() => {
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
    return graph.map((n) => {
      const a = ANCHORS[n.label] || ANCHORS["fact"] || { lat: 0, lng: 0 };
      // Spread across the whole sphere with a slight pull toward the category
      // anchor, so clusters are visible without becoming dense blobs.
      const spreadLat = -78 + geo(n.id, 1) * 156;
      const spreadLng = -180 + geo(n.id, 2) * 360;
      return {
        id: n.id,
        lat: Math.max(-85, Math.min(85, spreadLat * 0.82 + a.lat * 0.18)),
        lng: spreadLng * 0.82 + a.lng * 0.18,
        color: categoryOf(n.label).hex,
      };
    });
  }, [graph]);

  const globeLocations = useMemo(
    () => sphereDots.map((d) => ({
      id: d.id,
      label: graph.find((n) => n.id === d.id)?.label || "fact",
      text: graph.find((n) => n.id === d.id)?.text || "",
      lat: d.lat,
      lon: d.lng,
      color: d.color,
    })),
    [sphereDots, graph],
  );

  const globeConnections = useMemo(() => {
    // Real graph edges first; invented layout links only as fallback.
    const relations: any[] = brain.graph?.relations || [];
    const ids = new Set(sphereDots.map((d) => d.id));
    const real = relations
      .filter((r) => ids.has(r.from_key) && ids.has(r.to_key))
      .map((r, i) => ({ id: `e${i}`, from: r.from_key, to: r.to_key, color: "#a3a3a3" }));
    if (real.length) return real;
    if (sphereDots.length < 2) return [];
    const hash = (s: string) => {
      let h = 2166136261;
      for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
      return h;
    };
    const rows: { id: string; from: string; to: string; color?: string }[] = [];
    const used = new Set<string>();
    let i = 0;
    let guard = 0;
    while (rows.length < Math.min(18, sphereDots.length) && guard++ < 400) {
      const a = sphereDots[hash(`a${i}`) % sphereDots.length]!;
      const b = sphereDots[hash(`b${i}`) % sphereDots.length]!;
      i++;
      if (a.id === b.id) continue;
      const key = `${a.id}-${b.id}`;
      const rev = `${b.id}-${a.id}`;
      if (used.has(key) || used.has(rev)) continue;
      used.add(key);
      rows.push({ id: `r${rows.length}`, from: a.id, to: b.id, color: a.color });
    }
    return rows;
  }, [sphereDots, brain.graph]);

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
    <div className="relative h-full min-h-0 w-full flex-1 overflow-hidden bg-black">
      {mounted && (
        <GeoGlobe
          locations={globeLocations}
          connections={globeConnections}
          onHoverNode={(loc) => setHovered(loc ? { label: categoryOf(loc.label).label, text: loc.text || "" } : null)}
          className="absolute inset-0 h-full w-full"
        />
      )}
      <div className="absolute left-6 top-1/2 z-10 flex w-[170px] -translate-y-1/2 flex-col justify-center rounded-md border border-border/40 bg-background/70 p-3 backdrop-blur-sm">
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
      <div
        className={`pointer-events-none absolute right-0 top-1/2 z-10 w-[280px] -translate-y-1/2 rounded-md border border-border bg-background/95 p-3 shadow-xl transition-all duration-300 ease-out ${hovered ? "translate-x-0 opacity-100" : "translate-x-[115%] opacity-0"}`}
      >
        <div className="font-mono text-[9px] uppercase tracking-widest text-primary">{hovered?.label || ""}</div>
        <div className="mt-1 line-clamp-4 text-[11px] leading-4 text-foreground/90">{hovered?.text || ""}</div>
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
