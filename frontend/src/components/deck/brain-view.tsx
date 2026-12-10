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

  // The globe renders ONLY the knowledge graph: entities are nodes, real
  // relations are edges. Fact/activity stores are not plotted or counted.
  const entities: any[] = brain.graph?.entities || [];
  const relations: any[] = brain.graph?.relations || [];
  const typeCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const e of entities) counts.set(e.entity_type || "entity", (counts.get(e.entity_type || "entity") || 0) + 1);
    return [...counts.entries()].map(([key, count]) => ({ key, label: key, count }));
  }, [brain.graph]);
  const TYPE_COLORS = ["#ffffff", "#d4d4d4", "#a3a3a3", "#8a8a8a", "#737373", "#bfbfbf"];
  const colorForType = (label: string) => {
    const idx = typeCounts.findIndex((t) => t.key === label);
    return TYPE_COLORS[(idx < 0 ? 5 : idx) % TYPE_COLORS.length];
  };

  const graph = useMemo(
    () => entities.map((e) => ({ id: e.entity_key || e.id, label: e.entity_type || "entity", text: e.name })),
    [brain.graph],
  );

  // 3D particle sphere: each brain entry glows near its category anchor.
  const sphereDots = useMemo(() => {
    const geo = (id: string, salt: number) => {
      let h = (2166136261 ^ salt) >>> 0;
      for (let i = 0; i < id.length; i++) { h ^= id.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
      return h / 4294967295;
    };
    return graph.map((n, idx) => {
      const a = { lat: -60 + (idx % 5) * 30, lng: -150 + (idx % 4) * 90 };
      // Spread across the whole sphere with a slight pull toward the category
      // anchor, so clusters are visible without becoming dense blobs.
      const spreadLat = -78 + geo(n.id, 1) * 156;
      const spreadLng = -180 + geo(n.id, 2) * 360;
      return {
        id: n.id,
        lat: Math.max(-85, Math.min(85, spreadLat * 0.82 + a.lat * 0.18)),
        lng: spreadLng * 0.82 + a.lng * 0.18,
        color: colorForType(n.label),
      };
    });
  }, [graph]); // eslint-disable-line react-hooks/exhaustive-deps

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
    const ids = new Set(sphereDots.map((d) => d.id));
    return relations
      .filter((r) => ids.has(r.from_key) && ids.has(r.to_key))
      .map((r, i) => ({ id: `e${i}`, from: r.from_key, to: r.to_key, color: "#a3a3a3" }));
  }, [sphereDots, brain.graph]);

  const categoryItems = useMemo<{ id: string; title: string; text: string; meta: string; note?: Note }[]>(() => {
    if (!categoryOpen) return [];
    return entities
      .filter((e) => (e.entity_type || "entity") === categoryOpen)
      .map((e) => {
        const rels = relations.filter((r) => r.from_key === e.entity_key || r.to_key === e.entity_key);
        const text = rels.length
          ? rels.map((r) => `${r.from_name} --${r.relation}--> ${r.to_name}${r.fact ? ` (${r.fact})` : ""}`).join("\n")
          : "(no relations yet)";
        return { id: e.entity_key || e.id, title: e.name, text, meta: e.entity_type || "entity" };
      });
  }, [categoryOpen, brain.graph]);

  const openCategory = (key: string) => { setOpenedNote(null); setCategoryOpen(key); };

  return (
    <div className="relative h-full min-h-0 w-full flex-1 overflow-hidden bg-black">
      {mounted && (
        <GeoGlobe
          locations={globeLocations}
          connections={globeConnections}
          onHoverNode={(loc) => setHovered(loc ? { label: loc.label || "entity", text: loc.text || "" } : null)}
          className="absolute inset-0 h-full w-full"
        />
      )}
      <div className="absolute left-6 top-1/2 z-10 flex w-[170px] -translate-y-1/2 flex-col justify-center rounded-md border border-border/40 bg-background/70 p-3 backdrop-blur-sm">
          <div className="flex items-center gap-2 font-mono text-[10px] tracking-widest text-muted-foreground"><Network size={13} />KNOWLEDGE GRAPH</div>
          <div className="mt-1 text-2xl font-semibold">{entities.length} entities</div>
          <div className="text-xs text-muted-foreground">{relations.length} relations · drag to spin</div>
          <ul className="mt-4 space-y-1">
            {typeCounts.map((c) => (
              <li key={c.key}>
                <button
                  type="button"
                  onClick={() => openCategory(c.key)}
                  className="flex w-full items-center gap-2 rounded px-1 py-1 font-mono text-[10px] text-muted-foreground hover:bg-muted/30 hover:text-foreground"
                  title={`Open ${c.label} entities`}
                >
                  <span className="h-2 w-2 rounded-full" style={{ background: colorForType(c.key) }} />
                  <span>{c.label}</span><span className="ml-auto">{c.count}</span>
                </button>
              </li>
            ))}
            {typeCounts.length === 0 && <li className="px-1 py-1 text-[10px] text-muted-foreground">Graph is empty — facts and outcomes build it as they are learned.</li>}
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
                <div className="font-mono text-[10px] tracking-widest text-muted-foreground">GRAPH ENTITIES</div>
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
