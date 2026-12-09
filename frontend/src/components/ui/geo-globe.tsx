"use client";

import * as React from "react";
import countries from "@/data/globe.json";

export type GlobeLocation = { id: string; label: string; lat: number; lon: number; color?: string };
export type GlobeConnection = { id: string; from: string; to: string; color?: string };

type Vec = { x: number; y: number; z: number };
type LandPoint = { lat: number; lon: number };

const DEG = Math.PI / 180;

function toVec(lat: number, lon: number): Vec {
  const phi = (90 - lat) * DEG;
  const theta = (lon + 180) * DEG;
  return { x: -Math.sin(phi) * Math.cos(theta), y: Math.cos(phi), z: Math.sin(phi) * Math.sin(theta) };
}

function ringContains(ring: number[][], lon: number, lat: number): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i]?.[0] ?? 0, yi = ring[i]?.[1] ?? 0;
    const xj = ring[j]?.[0] ?? 0, yj = ring[j]?.[1] ?? 0;
    if ((yi > lat) !== (yj > lat) && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

function _buildLandPoints(step = 2.4): LandPoint[] {
  const features = (countries as any).features || [];
  const boxes = features.map((f: any) => {
    const polys: number[][][][] = f.geometry?.type === "Polygon"
      ? [f.geometry.coordinates]
      : f.geometry?.type === "MultiPolygon" ? f.geometry.coordinates : [];
    let minLon = 180, maxLon = -180, minLat = 90, maxLat = -90;
    for (const poly of polys) for (const ring of poly) for (const coords of ring) {
      const lon = coords[0] ?? 0;
      const lat = coords[1] ?? 0;
      if (lon < minLon) minLon = lon;
      if (lon > maxLon) maxLon = lon;
      if (lat < minLat) minLat = lat;
      if (lat > maxLat) maxLat = lat;
    }
    return { polys, minLon, maxLon, minLat, maxLat };
  });
  const points: LandPoint[] = [];
  for (let lat = -84; lat <= 84; lat += step) {
    const lonStep = step / Math.max(0.3, Math.cos(lat * DEG));
    for (let lon = -180; lon < 180; lon += lonStep) {
      for (const b of boxes) {
        if (lon === undefined || lat === undefined) continue;
      if (lon < b.minLon || lon > b.maxLon || lat < b.minLat || lat > b.maxLat) continue;
        let hit = false;
        for (const poly of b.polys) {
          if (poly[0] && ringContains(poly[0], lon, lat)) { hit = true; break; }
        }
        if (hit) { points.push({ lat, lon }); break; }
      }
    }
  }
  return points;
}

const LAND: LandPoint[] = [];

function rotate(v: Vec, lon: number, lat: number): Vec {
  const ly = lat * DEG;
  const lo = lon * DEG;
  const cy = Math.cos(ly), sy = Math.sin(ly);
  const y1 = v.y * cy - v.z * sy;
  const z1 = v.y * sy + v.z * cy;
  const cl = Math.cos(lo), sl = Math.sin(lo);
  return { x: v.x * cl + z1 * sl, y: y1, z: -v.x * sl + z1 * cl };
}

function arcPath(a: Vec, b: Vec, count = 42): Vec[] {
  const dot = Math.max(-1, Math.min(1, a.x * b.x + a.y * b.y + a.z * b.z));
  const omega = Math.acos(dot);
  const so = Math.sin(omega) || 1e-6;
  const lift = 0.04 + 0.16 * (omega / Math.PI);
  const out: Vec[] = [];
  for (let k = 0; k <= count; k++) {
    const t = k / count;
    const w1 = Math.sin((1 - t) * omega) / so;
    const w2 = Math.sin(t * omega) / so;
    const x = a.x * w1 + b.x * w2;
    const y = a.y * w1 + b.y * w2;
    const z = a.z * w1 + b.z * w2;
    const len = Math.hypot(x, y, z) || 1;
    const r = 1 + lift * Math.sin(Math.PI * t);
    out.push({ x: (x / len) * r, y: (y / len) * r, z: (z / len) * r });
  }
  return out;
}

export interface GeoGlobeProps {
  locations: GlobeLocation[];
  connections?: GlobeConnection[];
  autoRotate?: boolean;
  className?: string;
}

/** Canvas 2D dotted globe: land dots, thin arcs, travelling packets, drag to spin. */
export function GeoGlobe({ locations, connections = [], autoRotate = false, className }: GeoGlobeProps) {
  const canvasRef = React.useRef<HTMLCanvasElement>(null);
  const wrapRef = React.useRef<HTMLDivElement>(null);
  const view = React.useRef({ lon: 12, lat: 18, zoom: 1, vx: 0, vy: 0 });
  const drag = React.useRef<{ x: number; y: number; id: number } | null>(null);
  const hover = React.useRef<{ x: number; y: number; label: string } | null>(null);
  const played = React.useRef<Set<string>>(new Set());
  const starts = React.useRef<Map<string, number>>(new Map());
  const propsRef = React.useRef({ locations, connections, autoRotate });
  propsRef.current = { locations, connections, autoRotate };

  React.useEffect(() => {
    const canvas = canvasRef.current;
    const wrap = wrapRef.current;
    if (!canvas || !wrap) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    let raf = 0;
    let w = 1;
    let h = 1;
    let dpr = 1;
    const resize = () => {
      const rect = wrap.getBoundingClientRect();
      dpr = Math.min(2, window.devicePixelRatio || 1);
      w = Math.max(320, Math.round(rect.width || wrap.parentElement?.getBoundingClientRect().width || 320));
      h = Math.max(320, Math.round(rect.height || wrap.parentElement?.getBoundingClientRect().height || 320));
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      canvas.style.width = `${w}px`;
      canvas.style.height = `${h}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(wrap);

    const onDown = (e: PointerEvent) => {
      drag.current = { x: e.clientX, y: e.clientY, id: e.pointerId };
      canvas.setPointerCapture?.(e.pointerId);
    };
    const onMove = (e: PointerEvent) => {
      const d = drag.current;
      if (d && d.id === e.pointerId) {
        const dx = e.clientX - d.x;
        const dy = e.clientY - d.y;
        view.current.vx = dx * 0.35;
        view.current.vy = -dy * 0.35;
        d.x = e.clientX;
        d.y = e.clientY;
        return;
      }
      const rect = canvas.getBoundingClientRect();
      const mx = (e.clientX - rect.left) * (w / Math.max(1, rect.width));
      const my = (e.clientY - rect.top) * (h / Math.max(1, rect.height));
      const cx = w / 2, cy = h / 2;
      const R = Math.min(w, h) * 0.42 * view.current.zoom;
      let found: { x: number; y: number; label: string } | null = null;
      for (const loc of propsRef.current.locations) {
        const p = rotate(toVec(loc.lat, loc.lon), view.current.lon, view.current.lat);
        if (p.z <= 0) continue;
        const x = cx + p.x * R, y = cy - p.y * R;
        if (Math.hypot(x - mx, y - my) < 12) { found = { x, y, label: loc.label }; break; }
      }
      hover.current = found;
    };
    const onUp = () => { drag.current = null; };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      view.current.zoom = Math.max(0.7, Math.min(2.2, view.current.zoom * (e.deltaY > 0 ? 0.92 : 1.08)));
    };
    canvas.addEventListener("pointerdown", onDown);
    canvas.addEventListener("pointermove", onMove);
    canvas.addEventListener("pointerup", onUp);
    canvas.addEventListener("pointercancel", onUp);
    canvas.addEventListener("pointerleave", () => { hover.current = null; });
    canvas.addEventListener("wheel", onWheel, { passive: false });

    const project = (p: Vec, R: number) => ({ x: w / 2 + p.x * R, y: h / 2 - p.y * R, visible: p.z > 0 });

    const draw = (time: number) => {
      const { lon, lat, zoom, vx, vy } = view.current;
      if (!drag.current) {
        if (propsRef.current.autoRotate) view.current.lon += 0.08;
        view.current.lon += vx;
        view.current.lat = Math.max(-70, Math.min(70, view.current.lat + vy));
        view.current.vx *= 0.92;
        view.current.vy *= 0.92;
      }
      ctx.clearRect(0, 0, w, h);
      ctx.fillStyle = "#000000";
      ctx.fillRect(0, 0, w, h);
      const R = Math.min(w, h) * 0.22 * zoom;
      // Always draw the sphere edge so the canvas is visibly alive.
      ctx.beginPath();
      ctx.arc(w / 2, h / 2, R, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(255,255,255,0.08)";
      ctx.lineWidth = 1;
      ctx.stroke();

      // sphere halo
      const halo = ctx.createRadialGradient(w / 2, h / 2, R * 0.9, w / 2, h / 2, R * 1.14);
      halo.addColorStop(0, "rgba(255,255,255,0)");
      halo.addColorStop(0.5, "rgba(255,255,255,0.08)");
      halo.addColorStop(1, "rgba(255,255,255,0)");
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(w / 2, h / 2, R * 1.14, 0, Math.PI * 2);
      ctx.fill();


      const locs = propsRef.current.locations;
      const byId = new Map(locs.map((l) => [l.id, l]));
      const vecById = new Map(locs.map((l) => [l.id, toVec(l.lat, l.lon)]));

      // connections: dotted arcs with a packet at the head
      const now = time / 1000;
      for (const c of propsRef.current.connections) {
        if (!played.current.has(c.id)) {
          played.current.add(c.id);
          starts.current.set(c.id, now + played.current.size * 0.08);
        }
        const a = vecById.get(c.from), b = vecById.get(c.to);
        if (!a || !b) continue;
        const t0 = starts.current.get(c.id) ?? now;
        const t = (now - t0) % 5;
        if (t < 0 || t > 2.6) continue;
        const path = arcPath(a, b).map((v) => rotate(v, lon, lat));
        ctx.strokeStyle = c.color || "rgba(255,255,255,0.7)";
        ctx.fillStyle = c.color || "rgba(255,255,255,0.9)";
        let prev: { x: number; y: number; visible: boolean } | null = null;
        path.forEach((v, i) => {
          const p = project(v, R);
          if (prev && prev.visible && p.visible) {
            ctx.beginPath();
            ctx.moveTo(prev.x, prev.y);
            ctx.lineTo(p.x, p.y);
            ctx.stroke();
          }
          if (p.visible && i % 4 === 0) {
            ctx.beginPath();
            ctx.arc(p.x, p.y, 0.7, 0, Math.PI * 2);
            ctx.fill();
          }
          prev = p;
        });
        const head = Math.min(1, Math.max(0, t / 2.2));
        const hp = project(path[Math.floor(head * (path.length - 1))]!, R);
        if (hp.visible) {
          ctx.beginPath();
          ctx.arc(hp.x, hp.y, 3.2, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      // location dots + labels
      for (const loc of locs) {
        const p = rotate(toVec(loc.lat, loc.lon), lon, lat);
        if (p.z <= 0) continue;
        const { x, y } = project(p, R);
        ctx.beginPath();
        ctx.arc(x, y, 2.2, 0, Math.PI * 2);
        ctx.fillStyle = loc.color || "#7c3aed";
        ctx.fill();
        ctx.beginPath();
        ctx.arc(x, y, 4.5, 0, Math.PI * 2);
        ctx.strokeStyle = "rgba(255,255,255,0.18)";
        ctx.lineWidth = 1;
        ctx.stroke();
        if (locs.length <= 18) {
          ctx.font = "10px ui-monospace, monospace";
          ctx.fillStyle = "#ffffff";
          ctx.fillText(loc.label, x + 9, y + 3);
        }
      }

      const hv = hover.current;
      if (hv) {
        ctx.font = "11px ui-monospace, monospace";
        const text = hv.label;
        const tw = ctx.measureText(text).width;
        ctx.fillStyle = "rgba(0,0,0,0.9)";
        ctx.fillRect(hv.x + 8, hv.y - 24, tw + 16, 20);
        ctx.strokeStyle = "rgba(255,255,255,0.25)";
        ctx.strokeRect(hv.x + 8, hv.y - 24, tw + 16, 20);
        ctx.fillStyle = "#ffffff";
        ctx.fillText(text, hv.x + 16, hv.y - 10);
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      canvas.removeEventListener("pointerdown", onDown);
      canvas.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("pointerup", onUp);
      canvas.removeEventListener("pointercancel", onUp);
      canvas.removeEventListener("wheel", onWheel);
    };
  }, []);

  const connectionsKey = connections.map((c) => c.id).join("|");
  React.useEffect(() => { played.current = new Set(); starts.current = new Map(); }, [connectionsKey]);

  return (
    <div ref={wrapRef} className={className} role="img" aria-label="Interactive dotted globe">
      <canvas ref={canvasRef} className="block h-full w-full cursor-grab active:cursor-grabbing" />
    </div>
  );
}

export default GeoGlobe;
