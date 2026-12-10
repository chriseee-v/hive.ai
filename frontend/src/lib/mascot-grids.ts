// Pixel grids for the 12 agent mascots, exactly as supplied in agent-mascots-mini.txt.
// ██ = outline, ▓▓ = body, ▒▒ = eyes/accent, ░░ = white highlight. Each cell is two characters.
export type MascotCell = "outline" | "body" | "eye" | "accent" | "white";
export interface MascotRun {
  x: number;
  y: number;
  w: number;
  cell: MascotCell;
}

export const MASCOT_COLS = 12;
export const MASCOT_ROWS = 11;

interface MascotSource {
  grid: string;
  /** Rows whose ▒▒ cells are dark eyes; every other ▒▒ is the accent colour. */
  eyeRows: number[];
}

const SOURCES: Record<string, MascotSource> = {
  coder: {
    eyeRows: [],
    grid: `
          ▒▒▒▒
          ████
  ████████████████████
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓████████████████▓▓██
██▓▓██  ▒▒    ▒▒  ██▓▓██
██▓▓██  ▒▒    ▒▒  ██▓▓██
██▓▓████████████████▓▓██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
  ████████████████████
    ████        ████`,
  },
  scout: {
    eyeRows: [3],
    grid: `
████                ████
██▓▓████████████████▓▓██
██░░░░░░░░████░░░░░░░░██
██░░  ▒▒░░████░░  ▒▒░░██
██░░░░░░░░████░░░░░░░░██
██▓▓▓▓▓▓▓▓▒▒▒▒▓▓▓▓▓▓▓▓██
██▓▓▓▓▓▓▓▓▒▒▒▒▓▓▓▓▓▓▓▓██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
  ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
    ████████████████
    ▒▒▒▒        ▒▒▒▒`,
  },
  watch: {
    eyeRows: [3, 4],
    grid: `
      ████████████
    ██▓▓▓▓▓▓▓▓▓▓▓▓██
  ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓▓▓▒▒▒▒▓▓▓▓▒▒▒▒▓▓▓▓██
██▓▓▓▓▒▒▒▒▓▓▓▓▒▒▒▒▓▓▓▓██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓▓▓▓▓▓▓▒▒▒▒▓▓▓▓▓▓▓▓██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓██▓▓▓▓████▓▓██▓▓▓▓██
████  ████    ████  ████`,
  },
  quill: {
    eyeRows: [4, 5],
    grid: `
██                    ██
████                ████
██▓▓████████████████▓▓██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓▓▓▒▒▓▓▓▓▓▓▓▓▒▒▓▓▓▓██
██▓▓▓▓▒▒▓▓▓▓▓▓▓▓▒▒▓▓▓▓██
██▓▓▓▓▓▓▓▓▒▒▒▒▓▓▓▓▓▓▓▓██
██░░▓▓▓▓▒▒▓▓▓▓▒▒▓▓▓▓░░██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
  ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
    ████████████████`,
  },
  octo: {
    eyeRows: [3, 4],
    grid: `
      ████████████
    ██▓▓▓▓▓▓▓▓▓▓▓▓██
  ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓▓▓▒▒▒▒▓▓▓▓▒▒▒▒▓▓▓▓██
██▓▓▓▓▒▒▒▒▓▓▓▓▒▒▒▒▓▓▓▓██
██▓▓▓▓▓▓▓▓▒▒▒▒▓▓▓▓▓▓▓▓██
  ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
  ██▓▓██▓▓████▓▓██▓▓██
  ██▓▓██▓▓████▓▓██▓▓██
████  ████    ████  ████`,
  },
  aegis: {
    eyeRows: [],
    grid: `
████████████████████████
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓████████████████▓▓██
██▓▓██  ▒▒    ▒▒  ██▓▓██
██▓▓████████████████▓▓██
██▓▓▓▓▓▓▓▓▒▒▒▒▓▓▓▓▓▓▓▓██
██▓▓▓▓▓▓▓▓▒▒▒▒▓▓▓▓▓▓▓▓██
  ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
    ██▓▓▓▓▓▓▓▓▓▓▓▓██
      ██▓▓▓▓▓▓▓▓██
        ████████`,
  },
  pixel: {
    eyeRows: [4, 5],
    grid: `
        ▒▒▒▒▒▒▒▒
      ▒▒▒▒▒▒▒▒▒▒▒▒
    ████████████████
  ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓▓▓▒▒▓▓▓▓▓▓▓▓▒▒▓▓▓▓██
██▓▓▓▓▒▒▓▓▓▓▓▓▓▓▒▒▓▓▓▓██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓▓▓░░▒▒▒▒▒▒▒▒░░▓▓▓▓██
  ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
    ████████████████
      ████    ████`,
  },
  flux: {
    eyeRows: [4, 5],
    grid: `
    ████████████████
  ██░░░░░░░░░░░░░░░░██
██▓▓▓▓████████████▓▓▓▓██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓▓▓▒▒▓▓▓▓▓▓▓▓▒▒▓▓▓▓██
██▓▓▓▓▒▒▓▓▓▓▓▓▓▓▒▒▓▓▓▓██
██▓▓▓▓▓▓▓▓▒▒▒▒▓▓▓▓▓▓▓▓██
██░░░░▓▓▓▓▓▓▓▓▓▓▓▓░░░░██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
  ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
    ████████████████`,
  },
  spark: {
    eyeRows: [4, 5],
    grid: `
          ████
        ██▓▓▓▓██
      ██▓▓▓▓▓▓▓▓██
    ██▓▓▓▓▓▓▓▓▓▓▓▓██
    ██▓▓██▒▒▒▒██▓▓██
    ██▓▓██▒▒▒▒██▓▓██
    ██▓▓▓▓▓▓▓▓▓▓▓▓██
  ████▓▓▓▓▓▓▓▓▓▓▓▓████
██▓▓▓▓██▓▓▓▓▓▓▓▓██▓▓▓▓██
████  ████████████  ████
        ▒▒▒▒▒▒▒▒`,
  },
  nova: {
    eyeRows: [3, 4],
    grid: `
  ████████████████████
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓▓▓▒▒▓▓▓▓▓▓▓▓▒▒▓▓▓▓██
██▓▓▓▓▒▒▓▓▓▓▓▓▓▓▒▒▓▓▓▓██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓▓▓▓▓▓▓▒▒▒▒▓▓▓▓▓▓▓▓██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
  ████▓▓██████████████
  ██▓▓██
  ████`,
  },
  bugsy: {
    eyeRows: [4],
    grid: `
    ██            ██
      ██        ██
      ████████████
██  ██▓▓▓▓▓▓▓▓▓▓▓▓██  ██
  ██▓▓▓▓▒▒▓▓▓▓▒▒▓▓▓▓██
██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
  ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██▓▓▓▓▓▓▓▓▒▒▒▒▓▓▓▓▓▓▓▓██
  ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
██  ████████████████  ██`,
  },
  sage: {
    eyeRows: [6, 7],
    grid: `
          ████
        ██▒▒▒▒██
      ██▒▒▒▒▒▒▒▒██
    ██▒▒▒▒▒▒▒▒▒▒▒▒██
  ████████████████████
  ██▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓██
  ██▓▓▒▒▓▓▓▓▓▓▓▓▒▒▓▓██
  ██▓▓▒▒▓▓▓▓▓▓▓▓▒▒▓▓██
  ██▓▓▓▓▒▒▒▒▒▒▒▒▓▓▓▓██
    ██▓▓▓▓▓▓▓▓▓▓▓▓██
      ████████████`,
  },
};

function cellFor(ch: string, isEyeRow: boolean): MascotCell | null {
  if (ch === "█") return "outline";
  if (ch === "▓") return "body";
  if (ch === "░") return "white";
  if (ch === "▒") return isEyeRow ? "eye" : "accent";
  return null;
}

/** Turns a mascot grid into horizontal runs of same-coloured pixels. */
export function parseMascot(id: string): MascotRun[] {
  const src = SOURCES[id];
  if (!src) return [];
  const rows = src.grid.split("\n").slice(1);
  const runs: MascotRun[] = [];
  rows.forEach((row, y) => {
    const isEyeRow = src.eyeRows.includes(y);
    let run: MascotRun | null = null;
    for (let x = 0; x < MASCOT_COLS; x++) {
      const cell = cellFor(row.charAt(x * 2), isEyeRow);
      if (cell && run && run.cell === cell) {
        run.w += 1;
        continue;
      }
      run = cell ? { x, y, w: 1, cell } : null;
      if (run) runs.push(run);
    }
  });
  return runs;
}

export const MASCOT_IDS = Object.keys(SOURCES);

const cache = new Map<string, MascotRun[]>();
export function mascotRuns(id: string): MascotRun[] {
  let runs = cache.get(id);
  if (!runs) {
    runs = parseMascot(id);
    cache.set(id, runs);
  }
  return runs;
}
