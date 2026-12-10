import { useEffect, useRef } from "react";
import { MODE_FRAMES, resolvePreset, paintFrame, type OrbState, type OrbFrame } from "thinking-orbs/engine";

/**
 * Full-resolution render of the ThinkingOrb engine.
 *
 * The stock <ThinkingOrb> renders its canvas bitmap at the tuned 64px preset
 * and relies on CSS for display size, so stretching it to a full page looks
 * blurry. This component computes the same geometry at the 64px preset and
 * scales the draw instructions before painting at the real display size, so
 * the dots stay crisp at any size.
 */
export function BigThinkingOrb({ state, size = 360, dark = true }: { state: OrbState; size?: number; dark?: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const dpr = Math.min(2, (typeof window !== "undefined" && window.devicePixelRatio) || 1);
    canvas.width = Math.round(size * dpr);
    canvas.height = Math.round(size * dpr);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const base = 64;
    const k = size / base;
    const { mode, speed, opts } = resolvePreset(state, 64);
    const frameFn = MODE_FRAMES[mode];
    const scaleFrame = (frame: OrbFrame): OrbFrame => ({
      dots: frame.dots.map((d) => ({ ...d, x: d.x * k, y: d.y * k, r: d.r * k })),
      lines: frame.lines.map((l) => ({ ...l, x1: l.x1 * k, y1: l.y1 * k, x2: l.x2 * k, y2: l.y2 * k, w: l.w * k })),
    });

    let raf = 0;
    const t0 = performance.now();
    const loop = () => {
      const t = ((performance.now() - t0) / 1000) * speed;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, size, size);
      paintFrame(ctx, scaleFrame(frameFn(base, t, opts)), dark);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [state, size, dark]);

  return <canvas ref={ref} style={{ width: size, height: size }} aria-hidden="true" />;
}
