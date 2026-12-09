"use client";

import * as React from "react";

export type GlobeLocation = { id: string; label: string; lat: number; lon: number; color?: string };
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
  className?: string;
}

/** SVG dotted globe: crisp white nodes, thin arcs with travelling packets. */
export function GeoGlobe({ locations, connections = [], autoRotate = false, className }: GeoGlobeProps) {
  const [view, setView] = React.useState({ lon: 12, lat: 18, zoom: 1 });
  const [hover, setHover] = React.useState<{ x: number; y: number; label: string } | null>(null);
  const drag = React.useRef<{ x: number; y: number; id: number } | null>(null);
  const R = 22 * view.zoom;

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
    return [{
      id: c.id,
      color: c.color || "rgba(255,255,255,0.75)",
      d: arcPath(toVec(a.lat, a.lon), toVec(b.lat, b.lon), view.lon, view.lat, R),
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
    e.preventDefault();
    setView((v) => ({ ...v, zoom: Math.max(0.6, Math.min(2.5, v.zoom * (e.deltaY > 0 ? 0.92 : 1.08))) }));
  };

  return (
    <svg
      viewBox="0 0 100 100"
      className={className}
      role="img"
      aria-label="Interactive globe"
      onPointerDown={onDown}
      onPointerMove={onMove}
      onPointerUp={onUp}
      onPointerCancel={onUp}
      onPointerLeave={() => setHover(null)}
      onWheel={onWheel}
    >
      <rect width="100" height="100" fill="#000000" />
      <circle cx="50" cy="50" r={R * 1.12} fill="none" stroke="rgba(255,255,255,0.05)" strokeWidth="0.4" />
      <circle cx="50" cy="50" r={R} fill="none" stroke="rgba(255,255,255,0.08)" strokeWidth="0.3" />

      {arcs.map((a) => (
        <g key={a.id}>
          <path d={a.d} fill="none" stroke={a.color} strokeWidth="0.18" strokeDasharray="0.5 0.7" opacity="0.65" />
          <circle r="0.45" fill="#ffffff">
            <animateMotion dur="3s" repeatCount="indefinite" path={a.d} />
          </circle>
        </g>
      ))}

      {points.map(({ loc, p }) => (
        <g key={loc.id}>
          <circle cx={p.x} cy={p.y} r="1.3" fill="none" stroke="rgba(255,255,255,0.18)" strokeWidth="0.2" />
          <circle
            cx={p.x}
            cy={p.y}
            r="0.55"
            fill="#ffffff"
            onPointerEnter={() => setHover({ x: p.x, y: p.y, label: loc.label })}
          />
        </g>
      ))}

      {hover && (
        <g pointerEvents="none">
          <rect x={Math.min(82, hover.x + 1.5)} y={hover.y - 4} width={Math.min(16, hover.label.length * 0.55 + 2)} height="3.4" fill="#000000" stroke="rgba(255,255,255,0.3)" strokeWidth="0.2" />
          <text x={Math.min(82, hover.x + 2.2)} y={hover.y - 1.7} fill="#ffffff" fontSize="1.5" fontFamily="ui-monospace, monospace">{hover.label.slice(0, 26)}</text>
        </g>
      )}
    </svg>
  );
}

export default GeoGlobe;
