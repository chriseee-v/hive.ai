import { useMemo } from "react";
import { Canvas } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import * as THREE from "three";

export type SphereDot = { id: string; lat: number; lng: number; color: string };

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

function latLngToVec(lat: number, lng: number): [number, number, number] {
  const phi = ((90 - lat) * Math.PI) / 180;
  const theta = ((lng + 180) * Math.PI) / 180;
  return [-Math.sin(phi) * Math.cos(theta), Math.cos(phi), Math.sin(phi) * Math.sin(theta)];
}

function DotLayers({ dots }: { dots: SphereDot[] }) {
  const shell = useMemo(() => new Float32Array(fibonacciSphere(1600)), []);
  const nodePositions = useMemo(
    () => new Float32Array(dots.flatMap((d) => latLngToVec(d.lat, d.lng).map((v) => v * 1.01))),
    [dots],
  );
  const nodeColors = useMemo(
    () => new Float32Array(dots.flatMap((d) => { const c = new THREE.Color(d.color); return [c.r, c.g, c.b]; })),
    [dots],
  );

  return (
    <group>
      <points>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[shell, 3]} />
        </bufferGeometry>
        <pointsMaterial size={0.009} color="#ffffff" transparent opacity={0.8} sizeAttenuation depthWrite={false} />
      </points>
      {dots.length > 0 && (
        <>
          <points>
            <bufferGeometry>
              <bufferAttribute attach="attributes-position" args={[nodePositions, 3]} />
              <bufferAttribute attach="attributes-color" args={[nodeColors, 3]} />
            </bufferGeometry>
            <pointsMaterial size={0.11} vertexColors transparent opacity={0.18} sizeAttenuation depthWrite={false} blending={THREE.AdditiveBlending} />
          </points>
          <points>
            <bufferGeometry>
              <bufferAttribute attach="attributes-position" args={[nodePositions, 3]} />
              <bufferAttribute attach="attributes-color" args={[nodeColors, 3]} />
            </bufferGeometry>
            <pointsMaterial size={0.042} vertexColors transparent opacity={0.95} sizeAttenuation depthWrite={false} blending={THREE.AdditiveBlending} />
          </points>
        </>
      )}
    </group>
  );
}

/** Dotted 3D sphere: a particle shell with glowing accents for brain entries. */
export function DottedSphere({ dots, className }: { dots: SphereDot[]; className?: string }) {
  return (
    <Canvas className={className} camera={{ position: [0, 0, 3], fov: 45 }} dpr={[1, 2]} gl={{ antialias: true, alpha: true }}>
      <DotLayers dots={dots} />
      <OrbitControls enablePan={false} enableZoom minDistance={1.7} maxDistance={5.5} autoRotate={false} rotateSpeed={0.6} zoomSpeed={0.6} />
    </Canvas>
  );
}
