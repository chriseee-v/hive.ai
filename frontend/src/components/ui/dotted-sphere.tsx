import { useMemo } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import * as THREE from "three";

export type SphereDot = { id: string; lat: number; lng: number; color: string };

const TRAIL = 16;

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

/**
 * Dotted arcs between entries: each connection follows the sphere and lifts
 * higher the farther it travels, with a bright packet at its head.
 */
function ArcField({ dots }: { dots: SphereDot[] }) {
  const texture = useMemo(() => makeDotTexture(), []);
  const edges = useEdges(dots);
  const vecs = useMemo(() => dots.map((d) => new THREE.Vector3(...latLngToVec(d.lat, d.lng))), [dots]);
  const geometry = useMemo(() => {
    const g = new THREE.BufferGeometry();
    const count = Math.max(1, edges.length * TRAIL);
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(count * 3), 3));
    g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(count * 3), 3));
    return g;
  }, [edges.length]);
  const phases = useMemo(() => edges.map((_, i) => (i * 0.29) % 1), [edges]);

  useFrame(({ clock }) => {
    if (!edges.length) return;
    const pos = geometry.getAttribute("position") as THREE.BufferAttribute;
    const col = geometry.getAttribute("color") as THREE.BufferAttribute;
    const t = clock.getElapsedTime();
    edges.forEach(([a, b], i) => {
      const va = vecs[a]!;
      const vb = vecs[b]!;
      const omega = Math.max(1e-4, va.angleTo(vb));
      const sinOmega = Math.sin(omega);
      const lift = 0.05 + 0.28 * (omega / Math.PI);
      const head = (t * 0.16 + phases[i]!) % 1;
      for (let k = 0; k < TRAIL; k++) {
        const idx = i * TRAIL + k;
        const tp = head - k * 0.016;
        if (tp <= 0) {
          pos.setXYZ(idx, 0, 0, 0);
          col.setXYZ(idx, 0, 0, 0);
          continue;
        }
        const w1 = Math.sin((1 - tp) * omega) / sinOmega;
        const w2 = Math.sin(tp * omega) / sinOmega;
        const v = new THREE.Vector3().addScaledVector(va, w1).addScaledVector(vb, w2);
        const radius = 1.02 + lift * Math.sin(Math.PI * tp);
        v.normalize().multiplyScalar(radius);
        pos.setXYZ(idx, v.x, v.y, v.z);
        const intensity = k === 0 ? 1 : Math.max(0.05, (1 - k / TRAIL) * 0.55);
        col.setXYZ(idx, intensity, intensity, intensity);
      }
    });
    pos.needsUpdate = true;
    col.needsUpdate = true;
  });

  if (!edges.length) return null;
  return (
    <points>
      <primitive object={geometry} attach="geometry" />
      <pointsMaterial
        {...(texture ? { map: texture } : {})}
        size={0.045}
        vertexColors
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
          <ArcField dots={dots} />
        </group>
      )}
    </group>
  );
}

/** 3D sphere of glowing dots with dotted travelling arcs between them. */
export function DottedSphere({ dots, className }: { dots: SphereDot[]; className?: string }) {
  return (
    <Canvas className={className} camera={{ position: [0, 0, 3], fov: 45 }} dpr={[1, 2]} gl={{ antialias: true, alpha: true }}>
      <NodeDots dots={dots} />
      <OrbitControls enablePan={false} enableZoom minDistance={1.7} maxDistance={5.5} autoRotate={false} rotateSpeed={0.6} zoomSpeed={0.6} />
    </Canvas>
  );
}
