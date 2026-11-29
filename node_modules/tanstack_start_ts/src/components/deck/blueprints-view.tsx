import { DeckButton } from "@/components/deck/deck-button";
import { useCallback, useEffect, useMemo, useState } from "react";
import { cn } from "@/lib/utils";
import { pill } from "@/components/deck/parts";

const API =
  typeof window !== "undefined"
    ? `${window.location.protocol}//${window.location.hostname}:${import.meta.env["VITE_COMMAND_CENTRE_API_PORT"] ?? "8001"}`
    : (import.meta.env["VITE_COMMAND_CENTRE_API"] ?? "http://127.0.0.1:8001");

type BlueprintSummary = {
  id: string;
  name: string;
  key?: string;
  format?: number;
  node_count: number;
  updated_at: number;
  valid: boolean;
};

type TemplateSummary = {
  name: string;
  title: string;
  summary: string;
  node_count: number;
  views: string[];
};

type BPNode = {
  id: string;
  kind?: string;
  name?: string;
  title?: string;
  label?: string;
  parent?: string;
  tone?: string;
  state?: string;
  status?: string;
  phase?: number;
  sub?: string[];
  does?: string;
  cost?: string;
  risk?: string;
  details?: string[];
};

type BPFlow = {
  id?: string;
  from?: string;
  to?: string;
  source?: string;
  target?: string;
  kind?: string;
  label?: string;
  n?: number;
  phase?: number;
  animated?: boolean;
};

type BPView = {
  id?: string;
  type?: string;
  title?: string;
  note?: string;
  head?: string[];
  rows?: string[][];
  cards?: { title?: string; tone?: string; items?: string[] }[];
  decisions?: boolean;
  trace?: string;
};

type BPTrace = {
  id?: string;
  title?: string;
  steps?: {
    at?: string;
    via?: string;
    title?: string;
    where?: string[];
    text?: string;
    code?: string;
  }[];
};

type BPPhase = { n?: number; name?: string; caption?: string; hours?: number };

type BPDoc = {
  format?: number;
  key?: string;
  title?: string;
  name?: string;
  summary?: string;
  banner?: string;
  legend?: { tone?: string; label?: string }[];
  nodes?: BPNode[];
  flows?: BPFlow[];
  edges?: { source?: string; target?: string }[];
  phases?: BPPhase[];
  views?: BPView[];
  traces?: BPTrace[];
  decisions?: { id?: string; q?: string; options?: string[]; rec?: string }[];
};

const TONE: Record<string, string> = {
  accent: "var(--primary)",
  data: "var(--cyan)",
  admin: "var(--primary)",
  out: "var(--muted-foreground)",
  cloud: "var(--foreground)",
  secret: "var(--pod)",
  later: "var(--muted-foreground)",
  warn: "var(--destructive)",
};

const STATUS: Record<string, string> = {
  planned: "var(--muted-foreground)",
  building: "var(--primary)",
  tested: "var(--cyan)",
  live: "var(--success)",
};

const toneOf = (node: BPNode) => TONE[node.tone ?? ""] ?? "var(--muted-foreground)";
const labelOf = (node: BPNode) => String(node.name ?? node.title ?? node.label ?? node.id);
const flowFrom = (flow: BPFlow) => flow.from ?? flow.source;
const flowTo = (flow: BPFlow) => flow.to ?? flow.target;

const isV2 = (doc: BPDoc) =>
  doc.format === 2 ||
  (doc.nodes ?? []).some((node) => ["zone", "box", "part"].includes(node.kind ?? ""));

const emptyDocument = (): string => '{\n  "name": "",\n  "nodes": [],\n  "edges": []\n}\n';

export function BlueprintsView() {
  const [items, setItems] = useState<BlueprintSummary[]>([]);
  const [templates, setTemplates] = useState<TemplateSummary[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [document, setDocument] = useState(emptyDocument);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState("map");

  const load = useCallback(async () => {
    try {
      const response = await fetch(`${API}/api/blueprints`);
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || "Could not load blueprints");
      setItems(Array.isArray(data?.blueprints) ? data.blueprints : []);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not load blueprints");
    }
  }, []);

  const loadTemplates = useCallback(async () => {
    try {
      const response = await fetch(`${API}/api/blueprint-templates`);
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || "Could not load templates");
      setTemplates(Array.isArray(data?.templates) ? data.templates : []);
    } catch {
      // templates are an optional starting point
    }
  }, []);

  useEffect(() => {
    void load();
    void loadTemplates();
  }, [load, loadTemplates]);

  const open = async (id: string) => {
    try {
      const response = await fetch(`${API}/api/blueprints/${encodeURIComponent(id)}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || "Could not open blueprint");
      setSelected(id);
      setDocument(`${JSON.stringify(data.blueprint, null, 2)}\n`);
      setTab("map");
      setMessage(data.problems?.length ? data.problems.join("; ") : "Blueprint loaded and valid");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not open blueprint");
    }
  };

  const startTemplate = async (name: string) => {
    try {
      const response = await fetch(`${API}/api/blueprint-templates/${encodeURIComponent(name)}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || "Could not load that template");
      setSelected(null);
      setDocument(`${JSON.stringify(data, null, 2)}\n`);
      setTab("map");
      setMessage(
        `Started from the ${name} template. Fill in the TODOs, change the key, then save.`,
      );
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not load that template");
    }
  };

  const setStatus = async (key: string, node: string, status: string) => {
    if (!key) {
      setMessage("Save the blueprint before lighting a status dot.");
      return;
    }
    try {
      const response = await fetch(`${API}/api/blueprints/status`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ key, node, status }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || "Could not set the status");
      try {
        const value = JSON.parse(document);
        value.nodes = (value.nodes ?? []).map((item: BPNode) =>
          item.id === node ? { ...item, status } : item,
        );
        setDocument(`${JSON.stringify(value, null, 2)}\n`);
      } catch {
        // the saved document already has the new status
      }
      setMessage(`${node} is ${status}`);
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not set the status");
    }
  };

  const save = async () => {
    setBusy(true);
    try {
      const value = JSON.parse(document);
      if (selected && !value.id && !value.key) value.id = selected;
      const response = await fetch(`${API}/api/blueprints`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(value),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data?.detail || "Blueprint validation failed");
      setSelected(data.id);
      setDocument(`${JSON.stringify(data.blueprint, null, 2)}\n`);
      setMessage("Blueprint saved and validated");
      await load();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Blueprint JSON or validation failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="grid min-h-0 flex-1 gap-4 overflow-y-auto @5xl:grid-cols-[18rem_minmax(0,1fr)]">
      <aside className="border border-border bg-card p-4">
        <div className="mb-3 flex items-center justify-between">
          <span className="font-mono text-[11px] tracking-widest text-muted-foreground">
            SAVED GRAPHS
          </span>
          <DeckButton
            onClick={() => {
              setSelected(null);
              setDocument(emptyDocument());
              setTab("map");
              setMessage(null);
            }}
            className="font-mono text-[10px] text-primary"
          >
            NEW
          </DeckButton>
        </div>
        <div className="space-y-2">
          {items.map((item) => (
            <DeckButton
              key={item.id}
              onClick={() => void open(item.id)}
              className={cn(
                "w-full border p-3 text-left",
                selected === item.id
                  ? "border-primary bg-primary/10"
                  : "border-border bg-background",
              )}
            >
              <span className="block truncate font-semibold">{item.name}</span>
              <span className="mt-1 block font-mono text-[10px] text-muted-foreground">
                {item.node_count} nodes · {item.format === 2 ? "v2" : "graph"} ·{" "}
                {item.valid ? "valid" : "invalid"}
              </span>
            </DeckButton>
          ))}
          {!items.length && (
            <div className="border border-dashed border-border p-5 text-center text-xs text-muted-foreground">
              No blueprints saved.
            </div>
          )}
        </div>

        <div className="mt-5 border-t border-border pt-4">
          <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">
            Start from a template
          </div>
          <div className="mt-2 space-y-2">
            {templates.map((template) => (
              <DeckButton
                key={template.name}
                onClick={() => void startTemplate(template.name)}
                className="w-full border border-border bg-background p-2.5 text-left hover:border-primary"
              >
                <span className="block truncate text-sm font-semibold">{template.title}</span>
                <span className="mt-0.5 block truncate font-mono text-[10px] text-muted-foreground">
                  {template.name} · {template.node_count} nodes · {template.views.join(", ")}
                </span>
              </DeckButton>
            ))}
            {!templates.length && (
              <div className="text-xs text-muted-foreground">Templates are unavailable.</div>
            )}
          </div>
        </div>
      </aside>

      <div className="flex min-h-[34rem] min-w-0 flex-col border border-border bg-card p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="font-mono text-[11px] tracking-widest text-muted-foreground">
              BLUEPRINT
            </div>
            <div className="mt-1 text-sm text-muted-foreground">
              Explorable map, plan and tables from the saved JSON.
            </div>
          </div>
          <DeckButton
            onClick={() => void save()}
            disabled={busy}
            className={cn(pill, "bg-primary text-primary-foreground")}
          >
            {busy ? "Validating…" : "Save & validate"}
          </DeckButton>
        </div>

        <Canvas document={document} tab={tab} setTab={setTab} onStatus={setStatus} />

        <details className="mt-4 border border-border bg-background">
          <summary className="cursor-pointer p-3 font-mono text-[10px] uppercase tracking-widest text-muted-foreground">
            Blueprint JSON
          </summary>
          <textarea
            value={document}
            onChange={(event) => setDocument(event.target.value)}
            spellCheck={false}
            className="block h-64 w-full resize-y border-t border-border bg-background p-4 font-mono text-xs leading-6 outline-none focus:border-primary"
          />
        </details>

        {message && (
          <div className="mt-3 border border-border bg-background p-3 text-sm text-muted-foreground">
            {message}
          </div>
        )}
      </div>
    </section>
  );
}

function Canvas({
  document,
  tab,
  setTab,
  onStatus,
}: {
  document: string;
  tab: string;
  setTab: (tab: string) => void;
  onStatus: (key: string, node: string, status: string) => void;
}) {
  let value: BPDoc = {};
  let broken: string | null = null;
  try {
    value = JSON.parse(document) as BPDoc;
  } catch {
    broken = "The canvas appears when the JSON is valid.";
  }

  if (broken) {
    return (
      <div className="mt-4 border border-dashed border-border p-4 text-xs text-muted-foreground">
        {broken}
      </div>
    );
  }

  if (!isV2(value)) return <BlueprintGraph document={document} />;

  const nodes = (value.nodes ?? []).filter((node) => node && typeof node.id === "string");
  const flows = (value.flows ?? value.edges ?? []).filter(Boolean) as BPFlow[];
  const views = value.views ?? [];
  const viewsWithMap = views.length ? views : [{ id: "map", type: "map", title: "The map" }];
  const active = viewsWithMap.find((view) => view.id === tab) ?? viewsWithMap[0];

  return (
    <div className="mt-4 border border-border bg-background">
      <header className="border-b border-border p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="truncate text-lg font-semibold">
              {String(value.title ?? value.name ?? "Untitled blueprint")}
            </h2>
            {value.summary && (
              <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{value.summary}</p>
            )}
          </div>
          {value.key && (
            <span className="border border-border px-2 py-0.5 font-mono text-[10px] text-muted-foreground">
              {value.key}
            </span>
          )}
        </div>
        {value.banner && (
          <div className="mt-3 border border-foreground/40 bg-secondary/10 p-2 text-xs text-foreground">
            {value.banner}
          </div>
        )}
        {(value.legend ?? []).length > 0 && (
          <div className="mt-3 flex flex-wrap gap-3">
            {(value.legend ?? []).map((entry, index) => (
              <span
                key={index}
                className="flex items-center gap-1.5 font-mono text-[10px] text-muted-foreground"
              >
                <span
                  className="h-2 w-2"
                  style={{ background: TONE[entry.tone ?? ""] ?? "var(--muted-foreground)" }}
                />
                {entry.label}
              </span>
            ))}
          </div>
        )}
      </header>

      {viewsWithMap.length > 1 && (
        <div className="flex flex-wrap gap-1 border-b border-border p-2">
          {viewsWithMap.map((view) => (
            <DeckButton
              key={view.id ?? view.title}
              onClick={() => setTab(String(view.id ?? ""))}
              className={cn(
                "h-9 rounded-full px-3 text-xs",
                active?.id === view.id
                  ? "bg-foreground font-semibold text-background"
                  : "text-muted-foreground",
              )}
            >
              {view.title ?? view.id ?? view.type}
            </DeckButton>
          ))}
        </div>
      )}

      <div className="p-4">
        {active?.type === "plan" ? (
          <PlanView nodes={nodes} flows={flows} phases={value.phases ?? []} />
        ) : active?.type === "table" ? (
          <TableView view={active} />
        ) : active?.type === "cards" ? (
          <CardsView view={active} decisions={value.decisions ?? []} />
        ) : active?.type === "trace" ? (
          <TraceView
            trace={(value.traces ?? []).find(
              (trace) => trace.id === (active.trace ?? value.traces?.[0]?.id),
            )}
          />
        ) : (
          <MapView
            nodes={nodes}
            flows={flows}
            phases={value.phases ?? []}
            traces={value.traces ?? []}
            docKey={String(value.key ?? "")}
            onStatus={onStatus}
          />
        )}
        {active?.note && (
          <div className="mt-3 font-mono text-[10px] text-muted-foreground">{active.note}</div>
        )}
      </div>
    </div>
  );
}

type Point = { x: number; y: number; w: number; h: number };

function MapView({
  nodes,
  flows,
  phases,
  traces,
  docKey,
  onStatus,
}: {
  nodes: BPNode[];
  flows: BPFlow[];
  phases: BPPhase[];
  traces: BPTrace[];
  docKey: string;
  onStatus: (key: string, node: string, status: string) => void;
}) {
  const [picked, setPicked] = useState<string | null>(null);
  const boxes = nodes.filter((node) => node.kind !== "zone" && node.kind !== "part");
  const zones = nodes.filter((node) => node.kind === "zone");
  const loose = boxes.filter(
    (node) => !node.parent || !zones.some((zone) => zone.id === node.parent),
  );

  const geometry = useMemo(() => {
    const boxW = 176;
    const boxH = 62;
    const gapY = 14;
    const zoneGap = 34;
    const headerH = 34;
    const pad = 12;
    const groups = [
      ...zones.map((zone) => ({
        id: zone.id,
        title: labelOf(zone),
        sub: zone.sub ?? [],
        tone: zone.tone,
        phase: zone.phase,
        items: boxes.filter((node) => node.parent === zone.id),
      })),
      ...(loose.length
        ? [
            {
              id: "__loose",
              title: "Elsewhere",
              sub: [] as string[],
              tone: undefined,
              phase: undefined,
              items: loose,
            },
          ]
        : []),
    ];
    const positions = new Map<string, Point>();
    let x = 0;
    let height = 0;
    const frame = groups.map((group) => {
      const count = Math.max(1, group.items.length);
      const zoneHeight = headerH + count * (boxH + gapY) - gapY + pad * 2;
      const rect = { x, y: 0, w: boxW + pad * 2, h: zoneHeight };
      group.items.forEach((node, index) => {
        positions.set(node.id, {
          x: x + pad,
          y: headerH + pad + index * (boxH + gapY),
          w: boxW,
          h: boxH,
        });
      });
      x += rect.w + zoneGap;
      height = Math.max(height, zoneHeight);
      return { ...group, rect };
    });
    return { frame, positions, width: Math.max(640, x - zoneGap), height: Math.max(180, height) };
  }, [zones, boxes, loose]);

  const pickedNode = picked ? (boxes.find((node) => node.id === picked) ?? null) : null;
  const phaseName = (n?: number) => phases.find((phase) => phase.n === n)?.name;

  return (
    <div className="grid gap-4 @7xl:grid-cols-[minmax(0,1fr)_18rem]">
      <div className="min-w-0 overflow-x-auto">
        <svg
          viewBox={`0 0 ${geometry.width} ${geometry.height}`}
          className="h-auto w-full min-w-[40rem]"
          role="img"
          aria-label="Blueprint map"
        >
          <defs>
            <marker
              id="bp-flow-arrow"
              markerWidth="8"
              markerHeight="8"
              refX="7"
              refY="4"
              orient="auto"
            >
              <path d="M0,0 L8,4 L0,8 z" fill="var(--muted-foreground)" />
            </marker>
          </defs>

          {geometry.frame.map((group) => (
            <g key={group.id}>
              <rect
                x={group.rect.x}
                y={group.rect.y}
                width={group.rect.w}
                height={group.rect.h}
                rx="10"
                fill="var(--background)"
                stroke={TONE[group.tone ?? ""] ?? "var(--border)"}
                strokeDasharray={group.tone === "later" ? "6 4" : undefined}
                strokeOpacity={group.tone ? 0.55 : 1}
              />
              <text
                x={group.rect.x + 12}
                y={22}
                fill="var(--foreground)"
                fontSize="11"
                fontFamily="var(--font-mono, monospace)"
              >
                {group.title.toUpperCase()}
              </text>
              {group.sub.length > 0 && (
                <text x={group.rect.x + 12} y={34} fill="var(--muted-foreground)" fontSize="8">
                  {group.sub.join(" · ").slice(0, 46)}
                </text>
              )}
            </g>
          ))}

          {flows.map((flow, index) => {
            const source = flowFrom(flow)
              ? geometry.positions.get(String(flowFrom(flow)))
              : undefined;
            const target = flowTo(flow) ? geometry.positions.get(String(flowTo(flow))) : undefined;
            if (!source || !target || source === target) return null;
            const forward = target.x >= source.x;
            const x1 = forward ? source.x + source.w : source.x;
            const y1 = source.y + source.h / 2;
            const x2 = forward ? target.x : target.x + target.w;
            const y2 = target.y + target.h / 2;
            const bend = Math.max(40, Math.abs(x2 - x1) / 2);
            const path = `M ${x1} ${y1} C ${forward ? x1 + bend : x1 - bend} ${y1}, ${forward ? x2 - bend : x2 + bend} ${y2}, ${x2} ${y2}`;
            return (
              <g key={flow.id ?? index}>
                <path
                  d={path}
                  fill="none"
                  stroke={TONE[flow.kind ?? ""] ?? "var(--muted-foreground)"}
                  strokeWidth={flow.animated ? 2.4 : 1.4}
                  strokeDasharray={flow.animated ? "5 4" : undefined}
                  markerEnd="url(#bp-flow-arrow)"
                />
                {flow.label && (
                  <text
                    x={(x1 + x2) / 2}
                    y={(y1 + y2) / 2 - 4}
                    textAnchor="middle"
                    fill="var(--muted-foreground)"
                    fontSize="8.5"
                  >
                    {flow.label.slice(0, 34)}
                  </text>
                )}
                {flow.n != null && (
                  <g>
                    <circle
                      cx={(x1 + x2) / 2}
                      cy={(y1 + y2) / 2 + 9}
                      r="7"
                      fill="var(--card)"
                      stroke="var(--border)"
                    />
                    <text
                      x={(x1 + x2) / 2}
                      y={(y1 + y2) / 2 + 12}
                      textAnchor="middle"
                      fill="var(--muted-foreground)"
                      fontSize="8"
                    >
                      {flow.n}
                    </text>
                  </g>
                )}
              </g>
            );
          })}

          {boxes.map((node) => {
            const point = geometry.positions.get(node.id);
            if (!point) return null;
            const color = toneOf(node);
            return (
              <g
                key={node.id}
                onClick={() => setPicked(node.id)}
                className="cursor-pointer"
                opacity={node.tone === "later" ? 0.65 : 1}
              >
                <rect
                  x={point.x}
                  y={point.y}
                  width={point.w}
                  height={point.h}
                  rx="7"
                  fill="var(--card)"
                  stroke={picked === node.id ? "var(--foreground)" : color}
                  strokeWidth={picked === node.id ? 2 : 1}
                />
                <rect x={point.x} y={point.y} width="3" height={point.h} rx="1.5" fill={color} />
                <text
                  x={point.x + 12}
                  y={point.y + 20}
                  fill="var(--foreground)"
                  fontSize="10.5"
                  fontWeight="600"
                >
                  {labelOf(node).slice(0, 22)}
                </text>
                <text
                  x={point.x + 12}
                  y={point.y + 36}
                  fill="var(--muted-foreground)"
                  fontSize="8.2"
                >
                  {String(node.sub?.[0] ?? node.does ?? "").slice(0, 36)}
                </text>
                <text
                  x={point.x + 12}
                  y={point.y + 51}
                  fill="var(--muted-foreground)"
                  fontSize="7.5"
                >
                  {[node.state, phaseName(node.phase)].filter(Boolean).join(" · ")}
                </text>
                {node.status && (
                  <circle
                    cx={point.x + point.w - 12}
                    cy={point.y + 13}
                    r="4"
                    fill={STATUS[node.status] ?? "var(--muted-foreground)"}
                  />
                )}
                {(node.details?.length ?? 0) > 0 && (
                  <text
                    x={point.x + point.w - 12}
                    y={point.y + point.h - 9}
                    textAnchor="end"
                    fill="var(--muted-foreground)"
                    fontSize="7.5"
                  >
                    {node.details?.length} notes
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>

      <aside className="border border-border bg-card p-3">
        {pickedNode ? (
          <div>
            <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">
              {pickedNode.kind ?? "box"} · {pickedNode.status ?? "no status"}
            </div>
            <div className="mt-1 text-base font-semibold">{labelOf(pickedNode)}</div>
            {pickedNode.does && <p className="mt-2 text-sm">{pickedNode.does}</p>}
            {(pickedNode.sub ?? []).length > 0 && (
              <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
                {(pickedNode.sub ?? []).map((line, index) => (
                  <li key={index}>{line}</li>
                ))}
              </ul>
            )}
            {pickedNode.cost && (
              <div className="mt-3 border-t border-border pt-2 font-mono text-[10px] text-muted-foreground">
                COST · {pickedNode.cost}
              </div>
            )}
            {pickedNode.risk && (
              <div className="mt-1 font-mono text-[10px] text-foreground">
                RISK · {pickedNode.risk}
              </div>
            )}
            {(pickedNode.details ?? []).length > 0 && (
              <ul className="mt-2 space-y-1 border-t border-border pt-2 text-xs">
                {(pickedNode.details ?? []).map((line, index) => (
                  <li key={index}>{line}</li>
                ))}
              </ul>
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              {Object.entries(STATUS).map(([status, color]) => (
                <DeckButton
                  key={status}
                  onClick={() => onStatus(docKey, pickedNode.id, status)}
                  className="flex items-center gap-1 font-mono text-[9px] uppercase text-muted-foreground"
                >
                  <span className="h-2 w-2" style={{ background: color }} />
                  {status}
                </DeckButton>
              ))}
            </div>
          </div>
        ) : (
          <div className="text-xs text-muted-foreground">
            Pick a box to read what it does and where it sits.
            {traces.length > 0 && (
              <div className="mt-2">{traces.length} trace(s) in the other views.</div>
            )}
          </div>
        )}
      </aside>
    </div>
  );
}

function PlanView({
  nodes,
  flows,
  phases,
}: {
  nodes: BPNode[];
  flows: BPFlow[];
  phases: BPPhase[];
}) {
  if (!phases.length) {
    return <div className="text-sm text-muted-foreground">This blueprint has no phases.</div>;
  }
  return (
    <div className="grid gap-3 @3xl:grid-cols-2 @7xl:grid-cols-4">
      {phases.map((phase) => {
        const phaseNodes = nodes.filter((node) => node.phase === phase.n);
        const phaseFlows = flows.filter((flow) => flow.phase === phase.n);
        return (
          <div key={phase.n} className="border border-border bg-card p-3">
            <div className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">
              Phase {phase.n}
              {phase.hours ? ` · ${phase.hours} h` : ""}
            </div>
            <div className="mt-1 font-semibold">{phase.name ?? "Unnamed phase"}</div>
            {phase.caption && <p className="mt-1 text-xs text-muted-foreground">{phase.caption}</p>}
            <div className="mt-3 space-y-1.5">
              {phaseNodes.map((node) => (
                <div
                  key={node.id}
                  className="border-l-2 pl-2 text-sm"
                  style={{ borderColor: toneOf(node) }}
                >
                  {labelOf(node)}
                </div>
              ))}
              {!phaseNodes.length && (
                <div className="text-xs text-muted-foreground">Nothing starts in this phase.</div>
              )}
            </div>
            {phaseFlows.length > 0 && (
              <div className="mt-3 border-t border-border pt-2 font-mono text-[9px] text-muted-foreground">
                {phaseFlows
                  .map((flow) => flow.label)
                  .filter(Boolean)
                  .join(" · ")}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function TableView({ view }: { view: BPView }) {
  const head = view.head ?? [];
  const rows = view.rows ?? [];
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr>
            {head.map((cell, index) => (
              <th
                key={index}
                className="border border-border bg-card p-2 text-left font-mono text-[10px] uppercase tracking-widest text-muted-foreground"
              >
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {(Array.isArray(row) ? row : []).map((cell, cellIndex) => (
                <td key={cellIndex} className="border border-border p-2 align-top">
                  {String(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <div className="p-4 text-sm text-muted-foreground">No rows.</div>}
    </div>
  );
}

function CardsView({ view, decisions }: { view: BPView; decisions: BPDoc["decisions"] }) {
  return (
    <div className="grid gap-3 @3xl:grid-cols-2">
      {(view.cards ?? []).map((card, index) => (
        <div
          key={index}
          className={cn(
            "border p-3",
            card.tone === "warn" ? "border-foreground/50" : "border-border",
            "bg-card",
          )}
        >
          <div className={cn("font-semibold", card.tone === "warn" && "text-foreground")}>
            {card.title}
          </div>
          <ul className="mt-2 space-y-1 text-sm text-muted-foreground">
            {(card.items ?? []).map((item, itemIndex) => (
              <li key={itemIndex}>· {item}</li>
            ))}
          </ul>
        </div>
      ))}
      {view.decisions &&
        (decisions ?? []).map((decision) => (
          <div
            key={decision.id}
            className="border border-primary/40 bg-primary/5 p-3 @3xl:col-span-2"
          >
            <div className="font-semibold">{decision.q}</div>
            <div className="mt-1 text-sm text-muted-foreground">
              Options: {(decision.options ?? []).join(" · ")}
            </div>
            {decision.rec && (
              <div className="mt-1 font-mono text-[10px] uppercase tracking-widest text-primary">
                Recommends {decision.rec}
              </div>
            )}
          </div>
        ))}
    </div>
  );
}

function TraceView({ trace }: { trace?: BPTrace | undefined }) {
  if (!trace)
    return <div className="text-sm text-muted-foreground">No trace in this blueprint.</div>;
  return (
    <div>
      <div className="mb-3 font-semibold">{trace.title}</div>
      <ol className="space-y-2">
        {(trace.steps ?? []).map((step, index) => (
          <li key={index} className="border border-border bg-card p-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="grid h-5 w-5 place-items-center bg-foreground font-mono text-[10px] text-background">
                {index + 1}
              </span>
              <span className="font-semibold">{step.title}</span>
              {(step.where ?? []).length > 0 && (
                <span className="font-mono text-[10px] text-muted-foreground">
                  {(step.where ?? []).join(" · ")}
                </span>
              )}
            </div>
            {step.text && <p className="mt-1 text-sm text-muted-foreground">{step.text}</p>}
            {step.code && (
              <pre className="mt-2 overflow-x-auto border border-border bg-background p-2 font-mono text-[10px]">
                {step.code}
              </pre>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}

function BlueprintGraph({ document }: { document: string }) {
  let value: {
    nodes?: { id?: string; name?: string; label?: string }[];
    edges?: { source?: string; target?: string }[];
  } = {};
  try {
    value = JSON.parse(document);
  } catch {
    return (
      <div className="mt-4 border border-dashed border-border p-4 text-xs text-muted-foreground">
        Graph preview appears after the JSON is valid.
      </div>
    );
  }
  const nodes = Array.isArray(value.nodes)
    ? value.nodes.filter((node) => node && typeof node.id === "string")
    : [];
  const positions = new Map(
    nodes.map((node, index) => [
      node.id!,
      { x: 90 + (index % 4) * 180, y: 70 + Math.floor(index / 4) * 100 },
    ]),
  );
  return (
    <div className="mt-4 border border-border bg-background p-3">
      <div className="mb-2 font-mono text-[11px] tracking-widest text-muted-foreground">
        GRAPH PREVIEW · {nodes.length} NODES
      </div>
      {nodes.length ? (
        <svg
          viewBox={`0 0 ${Math.max(720, Math.ceil(nodes.length / 4) * 180)} ${Math.max(160, Math.ceil(nodes.length / 4) * 100 + 50)}`}
          className="h-56 w-full"
        >
          <defs>
            <marker
              id="blueprint-arrow"
              markerWidth="8"
              markerHeight="8"
              refX="7"
              refY="4"
              orient="auto"
            >
              <path d="M0,0 L8,4 L0,8 z" fill="var(--primary)" />
            </marker>
          </defs>
          {(value.edges ?? []).map((edge, index) => {
            const source = edge.source ? positions.get(edge.source) : undefined;
            const target = edge.target ? positions.get(edge.target) : undefined;
            return source && target ? (
              <line
                key={index}
                x1={source.x}
                y1={source.y}
                x2={target.x}
                y2={target.y}
                stroke="var(--primary)"
                strokeWidth="2"
                markerEnd="url(#blueprint-arrow)"
              />
            ) : null;
          })}
          {nodes.map((node) => {
            const point = positions.get(node.id!);
            if (!point) return null;
            return (
              <g key={node.id}>
                <rect
                  x={point.x - 62}
                  y={point.y - 24}
                  width="124"
                  height="48"
                  rx="8"
                  fill="var(--card)"
                  stroke="var(--border)"
                />
                <text
                  x={point.x}
                  y={point.y + 4}
                  textAnchor="middle"
                  fill="var(--foreground)"
                  fontSize="11"
                >
                  {String(node.name ?? node.label ?? node.id).slice(0, 18)}
                </text>
              </g>
            );
          })}
        </svg>
      ) : (
        <div className="p-4 text-xs text-muted-foreground">No nodes in this blueprint.</div>
      )}
      <div className="mt-2 font-mono text-[10px] text-muted-foreground">
        Rendered from the saved blueprint JSON; missing edge references remain visible through
        validation errors.
      </div>
    </div>
  );
}
