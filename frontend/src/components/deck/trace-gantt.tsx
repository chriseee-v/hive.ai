import type { TraceNode } from "@/components/ui/ai-thinking-and-tool-calls";

export type TimedTraceNode = TraceNode & { start?: number; end?: number };

const COLORS: Record<string, string> = {
  reasoning: "#a78bfa",
  tool: "#38bdf8",
  output: "#34d399",
  error: "#f87171",
  done: "#4ade80",
  step: "#facc15",
  search: "#fbbf24",
};

function fmtClock(ms: number): string {
  const d = new Date(ms);
  return d.toLocaleTimeString([], { hour12: false });
}

/**
 * Gantt-style traceability view: one horizontal bar per trace step, positioned
 * by the real task-event timestamps the backend records (created_at per
 * event). Older traces without timestamps fall back to equal sequence slots
 * and are labelled as such — durations are never invented.
 */
export function TraceGantt({ nodes }: { nodes: TimedTraceNode[] }) {
  const timed = nodes.filter((n) => typeof n.start === "number" && Number.isFinite(n.start));
  const hasTimes = timed.length >= 2;
  const min = hasTimes ? Math.min(...timed.map((n) => n.start as number)) : 0;
  const max = hasTimes ? Math.max(...timed.map((n) => n.end ?? n.start ?? 0)) : 0;
  const span = Math.max(max - min, 1);

  return (
    <div className="rounded-md border border-border bg-background/60 p-2" aria-label="Trace timeline">
      <div className="mb-1 flex items-center justify-between font-mono text-[9px] uppercase tracking-widest text-muted-foreground">
        <span>Trace timeline</span>
        <span>{hasTimes ? `${(span / 1000).toFixed(1)}s` : "sequence order (no timestamps)"}</span>
      </div>
      <div className="space-y-1">
        {nodes.map((n, i) => {
          const left = hasTimes ? ((n.start ?? min) - min) / span : i / Math.max(nodes.length, 1);
          const width = hasTimes
            ? Math.max(((n.end ?? n.start ?? min) - (n.start ?? min)) / span, 0.015)
            : 1 / Math.max(nodes.length, 1);
          const color = n.type === "error" || n.status === "failed" ? COLORS.error : COLORS[n.type] || "#94a3b8";
          const label = n.title || n.type;
          const timing = hasTimes && typeof n.start === "number"
            ? `${fmtClock(n.start)} → ${fmtClock(n.end ?? n.start)} (${(((n.end ?? n.start) - n.start) / 1000).toFixed(1)}s)`
            : "sequence step";
          return (
            <div key={n.id || i} className="grid grid-cols-[150px_1fr] items-center gap-2" title={`${label} — ${timing}${n.detail ? `\n${n.detail.slice(0, 300)}` : ""}`}>
              <div className="truncate text-[10px] text-muted-foreground">{label}</div>
              <div className="relative h-3.5 rounded bg-muted/30">
                <div
                  className={`absolute top-0.5 h-2.5 rounded ${n.status === "running" ? "animate-pulse" : ""}`}
                  style={{ left: `${left * 100}%`, width: `${width * 100}%`, background: color, opacity: 0.85 }}
                />
              </div>
            </div>
          );
        })}
      </div>
      {nodes.length === 0 && <div className="text-[11px] text-muted-foreground">No trace steps yet.</div>}
    </div>
  );
}
