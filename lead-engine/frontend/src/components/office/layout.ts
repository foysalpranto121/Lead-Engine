/**
 * The office floor plan: where each agent's desk is, where people go on a break, and the walking grid.
 * World units are metres. x runs left to right, z runs from the back wall (negative) to the front (positive),
 * and the camera looks from the front-right corner. A seated agent looks in the direction `facing` (radians,
 * 0 = towards +z, the camera side).
 *
 * The look (voxel people, an isometric office, agents who walk between desk and coffee) takes its idea from
 * Claw3D by Luke The Dev (MIT). The code here is our own.
 */

export const ROOM_W = 22;
export const ROOM_D = 14;
export const HALF_W = ROOM_W / 2;
export const HALF_D = ROOM_D / 2;

export type Pose = "sit" | "stand" | "lounge";
export type Activity = "type" | "call" | "board" | "scan" | "relax" | "coffee" | "talk" | "error" | "look";

export interface Spot {
  x: number;
  z: number;
  facing: number;
  pose: Pose;
  activity: Activity;
}

/** A desk: its centre, and the way its agent looks while sitting at it. */
export interface Desk {
  x: number;
  z: number;
  facing: number;
  monitors?: number;
  phone?: boolean;
}

const FRONT = 0; // looking at the camera side
const BACK = Math.PI; // looking at the back wall

function pod(cx: number, cz: number): Desk[] {
  return [
    { x: cx - 0.85, z: cz - 0.42, facing: FRONT },
    { x: cx + 0.85, z: cz - 0.42, facing: FRONT },
    { x: cx - 0.85, z: cz + 0.42, facing: BACK },
    { x: cx + 0.85, z: cz + 0.42, facing: BACK },
  ];
}

const POD_A = pod(-4, -0.6);
const POD_B = pod(1.4, -0.6);
const POD_C = pod(6.6, -0.6);

export const DESKS: Record<string, Desk> = {
  rafi: POD_A[0],
  tanvir: POD_A[1],
  mithila: POD_A[2],
  sadia: POD_A[3],
  arif: POD_B[0],
  imran: POD_B[1],
  nusrat: POD_B[2],
  farhan: POD_B[3],
  rakib: { x: -3.6, z: 4.1, facing: FRONT, phone: true },
  tania: { x: -0.7, z: 4.6, facing: FRONT },
  rumi: { x: 4.9, z: 4.6, facing: FRONT },
  zara: POD_C[0],
  kabir: POD_C[1],
  laila: POD_C[2],
  sumon: POD_C[3],
  nadia: { x: -7.6, z: 3.4, facing: FRONT },
  maya: { x: 8.3, z: -5.0, facing: FRONT },
  sentinel: { x: -8.2, z: -4.3, facing: BACK, monitors: 3 },
};

export const DESK_W = 1.5;
export const DESK_D = 0.78;
export const SEAT_GAP = 0.72; // from the desk centre to the chair

/** Where the agent sits at its desk. */
export function seatOf(d: Desk): Spot {
  return {
    x: d.x - Math.sin(d.facing) * SEAT_GAP,
    z: d.z - Math.cos(d.facing) * SEAT_GAP,
    facing: d.facing,
    pose: "sit",
    activity: "relax",
  };
}

/** Nadia draws on the whiteboard on the left wall while she works. */
export const WHITEBOARD = { x: -HALF_W + 0.06, z: 1.2 };
export const BOARD_SPOT: Spot = { x: -HALF_W + 0.9, z: 1.2, facing: -Math.PI / 2, pose: "stand", activity: "board" };

/** Places to go on a break. Each holds one person at a time. */
export const BREAK_SPOTS: Spot[] = [
  { x: 3.9, z: -5.75, facing: BACK, pose: "stand", activity: "coffee" },
  { x: 5.1, z: -5.75, facing: BACK, pose: "stand", activity: "coffee" },
  { x: 6.6, z: 5.4, facing: BACK, pose: "lounge", activity: "relax" },
  { x: 7.6, z: 5.4, facing: BACK, pose: "lounge", activity: "relax" },
  { x: 10.35, z: 2.0, facing: -Math.PI / 2, pose: "lounge", activity: "relax" },
  { x: 10.35, z: 3.0, facing: -Math.PI / 2, pose: "lounge", activity: "relax" },
  { x: -1.9, z: -6.1, facing: BACK, pose: "stand", activity: "look" },
  { x: 2.6, z: -6.1, facing: BACK, pose: "stand", activity: "look" },
  { x: 1.0, z: 3.6, facing: Math.PI / 2, pose: "stand", activity: "talk" },
  { x: 4.0, z: 3.6, facing: -Math.PI / 2, pose: "stand", activity: "talk" },
  { x: -1.75, z: -4.6, facing: Math.PI / 2, pose: "sit", activity: "talk" },
  { x: 0.85, z: -4.6, facing: -Math.PI / 2, pose: "sit", activity: "talk" },
  { x: -0.45, z: -3.3, facing: Math.PI, pose: "sit", activity: "talk" },
];

/** Things people cannot walk through: [x, z, width, depth] boxes, padded a little when the grid is built. */
export const OBSTACLES: [number, number, number, number][] = [
  // desks
  ...Object.values(DESKS).map((d): [number, number, number, number] =>
    Math.abs(Math.sin(d.facing)) > 0.5 ? [d.x, d.z, DESK_D, DESK_W] : [d.x, d.z, d.monitors ? DESK_W + 0.5 : DESK_W, DESK_D],
  ),
  // server racks along the back wall, left
  [-9.2, -6.45, 3.4, 0.9],
  // meeting table
  [-0.45, -4.6, 1.7, 1.7],
  // kitchen counter and fridge
  [4.6, -6.55, 3.0, 0.8],
  [6.55, -6.5, 0.8, 0.9],
  // Maya's bookshelf
  [9.6, -6.6, 1.6, 0.6],
  // lounge: sofas, table
  [7.1, 5.6, 2.6, 0.9],
  [10.5, 2.5, 0.9, 2.6],
  [7.1, 4.2, 1.4, 0.7],
  // ping-pong table
  [2.5, 3.6, 2.0, 1.1],
  // plants
  [-10.3, 6.2, 0.6, 0.6],
  [10.3, 6.2, 0.6, 0.6],
  [-10.3, -2.4, 0.6, 0.6],
  [-6.8, -6.4, 0.6, 0.6],
  [-5.6, 6.3, 0.6, 0.6],
];

// ---------- walking: a grid over the floor and A* on it ----------

const CELL = 0.25;
const COLS = Math.round(ROOM_W / CELL);
const ROWS = Math.round(ROOM_D / CELL);
const PAD = 0.22;

function buildGrid(): Uint8Array {
  const g = new Uint8Array(COLS * ROWS);
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const x = -HALF_W + (c + 0.5) * CELL;
      const z = -HALF_D + (r + 0.5) * CELL;
      if (x < -HALF_W + 0.35 || x > HALF_W - 0.35 || z < -HALF_D + 0.35 || z > HALF_D - 0.35) g[r * COLS + c] = 1;
      for (const [ox, oz, w, d] of OBSTACLES) {
        if (Math.abs(x - ox) < w / 2 + PAD && Math.abs(z - oz) < d / 2 + PAD) g[r * COLS + c] = 1;
      }
    }
  }
  return g;
}

const GRID = buildGrid();
const cellOf = (x: number, z: number) => ({
  c: Math.max(0, Math.min(COLS - 1, Math.floor((x + HALF_W) / CELL))),
  r: Math.max(0, Math.min(ROWS - 1, Math.floor((z + HALF_D) / CELL))),
});
const centre = (c: number, r: number) => ({ x: -HALF_W + (c + 0.5) * CELL, z: -HALF_D + (r + 0.5) * CELL });
const free = (c: number, r: number) => c >= 0 && r >= 0 && c < COLS && r < ROWS && GRID[r * COLS + c] === 0;

/** The nearest walkable cell (seats sit right next to desks, so their own cell may be blocked). */
function nearestFree(c: number, r: number) {
  if (free(c, r)) return { c, r };
  for (let rad = 1; rad < 8; rad++) {
    for (let dr = -rad; dr <= rad; dr++) {
      for (let dc = -rad; dc <= rad; dc++) {
        if (Math.max(Math.abs(dc), Math.abs(dr)) === rad && free(c + dc, r + dr)) return { c: c + dc, r: r + dr };
      }
    }
  }
  return { c, r };
}

function lineFree(a: { x: number; z: number }, b: { x: number; z: number }) {
  const steps = Math.ceil(Math.hypot(b.x - a.x, b.z - a.z) / (CELL / 2));
  for (let i = 1; i < steps; i++) {
    const t = i / steps;
    const { c, r } = cellOf(a.x + (b.x - a.x) * t, a.z + (b.z - a.z) * t);
    if (!free(c, r)) return false;
  }
  return true;
}

export interface Pt {
  x: number;
  z: number;
}

/** A walkable path from `from` to `to` (both may sit beside furniture), smoothed into straight legs. */
export function findPath(from: Pt, to: Pt): Pt[] {
  const s = nearestFree(cellOf(from.x, from.z).c, cellOf(from.x, from.z).r);
  const e = nearestFree(cellOf(to.x, to.z).c, cellOf(to.x, to.z).r);
  const key = (c: number, r: number) => r * COLS + c;
  const g = new Float32Array(COLS * ROWS).fill(Infinity);
  const came = new Int32Array(COLS * ROWS).fill(-1);
  const open: number[] = [key(s.c, s.r)];
  const fScore = new Float32Array(COLS * ROWS).fill(Infinity);
  const h = (c: number, r: number) => {
    const dx = Math.abs(c - e.c);
    const dy = Math.abs(r - e.r);
    return Math.max(dx, dy) + (Math.SQRT2 - 1) * Math.min(dx, dy);
  };
  g[key(s.c, s.r)] = 0;
  fScore[key(s.c, s.r)] = h(s.c, s.r);
  const closed = new Uint8Array(COLS * ROWS);
  let found = false;
  while (open.length) {
    let bi = 0;
    for (let i = 1; i < open.length; i++) if (fScore[open[i]] < fScore[open[bi]]) bi = i;
    const cur = open.splice(bi, 1)[0];
    if (closed[cur]) continue;
    closed[cur] = 1;
    const cc = cur % COLS;
    const cr = Math.floor(cur / COLS);
    if (cc === e.c && cr === e.r) {
      found = true;
      break;
    }
    for (let dr = -1; dr <= 1; dr++) {
      for (let dc = -1; dc <= 1; dc++) {
        if (!dc && !dr) continue;
        const nc = cc + dc;
        const nr = cr + dr;
        if (!free(nc, nr) || (dc && dr && (!free(cc + dc, cr) || !free(cc, cr + dr)))) continue;
        const k = key(nc, nr);
        const ng = g[cur] + (dc && dr ? Math.SQRT2 : 1);
        if (ng < g[k]) {
          g[k] = ng;
          came[k] = cur;
          fScore[k] = ng + h(nc, nr);
          open.push(k);
        }
      }
    }
  }
  if (!found) return [to];
  const cells: Pt[] = [];
  for (let k = key(e.c, e.r); k !== -1; k = came[k]) cells.push(centre(k % COLS, Math.floor(k / COLS)));
  cells.reverse();
  // keep only the turns that are needed
  const out: Pt[] = [];
  let anchor: Pt = from;
  for (let i = 1; i < cells.length; i++) {
    if (!lineFree(anchor, cells[i])) {
      out.push(cells[i - 1]);
      anchor = cells[i - 1];
    }
  }
  out.push(cells[cells.length - 1], to);
  return out;
}
