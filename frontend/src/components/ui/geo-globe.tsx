"use client";

import * as React from "react";
import { Minus, Plus } from "lucide-react";
import { cn } from "@/lib/utils";

export type GlobeLocation = { id: string; label: string; text?: string; lat: number; lon: number; color?: string };
export type GlobeConnection = { id: string; from: string; to: string; color?: string };

type Vec = { x: number; y: number; z: number };
const DEG = Math.PI / 180;

function toVec(lat: number, lon: number): Vec {
  const phi = (90 - lat) * DEG;
  const theta = (lon + 180) * DEG;
  return { x: -Math.sin(phi) * Math.cos(theta), y: Math.cos(phi), z: Math.sin(phi) * Math.sin(theta) };
}

function rotate(v: Vec, lon: number, lat: number): Vec {
  const ly = lat * DEG;
  const lo = lon * DEG;
  const cy = Math.cos(ly), sy = Math.sin(ly);
  const y1 = v.y * cy - v.z * sy;
  const z1 = v.y * sy + v.z * cy;
  const cl = Math.cos(lo), sl = Math.sin(lo);
  return { x: v.x * cl + z1 * sl, y: y1, z: -v.x * sl + z1 * cl };
}

function project(v: Vec, R: number): { x: number; y: number; z: number } {
  return { x: 50 + v.x * R, y: 50 - v.y * R, z: v.z };
}

function arcPath(a: Vec, b: Vec, lon: number, lat: number, R: number): string {
  const dot = Math.max(-1, Math.min(1, a.x * b.x + a.y * b.y + a.z * b.z));
  const omega = Math.acos(dot);
  const so = Math.sin(omega) || 1e-6;
  const lift = 0.04 + 0.14 * (omega / Math.PI);
  let d = "";
  let started = false;
  for (let k = 0; k <= 36; k++) {
    const t = k / 36;
    const x = a.x * (Math.sin((1 - t) * omega) / so) + b.x * (Math.sin(t * omega) / so);
    const y = a.y * (Math.sin((1 - t) * omega) / so) + b.y * (Math.sin(t * omega) / so);
    const z = a.z * (Math.sin((1 - t) * omega) / so) + b.z * (Math.sin(t * omega) / so);
    const len = Math.hypot(x, y, z) || 1;
    const r = 1 + lift * Math.sin(Math.PI * t);
    const p = project(rotate({ x: (x / len) * r, y: (y / len) * r, z: (z / len) * r }, lon, lat), R);
    if (p.z < 0) { started = false; continue; }
    d += `${started ? " L" : " M"} ${p.x.toFixed(2)} ${p.y.toFixed(2)}`;
    started = true;
  }
  return d.trim();
}

export interface GeoGlobeProps {
  locations: GlobeLocation[];
  connections?: GlobeConnection[];
  autoRotate?: boolean;
  onHoverNode?: (loc: GlobeLocation | null) => void;
  className?: string;
}

/** SVG dotted globe: crisp white nodes, thin arcs with travelling packets. */
export function GeoGlobe({ locations, connections = [], autoRotate = false, onHoverNode, className }: GeoGlobeProps) {
  const [view, setView] = React.useState({ lon: 12, lat: 18, zoom: 1 });
  const hoverRef = React.useRef(onHoverNode);
  hoverRef.current = onHoverNode;

  // Faint unlit dots spread evenly over the whole sphere. They rotate with
  // the globe, so the glowing brain dots sit among them (no country shapes).
  const shellDots = React.useMemo(() => {
    const out: { x: number; y: number }[] = [];
    const golden = Math.PI * (3 - Math.sqrt(5));
    const count = 1400;
    const r = 47 * view.zoom;
    for (let i = 0; i < count; i++) {
      const y = 1 - (i / (count - 1)) * 2;
      const radius = Math.sqrt(Math.max(0, 1 - y * y));
      const theta = golden * i;
      const v = rotate({ x: Math.cos(theta) * radius, y, z: Math.sin(theta) * radius }, view.lon, view.lat);
      if (v.z > 0) out.push(project(v, r));
    }
    return out;
  }, [view.lon, view.lat, view.zoom]);
  const drag = React.useRef<{ x: number; y: number; id: number } | null>(null);
  const R = 47 * view.zoom;

  React.useEffect(() => {
    if (!autoRotate) return;
    const id = window.setInterval(() => setView((v) => ({ ...v, lon: v.lon + 0.12 })), 40);
    return () => window.clearInterval(id);
  }, [autoRotate]);

  const byId = React.useMemo(() => new Map(locations.map((l) => [l.id, l])), [locations]);

  const points = React.useMemo(() => locations.map((l) => ({
    loc: l,
    p: project(rotate(toVec(l.lat, l.lon), view.lon, view.lat), R),
  })).filter((x) => x.p.z > 0), [locations, view, R]);

  const arcs = React.useMemo(() => connections.flatMap((c) => {
    const a = byId.get(c.from);
    const b = byId.get(c.to);
    if (!a || !b) return [];
    const va = toVec(a.lat, a.lon);
    const vb = toVec(b.lat, b.lon);
    const cos = Math.max(-1, Math.min(1, va.x * vb.x + va.y * vb.y + va.z * vb.z));
    if (cos > 0.999 || cos < -0.999) return [];
    return [{
      id: c.id,
      color: c.color || "rgba(255,255,255,0.75)",
      d: arcPath(va, vb, view.lon, view.lat, R),
    }];
  }).filter((a) => a.d), [connections, byId, view, R]);

  const onDown = (e: React.PointerEvent<SVGSVGElement>) => {
    drag.current = { x: e.clientX, y: e.clientY, id: e.pointerId };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    setView((v) => ({ ...v, lon: v.lon + dx * 0.35, lat: Math.max(-70, Math.min(70, v.lat - dy * 0.35)) }));
    d.x = e.clientX;
    d.y = e.clientY;
  };
  const onUp = () => { drag.current = null; };
  const onWheel = (e: React.WheelEvent<SVGSVGElement>) => {
    // Page scrolling must never zoom the globe; only Ctrl/⌘ + wheel does.
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    setView((v) => ({ ...v, zoom: Math.max(0.7, Math.min(1.2, v.zoom * (e.deltaY > 0 ? 0.92 : 1.08))) }));
  };

  const zoomBy = (factor: number) => setView((v) => ({ ...v, zoom: Math.max(0.7, Math.min(1.2, v.zoom * factor)) }));

  return (
    <div className={cn("relative", className)}>
    <svg
      viewBox="0 0 100 100"
      className="h-full w-full"
      role="img"
      aria-label="Interactive globe"
      onPointerDown={onDown}
      onPointerMove={onMove}
      onPointerUp={onUp}
      onPointerCancel={onUp}
      onPointerLeave={() => hoverRef.current?.(null)}
      onWheel={onWheel}
    >
      <rect width="100" height="100" fill="#000000" />
      {shellDots.map((d, i) => <circle key={i} cx={d.x} cy={d.y} r="0.075" fill="rgba(255,255,255,0.28)" />)}

      {arcs.map((a) => {
        const seed = [...a.id].reduce((n, ch) => n + ch.charCodeAt(0), 0);
        const dur = 7 + (seed % 6);
        const begin = (seed % 9) * 0.8;
        // The line itself draws from source to target, then fades and repeats.
        return (
          <path key={a.id} d={a.d} fill="none" stroke={a.color} strokeWidth="0.1" strokeLinecap="round" strokeDasharray="100 200" opacity="0.5">
            <animate attributeName="stroke-dashoffset" from="100" to="-100" dur={`${dur}s`} begin={`${begin}s`} repeatCount="indefinite" />
          </path>
        );
      })}

      {points.map(({ loc, p }) => (
        <g key={loc.id}>
          <circle cx={p.x} cy={p.y} r="0.42" fill="none" stroke="rgba(255,255,255,0.12)" strokeWidth="0.12" />
          <circle
            cx={p.x}
            cy={p.y}
            r="0.2"
            fill="#ffffff"
            onPointerEnter={() => hoverRef.current?.(loc)}
            onPointerLeave={() => hoverRef.current?.(null)}
          />
        </g>
      ))}

    </svg>
    <div className="absolute bottom-4 left-1/2 z-20 flex -translate-x-1/2 gap-2">
      <button
        type="button"
        aria-label="Zoom out"
        onClick={() => zoomBy(0.85)}
        className="grid h-9 w-9 place-items-center rounded-full border border-border bg-background/80 text-foreground backdrop-blur hover:border-primary"
      >
        <Minus size={15} />
      </button>
      <button
        type="button"
        aria-label="Zoom in"
        onClick={() => zoomBy(1.15)}
        className="grid h-9 w-9 place-items-center rounded-full border border-border bg-background/80 text-foreground backdrop-blur hover:border-primary"
      >
        <Plus size={15} />
      </button>
    </div>
    </div>
  );
}

export default GeoGlobe;
