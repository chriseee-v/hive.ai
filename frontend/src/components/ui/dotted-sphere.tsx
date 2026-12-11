import { useMemo } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import * as THREE from "three";

export type SphereDot = { id: string; lat: number; lng: number; color: string };

const SEGMENTS = 48;

function latLngToVec(lat: number, lng: number): [number, number, number] {
  const phi = ((90 - lat) * Math.PI) / 180;
  const theta = ((lng + 180) * Math.PI) / 180;
  return [-Math.sin(phi) * Math.cos(theta), Math.cos(phi), Math.sin(phi) * Math.sin(theta)];
}

/** Soft round sprite so points are glowing circles, not squares. */
function makeDotTexture(): THREE.Texture | null {
  if (typeof document === "undefined") return null;
  const size = 64;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  const gradient = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  gradient.addColorStop(0, "rgba(255,255,255,1)");
  gradient.addColorStop(0.4, "rgba(255,255,255,0.85)");
  gradient.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, size, size);
  const texture = new THREE.CanvasTexture(canvas);
  texture.needsUpdate = true;
  return texture;
}

function fibonacciSphere(count: number): number[] {
  const out: number[] = [];
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < count; i++) {
    const y = 1 - (i / Math.max(1, count - 1)) * 2;
    const radius = Math.sqrt(Math.max(0, 1 - y * y));
    const theta = golden * i;
    out.push(Math.cos(theta) * radius, y, Math.sin(theta) * radius);
  }
  return out;
}

/** Nearest-neighbour edges between entries, on the sphere surface. */
function useEdges(dots: SphereDot[]): [number, number][] {
  return useMemo(() => {
    const vecs = dots.map((d) => latLngToVec(d.lat, d.lng));
    const edges: [number, number][] = [];
    const seen = new Set<string>();
    vecs.forEach((v, i) => {
      const nearest = vecs
        .map((w, j) => ({ j, d: (v[0] - w[0]) ** 2 + (v[1] - w[1]) ** 2 + (v[2] - w[2]) ** 2 }))
        .filter((x) => x.j !== i)
        .sort((a, b) => a.d - b.d)
        .slice(0, 2);
      for (const { j } of nearest) {
        const key = i < j ? `${i}-${j}` : `${j}-${i}`;
        if (!seen.has(key)) { seen.add(key); edges.push(i < j ? [i, j] : [j, i]); }
      }
    });
    return edges;
  }, [dots]);
}

function arcPoint(va: THREE.Vector3, vb: THREE.Vector3, omega: number, tp: number): THREE.Vector3 {
  const sinOmega = Math.sin(omega);
  const v = new THREE.Vector3()
    .addScaledVector(va, Math.sin((1 - tp) * omega) / sinOmega)
    .addScaledVector(vb, Math.sin(tp * omega) / sinOmega);
  const lift = 0.02 + 0.06 * (omega / Math.PI);
  return v.normalize().multiplyScalar(1.01 + lift * Math.sin(Math.PI * tp));
}

/** Thin, smooth arcs that hug the sphere (like the reference). */
function ArcLines({ dots }: { dots: SphereDot[] }) {
  const edges = useEdges(dots);
  const vecs = useMemo(() => dots.map((d) => new THREE.Vector3(...latLngToVec(d.lat, d.lng))), [dots]);
  const positions = useMemo(() => {
    const arr: number[] = [];
    for (const [a, b] of edges) {
      const va = vecs[a]!;
      const vb = vecs[b]!;
      const omega = Math.max(1e-4, va.angleTo(vb));
      let prev: THREE.Vector3 | null = null;
      for (let k = 0; k <= SEGMENTS; k++) {
        const v = arcPoint(va, vb, omega, k / SEGMENTS);
        if (prev) arr.push(prev.x, prev.y, prev.z, v.x, v.y, v.z);
        prev = v;
      }
    }
    return new Float32Array(arr);
  }, [edges, vecs]);

  if (!edges.length) return null;
  return (
    <lineSegments>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
      </bufferGeometry>
      <lineBasicMaterial color="#ffffff" transparent opacity={0.28} depthWrite={false} />
    </lineSegments>
  );
}

/** A single small packet travelling along each arc. */
function Packets({ dots }: { dots: SphereDot[] }) {
  const texture = useMemo(() => makeDotTexture(), []);
  const edges = useEdges(dots);
  const vecs = useMemo(() => dots.map((d) => new THREE.Vector3(...latLngToVec(d.lat, d.lng))), [dots]);
  const geometry = useMemo(() => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(Math.max(1, edges.length) * 3), 3));
    return g;
  }, [edges.length]);
  const phases = useMemo(() => edges.map((_, i) => (i * 0.37) % 1), [edges]);

  useFrame(({ clock }) => {
    if (!edges.length) return;
    const t = clock.getElapsedTime();
    const attr = geometry.getAttribute("position") as THREE.BufferAttribute;
    edges.forEach(([a, b], i) => {
      const va = vecs[a]!;
      const vb = vecs[b]!;
      const omega = Math.max(1e-4, va.angleTo(vb));
      const tp = (t * 0.14 + phases[i]!) % 1;
      const v = arcPoint(va, vb, omega, tp);
      attr.setXYZ(i, v.x, v.y, v.z);
    });
    attr.needsUpdate = true;
  });

  if (!edges.length) return null;
  return (
    <points>
      <primitive object={geometry} attach="geometry" />
      <pointsMaterial
        {...(texture ? { map: texture } : {})}
        size={0.05}
        color="#ffffff"
        transparent
        opacity={0.95}
        sizeAttenuation
        depthWrite={false}
        blending={THREE.AdditiveBlending}
      />
    </points>
  );
}

function NodeDots({ dots }: { dots: SphereDot[] }) {
  const texture = useMemo(() => makeDotTexture(), []);
  const shell = useMemo(() => new Float32Array(fibonacciSphere(1400)), []);
  const positions = useMemo(
    () => new Float32Array(dots.flatMap((d) => latLngToVec(d.lat, d.lng).map((v) => v * 1.01))),
    [dots],
  );
  const colors = useMemo(
    () => new Float32Array(dots.flatMap((d) => { const c = new THREE.Color(d.color); return [c.r, c.g, c.b]; })),
    [dots],
  );

  return (
    <group>
      {/* mesh: the sphere itself, subtle and round */}
      <points>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[shell, 3]} />
        </bufferGeometry>
        <pointsMaterial
          {...(texture ? { map: texture } : {})}
          size={0.008}
          color="#ffffff"
          transparent
          opacity={0.45}
          sizeAttenuation
          depthWrite={false}
        />
      </points>
      {dots.length > 0 && (
        <group>
          {/* soft halo */}
          <points>
            <bufferGeometry>
              <bufferAttribute attach="attributes-position" args={[positions, 3]} />
              <bufferAttribute attach="attributes-color" args={[colors, 3]} />
            </bufferGeometry>
            <pointsMaterial
              {...(texture ? { map: texture } : {})}
              size={0.16}
              vertexColors
              transparent
              opacity={0.35}
              sizeAttenuation
              depthWrite={false}
              blending={THREE.AdditiveBlending}
            />
          </points>
          {/* core dot */}
          <points>
            <bufferGeometry>
              <bufferAttribute attach="attributes-position" args={[positions, 3]} />
              <bufferAttribute attach="attributes-color" args={[colors, 3]} />
            </bufferGeometry>
            <pointsMaterial
              {...(texture ? { map: texture } : {})}
              size={0.06}
              vertexColors
              transparent
              opacity={1}
              sizeAttenuation
              depthWrite={false}
              blending={THREE.AdditiveBlending}
            />
          </points>
          <ArcLines dots={dots} />
          <Packets dots={dots} />
        </group>
      )}
    </group>
  );
}

/** 3D sphere of glowing dots with thin arcs and travelling packets. */
export function DottedSphere({ dots, className }: { dots: SphereDot[]; className?: string }) {
  return (
    <Canvas className={className} camera={{ position: [0, 0, 3], fov: 45 }} dpr={[1, 2]} gl={{ antialias: true, alpha: true }}>
      <NodeDots dots={dots} />
      <OrbitControls enablePan={false} enableZoom minDistance={1.7} maxDistance={5.5} autoRotate={false} rotateSpeed={0.6} zoomSpeed={0.6} />
    </Canvas>
  );
}
