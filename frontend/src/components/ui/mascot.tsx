import { getAgent } from "@/lib/mascot-agents";
import { MASCOT_COLS, MASCOT_ROWS, mascotRuns, type MascotCell } from "@/lib/mascot-grids";
import { cn } from "@/lib/utils";

const OUTLINE = "#f4f0ff";
const EYE = "#17131f";

/** One agent mascot, drawn pixel-for-pixel from its grid so it stays crisp at any size. */
export function Mascot({
  agentId,
  size = 32,
  className,
  title,
}: {
  agentId: string;
  size?: number;
  className?: string;
  title?: string;
}) {
  const agent = getAgent(agentId);
  const fill: Record<MascotCell, string> = {
    outline: OUTLINE,
    body: agent.color,
    eye: EYE,
    accent: agent.accent,
    white: "#ffffff",
  };
  return (
    <svg
      viewBox={`0 0 ${MASCOT_COLS} ${MASCOT_ROWS}`}
      width={size}
      height={(size * MASCOT_ROWS) / MASCOT_COLS}
      shapeRendering="crispEdges"
      className={cn("shrink-0", className)}
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
    >
      {mascotRuns(agent.id).map((r) => (
        <rect key={`${r.x}-${r.y}`} x={r.x} y={r.y} width={r.w} height={1} fill={fill[r.cell]} />
      ))}
    </svg>
  );
}
