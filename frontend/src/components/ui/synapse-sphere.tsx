import { useEffect, useRef } from "react";

export type SynapseNode = { id: string; label: string; text: string };

type Point = { node: SynapseNode; x: number; y: number; z: number; act: number; sx: number; sy: number; persp: number };

/** Interactive spherical synapse network rendered on a canvas. */
export function SynapseSphere({
  nodes,
  onHover,
  className,
}: {
  nodes: SynapseNode[];
  onHover?: (node: { label: string; text: string } | null) => void;
  className?: string;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const nodesRef = useRef<SynapseNode[]>(nodes);
  nodesRef.current = nodes;
  const hoverRef = useRef(onHover);
  hoverRef.current = onHover;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let width = 0, height = 0, dpr = 1;
    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      dpr = window.devicePixelRatio || 1;
      width = Math.max(1, rect.width);
      height = Math.max(1, rect.height);
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);

    const mouse = { x: -9999, y: -9999 };
    const onMove = (e: PointerEvent) => {
      const rect = canvas.getBoundingClientRect();
      mouse.x = e.clientX - rect.left;
      mouse.y = e.clientY - rect.top;
    };
    const onLeave = () => { mouse.x = -9999; mouse.y = -9999; };
    canvas.addEventListener("pointermove", onMove);
    canvas.addEventListener("pointerleave", onLeave);

    let points: Point[] = [];
    let edges: [number, number][] = [];
    let pulses: { a: number; b: number; t: number; speed: number }[] = [];
    let rotation = 0;
    let raf = 0;
    let lastHover = "";

    const build = (count: number) => {
      const golden = Math.PI * (3 - Math.sqrt(5));
      points = Array.from({ length: count }, (_, i) => {
        const y = count === 1 ? 0 : 1 - (i / (count - 1)) * 2;
        const radius = Math.sqrt(Math.max(0, 1 - y * y));
        const theta = golden * i;
        const source = nodesRef.current[i] || { id: String(i), label: "fact", text: "" };
        return { node: source, x: Math.cos(theta) * radius, y, z: Math.sin(theta) * radius, act: 0, sx: 0, sy: 0, persp: 1 };
      });
      edges = [];
      for (let i = 0; i < points.length; i++) {
        const distances = points
          .map((p, j) => ({ j, d: (p.x - points[i]!.x) ** 2 + (p.y - points[i]!.y) ** 2 + (p.z - points[i]!.z) ** 2 }))
          .filter((x) => x.j !== i)
          .sort((a, b) => a.d - b.d)
          .slice(0, 2);
        for (const { j } of distances) if (!edges.some(([a, b]) => (a === i && b === j) || (a === j && b === i))) edges.push([i, j]);
      }
      pulses = [];
    };

    const project = (p: Point, sinX: number, cosX: number, sinY: number, cosY: number, cx: number, cy: number, R: number) => {
      const x1 = p.x * cosY + p.z * sinY;
      const z1 = -p.x * sinY + p.z * cosY;
      const y1 = p.y * cosX - z1 * sinX;
      const z2 = p.y * sinX + z1 * cosX;
      const persp = 1 / (1 - z2 * 0.38);
      p.sx = cx + x1 * R * persp;
      p.sy = cy + y1 * R * persp;
      p.persp = persp;
      p.z = z2;
    };

    const draw = () => {
      const target = nodesRef.current;
      if (points.length !== target.length) build(target.length);
      points.forEach((p, i) => { const n = target[i]; if (n) p.node = n; });
      rotation += 0.0045;
      const sinY = Math.sin(rotation), cosY = Math.cos(rotation);
      const sinX = Math.sin(rotation * 0.37), cosX = Math.cos(rotation * 0.37);
      const cx = width / 2, cy = height / 2;
      const R = Math.min(width, height) * 0.44;

      for (const p of points) {
        project(p, sinX, cosX, sinY, cosY, cx, cy, R);
        const d = Math.hypot(p.sx - mouse.x, p.sy - mouse.y);
        const want = Math.max(0, 1 - d / 110);
        p.act += (want - p.act) * 0.08;
      }

      ctx.clearRect(0, 0, width, height);
      // faint sphere silhouette
      ctx.beginPath();
      ctx.arc(cx, cy, R, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(255,255,255,0.06)";
      ctx.lineWidth = 1;
      ctx.stroke();

      for (const [a, b] of edges) {
        const pa = points[a], pb = points[b];
        if (!pa || !pb) continue;
        const alpha = 0.03 + Math.max(pa.act, pb.act) * 0.28;
        ctx.beginPath();
        ctx.moveTo(pa.sx, pa.sy);
        ctx.lineTo(pb.sx, pb.sy);
        ctx.strokeStyle = `rgba(255,255,255,${alpha.toFixed(3)})`;
        ctx.lineWidth = 0.6;
        ctx.stroke();
      }

      // spawn pulses on excited edges
      for (const [a, b] of edges) {
        const pa = points[a], pb = points[b];
        if (!pa || !pb) continue;
        if (Math.max(pa.act, pb.act) > 0.35 && Math.random() > 0.985) pulses.push({ a, b, t: 0, speed: 0.012 + Math.random() * 0.012 });
      }
      pulses = pulses.filter((p) => p.t < 1);
      for (const pulse of pulses) {
        const pa = points[pulse.a], pb = points[pulse.b];
        if (!pa || !pb) continue;
        pulse.t += pulse.speed;
        const x = pa.sx + (pb.sx - pa.sx) * pulse.t;
        const y = pa.sy + (pb.sy - pa.sy) * pulse.t;
        ctx.beginPath();
        ctx.arc(x, y, 1.6, 0, Math.PI * 2);
        ctx.fillStyle = "rgba(255,255,255,0.95)";
        ctx.fill();
      }

      // far nodes first for a sense of depth
      const ordered = [...points].sort((a, b) => a.z - b.z);
      let hovered: Point | null = null;
      let hoveredDist = 14;
      for (const p of ordered) {
        const base = p.node.label === "Activity" ? 2.6 : p.node.label === "Outcomes" ? 2.2 : p.node.label === "Wiki" ? 2.4 : 1.7;
        const r = Math.max(0.8, base * p.persp);
        const alpha = Math.min(1, 0.18 + (p.z + 1) * 0.22 + p.act * 0.7);
        ctx.beginPath();
        ctx.arc(p.sx, p.sy, r + p.act * 2, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(255,255,255,${alpha.toFixed(3)})`;
        ctx.fill();
        const d = Math.hypot(p.sx - mouse.x, p.sy - mouse.y);
        if (d < hoveredDist) { hoveredDist = d; hovered = p; }
      }
      if (hovered) {
        ctx.beginPath();
        ctx.arc(hovered.sx, hovered.sy, 6, 0, Math.PI * 2);
        ctx.strokeStyle = "rgba(255,255,255,0.8)";
        ctx.lineWidth = 1;
        ctx.stroke();
      }
      const key = hovered ? hovered.node.id : "";
      if (key !== lastHover) {
        lastHover = key;
        hoverRef.current?.(hovered ? { label: hovered.node.label, text: hovered.node.text } : null);
      }

      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(raf);
      observer.disconnect();
      canvas.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("pointerleave", onLeave);
    };
  }, []);

  return <canvas ref={canvasRef} className={className} role="img" aria-label="Interactive spherical synapse network" />;
}
