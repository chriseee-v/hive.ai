"use client";

import * as React from "react";
import {
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileText,
  Globe,
  Loader2,
  Search,
  Terminal,
  Wrench,
  XCircle,
} from "lucide-react";
import { cn } from "@/lib/utils";

export type TraceNode = {
  id?: string;
  type: "reasoning" | "step" | "tool" | "search" | "output" | "error" | "done" | (string & {});
  title?: string;
  primary?: string;
  secondary?: string;
  toolName?: string;
  args?: unknown;
  detail?: string;
  status?: "pending" | "running" | "completed" | "failed";
};

export type AgentPhase = { trace: TraceNode[]; message?: string };

function NodeIcon({ type, status }: { type: TraceNode["type"]; status?: TraceNode["status"] }) {
  if (status === "running") return <Loader2 size={13} className="animate-spin text-primary" />;
  if (status === "completed" || type === "done") return <CheckCircle2 size={13} className="text-primary" />;
  if (status === "failed" || type === "error") return <XCircle size={13} className="text-destructive" />;
  if (type === "reasoning") return <Brain size={13} className="text-muted-foreground" />;
  if (type === "search") return <Search size={13} className="text-muted-foreground" />;
  if (type === "tool") return <Wrench size={13} className="text-muted-foreground" />;
  if (type === "output") return <Terminal size={13} className="text-muted-foreground" />;
  if (type === "step") return <Globe size={13} className="text-muted-foreground" />;
  return <FileText size={13} className="text-muted-foreground" />;
}

export function ThinkingState({
  nodes = [],
  workingLabel = "Working...",
  defaultExpanded = true,
  autoPlay = true,
  className,
}: {
  nodes?: TraceNode[];
  workingLabel?: string | undefined;
  defaultExpanded?: boolean;
  autoPlay?: boolean;
  className?: string;
}) {
  void autoPlay;
  const [open, setOpen] = React.useState(defaultExpanded);
  const [expanded, setExpanded] = React.useState<Record<number, boolean>>({});
  if (!nodes.length) return null;

  return (
    <div className={cn("overflow-hidden rounded-lg border border-border bg-card", className)}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-muted/30"
        aria-expanded={open}
      >
        {open ? <ChevronDown size={14} className="text-muted-foreground" /> : <ChevronRight size={14} className="text-muted-foreground" />}
        <Brain size={14} className="text-primary" />
        <span className="font-mono text-[10px] uppercase tracking-widest text-muted-foreground">Thinking &amp; actions</span>
        <span className="ml-auto truncate font-mono text-[10px] text-muted-foreground">{workingLabel}</span>
      </button>
      {open && (
        <div className="border-t border-border p-2">
          {nodes.map((node, i) => {
            const title = node.title || node.primary || node.toolName || node.type;
            const rawDetail = node.detail ?? node.secondary ?? (node.toolName && node.args ? JSON.stringify(node.args, null, 2) : "");
            const hasDetail = Boolean(rawDetail && String(rawDetail).trim());
            const isOpen = expanded[i] ?? (node.status === "running" || node.type === "reasoning");
            return (
              <div key={node.id || i} className="border-b border-border/50 last:border-0">
                <div className="flex items-start gap-2 rounded-md px-2 py-1.5 hover:bg-muted/30">
                  <NodeIcon type={node.type} status={node.status} />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-medium">{title}</span>
                      {node.status && <span className="font-mono text-[9px] uppercase text-muted-foreground">{node.status}</span>}
                    </div>
                    {hasDetail && !isOpen && <div className="mt-0.5 truncate text-[11px] text-muted-foreground">{String(rawDetail).replace(/\s+/g, " ").slice(0, 140)}</div>}
                  </div>
                  {hasDetail && (
                    <button
                      type="button"
                      onClick={() => setExpanded((m) => ({ ...m, [i]: !isOpen }))}
                      className="mt-0.5 text-muted-foreground hover:text-foreground"
                      aria-label="Toggle details"
                    >
                      {isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                    </button>
                  )}
                </div>
                {hasDetail && isOpen && (
                  <pre className="mx-2 mb-2 max-h-48 overflow-auto whitespace-pre-wrap rounded-md border border-border bg-background/60 p-2 font-mono text-[10px] leading-4 text-muted-foreground">
                    {String(rawDetail)}
                  </pre>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

/** Multi-phase compatibility wrapper used by the chat panel. */
export function AgentWorkflow({
  phases = [],
  workingLabel,
  className,
}: {
  phases: AgentPhase[];
  tools?: Record<string, unknown>;
  workingLabel?: string;
  onComplete?: () => void;
  className?: string;
}) {
  return (
    <div className={cn("flex w-full flex-col gap-2", className)}>
      {phases.map((phase, i) => (
        <div key={i} className="flex flex-col gap-2">
          <ThinkingState nodes={phase.trace} workingLabel={workingLabel} defaultExpanded />
          {phase.message && <div className="whitespace-pre-wrap text-sm">{phase.message}</div>}
        </div>
      ))}
    </div>
  );
}

/** Minimal markdown-ish renderer for agent messages (safe, no HTML injection). */
export function Markdown({ text, className }: { text: string; className?: string }) {
  const lines = String(text || "").split("\n");
  return (
    <div className={cn("space-y-2 whitespace-pre-wrap", className)}>
      {lines.map((line, i) => {
        const bullet = /^\s*[-*]\s+/.test(line);
        const heading = /^#{1,3}\s+/.test(line);
        const clean = line.replace(/^#{1,3}\s+/, "").replace(/^\s*[-*]\s+/, "");
        return (
          <div key={i} className={cn(heading && "font-semibold", bullet && "pl-4")}>
            {bullet ? `• ${clean}` : clean}
          </div>
        );
      })}
    </div>
  );
}
