import { useMemo } from "react";
import { Canvas } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import * as THREE from "three";

export type SphereDot = { id: string; lat: number; lng: number; color: string };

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
        </group>
      )}
    </group>
  );
}

/** 3D sphere of glowing dots: one dot per brain entry, nothing else. */
export function DottedSphere({ dots, className }: { dots: SphereDot[]; className?: string }) {
  return (
    <Canvas className={className} camera={{ position: [0, 0, 3], fov: 45 }} dpr={[1, 2]} gl={{ antialias: true, alpha: true }}>
      <NodeDots dots={dots} />
      <OrbitControls enablePan={false} enableZoom minDistance={1.7} maxDistance={5.5} autoRotate={false} rotateSpeed={0.6} zoomSpeed={0.6} />
    </Canvas>
  );
}
