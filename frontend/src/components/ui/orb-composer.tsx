import { useEffect, useRef } from "react";
import { Mic, Pencil, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export type ComposerAgent = { id: string; name: string };

function Orb({ state }: { state: "idle" | "typing" | "listening" | "working" }) {
  const ref = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef(state);
  stateRef.current = state;

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const size = 44;
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    let t = 0;
    let raf = 0;
    const particles = Array.from({ length: 14 }, (_, i) => ({
      angle: (i / 14) * Math.PI * 2,
      radius: 9 + (i % 4) * 3.2,
      speed: 0.008 + (i % 5) * 0.004,
      size: 0.7 + (i % 3) * 0.5,
    }));

    const draw = () => {
      t += 1;
      const mode = stateRef.current;
      const boost = mode === "working" ? 1 : mode === "listening" ? 0.8 : mode === "typing" ? 0.5 : 0.25;
      ctx.clearRect(0, 0, size, size);
      const cx = size / 2, cy = size / 2;

      // soft halo
      const glow = ctx.createRadialGradient(cx, cy, 2, cx, cy, 20);
      glow.addColorStop(0, `rgba(255,255,255,${0.28 * boost + 0.06})`);
      glow.addColorStop(1, "rgba(255,255,255,0)");
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(cx, cy, 20, 0, Math.PI * 2);
      ctx.fill();

      // core
      const pulse = 1 + Math.sin(t * 0.05) * 0.12 * boost;
      ctx.beginPath();
      ctx.arc(cx, cy, 4.2 * pulse, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(255,255,255,${0.75 + boost * 0.2})`;
      ctx.fill();

      // orbiting particles
      for (const p of particles) {
        p.angle += p.speed * (0.6 + boost * 1.6);
        const x = cx + Math.cos(p.angle) * p.radius;
        const y = cy + Math.sin(p.angle * 1.1) * p.radius * 0.72;
        ctx.beginPath();
        ctx.arc(x, y, p.size + boost * 0.5, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(255,255,255,${0.25 + boost * 0.5})`;
        ctx.fill();
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, []);

  return <canvas ref={ref} style={{ width: 44, height: 44 }} className="shrink-0" aria-hidden="true" />;
}

export function OrbComposer({
  agents,
  agentId,
  onAgentChange,
  models,
  model,
  onModelChange,
  modelEditable,
  value,
  onChange,
  onSend,
  onMic,
  micBusy,
  busy,
  onEditAgent,
  placeholder = "What would you like me to do?",
}: {
  agents: ComposerAgent[];
  agentId: string;
  onAgentChange: (id: string) => void;
  models: string[];
  model: string;
  onModelChange: (model: string) => void;
  modelEditable: boolean;
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onMic: () => void;
  micBusy: boolean;
  busy: boolean;
  onEditAgent: () => void;
  placeholder?: string;
}) {
  const state = busy || micBusy ? "working" : micBusy ? "listening" : value.trim() ? "typing" : "idle";
  const options = Array.from(new Set([model, ...models].filter(Boolean)));

  return (
    <div className="rounded-2xl border border-border bg-background/80 p-2 shadow-lg backdrop-blur">
      <div className="flex items-center gap-2 px-1 pb-1">
        <Orb state={micBusy ? "listening" : state} />
        <label className="sr-only" htmlFor="composer-agent">Agent</label>
        <select
          id="composer-agent"
          value={agentId}
          onChange={(e) => onAgentChange(e.target.value)}
          className="h-7 max-w-[150px] truncate rounded-full border border-border bg-card px-2 text-[11px] outline-none hover:border-primary/50"
        >
          {agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select>
        <label className="sr-only" htmlFor="composer-model">Model</label>
        <select
          id="composer-model"
          value={model}
          onChange={(e) => onModelChange(e.target.value)}
          disabled={!modelEditable}
          title={modelEditable ? "Model for this agent" : "Models can be changed for built agents only"}
          className="h-7 max-w-[170px] truncate rounded-full border border-border bg-card px-2 font-mono text-[10px] text-muted-foreground outline-none hover:border-primary/50 disabled:opacity-50"
        >
          {options.length === 0 && <option value="">default model</option>}
          {options.map((m) => <option key={m} value={m}>{m}</option>)}
        </select>
        <Button variant="ghost" size="icon" className="ml-auto h-7 w-7" title="Edit agent details" aria-label="Edit agent details" onClick={onEditAgent}>
          <Pencil size={13} />
        </Button>
      </div>
      <div className="flex items-end gap-2 rounded-xl border border-border bg-card/60 p-1.5">
        <textarea
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); onSend(); } }}
          placeholder={placeholder}
          rows={1}
          className="max-h-32 min-h-[38px] flex-1 resize-none bg-transparent px-2 py-2 text-sm outline-none"
        />
        <Button size="icon" variant="ghost" title="Voice input" aria-label="Voice input" disabled={micBusy} onClick={onMic}>
          <Mic size={17} className={cn(micBusy && "animate-pulse text-primary")} />
        </Button>
        <Button size="icon" onClick={onSend} disabled={busy || !value.trim() || !agentId} aria-label="Send">
          <Send size={17} />
        </Button>
      </div>
    </div>
  );
}
