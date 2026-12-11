import { useFrame } from "@react-three/fiber";
import { useMemo, useRef } from "react";
import * as THREE from "three";

import { BREAK_SPOTS, DESK_D, DESK_W, type Desk, HALF_D, HALF_W, ROOM_D, ROOM_W, WHITEBOARD } from "./layout";

export type ScreenState = "working" | "idle" | "off" | "error" | "halted";

export interface Palette {
  floor: string;
  plank: string;
  wallTop: string;
  wallFace: string;
  slab: string;
  glass: string;
  dark: boolean;
}

export const PALETTES: Record<"light" | "dark", Palette> = {
  light: { floor: "#ebe1d1", plank: "#d9ccb7", wallTop: "#9da2b6", wallFace: "#c9ccd8", slab: "#8b90a6", glass: "#bfe3f7", dark: false },
  dark: { floor: "#d8ccb8", plank: "#c4b69e", wallTop: "#4b5170", wallFace: "#5f6585", slab: "#2c3150", glass: "#1b2550", dark: true },
};

const WOOD = "#b98253";
const WOOD_DARK = "#8d5d38";
const METAL = "#4a4f68";

/** A plain box that casts and takes shadows: the building block of the whole office. */
export function Box({
  p,
  s,
  c,
  r,
  emissive,
}: {
  p: [number, number, number];
  s: [number, number, number];
  c: string;
  r?: [number, number, number];
  emissive?: string;
}) {
  return (
    <mesh position={p} rotation={r} castShadow receiveShadow>
      <boxGeometry args={s} />
      <meshLambertMaterial color={c} emissive={emissive ?? "#000000"} />
    </mesh>
  );
}

// ---------- room ----------

function floorTexture(p: Palette) {
  const canvas = document.createElement("canvas");
  canvas.width = 1100;
  canvas.height = 700;
  const g = canvas.getContext("2d")!;
  g.fillStyle = p.floor;
  g.fillRect(0, 0, canvas.width, canvas.height);
  g.strokeStyle = p.plank;
  g.lineWidth = 2;
  const rows = 70;
  for (let i = 0; i <= rows; i++) {
    const y = (i / rows) * canvas.height;
    g.beginPath();
    g.moveTo(0, y);
    g.lineTo(canvas.width, y);
    g.stroke();
    // plank ends, staggered
    for (let x = ((i * 137) % 160) + 20; x < canvas.width; x += 160) {
      g.beginPath();
      g.moveTo(x, y);
      g.lineTo(x, y + canvas.height / rows);
      g.stroke();
    }
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

export function Room({ palette }: { palette: Palette }) {
  const tex = useMemo(() => floorTexture(palette), [palette]);
  const wallH = 1.7;
  const lowH = 0.28;
  const t = 0.18;
  return (
    <group>
      {/* the slab the office stands on */}
      <mesh position={[0, -0.16, 0]} receiveShadow>
        <boxGeometry args={[ROOM_W + 0.4, 0.3, ROOM_D + 0.4]} />
        <meshLambertMaterial color={palette.slab} />
      </mesh>
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.001, 0]} receiveShadow>
        <planeGeometry args={[ROOM_W, ROOM_D]} />
        <meshLambertMaterial map={tex} />
      </mesh>
      {/* back and left walls are tall; the front and right ones are cut low so the room can be seen */}
      <Box p={[0, wallH / 2, -HALF_D - t / 2]} s={[ROOM_W + t * 2, wallH, t]} c={palette.wallFace} />
      <Box p={[-HALF_W - t / 2, wallH / 2, 0]} s={[t, wallH, ROOM_D]} c={palette.wallFace} />
      <Box p={[0, wallH + 0.02, -HALF_D - t / 2]} s={[ROOM_W + t * 2, 0.04, t + 0.02]} c={palette.wallTop} />
      <Box p={[-HALF_W - t / 2, wallH + 0.02, 0]} s={[t + 0.02, 0.04, ROOM_D]} c={palette.wallTop} />
      <Box p={[0, lowH / 2, HALF_D + t / 2]} s={[ROOM_W + t * 2, lowH, t]} c={palette.wallTop} />
      <Box p={[HALF_W + t / 2, lowH / 2, 0]} s={[t, lowH, ROOM_D]} c={palette.wallTop} />
      {/* windows on the back wall */}
      {[-5.2, -1.9, 2.6].map((x) => (
        <group key={x} position={[x, 1.0, -HALF_D + 0.005]}>
          <Box p={[0, 0, 0]} s={[1.7, 0.95, 0.04]} c={palette.wallTop} />
          <mesh position={[0, 0, 0.025]}>
            <planeGeometry args={[1.55, 0.82]} />
            <meshBasicMaterial color={palette.glass} />
          </mesh>
          <Box p={[0, 0, 0.03]} s={[0.04, 0.82, 0.02]} c={palette.wallTop} />
          {palette.dark &&
            [
              [-0.5, 0.2],
              [0.35, 0.28],
              [0.55, -0.1],
              [-0.2, -0.22],
            ].map(([sx, sy], i) => (
              <mesh key={i} position={[sx, sy, 0.03]}>
                <circleGeometry args={[0.012, 6]} />
                <meshBasicMaterial color="#ffffff" />
              </mesh>
            ))}
        </group>
      ))}
      <WallClock />
      <Whiteboard />
      {/* a framed picture on the left wall */}
      <group position={[-HALF_W + 0.02, 1.05, -4.4]} rotation={[0, Math.PI / 2, 0]}>
        <Box p={[0, 0, 0]} s={[1.0, 0.7, 0.04]} c="#3b3f58" />
        <mesh position={[0, 0, 0.025]}>
          <planeGeometry args={[0.86, 0.56]} />
          <meshBasicMaterial color="#7cc4b3" />
        </mesh>
        <mesh position={[0.1, -0.08, 0.03]}>
          <circleGeometry args={[0.14, 3]} />
          <meshBasicMaterial color="#3f8f7c" />
        </mesh>
      </group>
    </group>
  );
}

function WallClock() {
  const hour = useRef<THREE.Mesh>(null);
  const minute = useRef<THREE.Mesh>(null);
  useFrame(() => {
    const d = new Date();
    const m = d.getMinutes() + d.getSeconds() / 60;
    const h = (d.getHours() % 12) + m / 60;
    if (minute.current) minute.current.rotation.z = -(m / 60) * Math.PI * 2;
    if (hour.current) hour.current.rotation.z = -(h / 12) * Math.PI * 2;
  });
  return (
    <group position={[0.4, 1.25, -HALF_D + 0.03]}>
      <mesh>
        <cylinderGeometry args={[0.24, 0.24, 0.04, 24]} />
        <meshLambertMaterial color="#2f3346" />
      </mesh>
      <mesh rotation={[Math.PI / 2, 0, 0]} position={[0, 0, 0.022]}>
        <circleGeometry args={[0.21, 24]} />
        <meshBasicMaterial color="#f6f4ee" side={THREE.DoubleSide} />
      </mesh>
      <group rotation={[0, 0, 0]} position={[0, 0, 0.03]}>
        <mesh ref={hour}>
          <boxGeometry args={[0.025, 0.11, 0.01]} />
          <meshBasicMaterial color="#1f2233" />
        </mesh>
        <mesh ref={minute}>
          <boxGeometry args={[0.015, 0.17, 0.01]} />
          <meshBasicMaterial color="#5b4cf0" />
        </mesh>
      </group>
    </group>
  );
}

function Whiteboard() {
  return (
    <group position={[WHITEBOARD.x + 0.03, 0.95, WHITEBOARD.z]} rotation={[0, Math.PI / 2, 0]}>
      <Box p={[0, 0, 0]} s={[1.9, 0.95, 0.04]} c="#b8bccb" />
      <mesh position={[0, 0, 0.025]}>
        <planeGeometry args={[1.8, 0.85]} />
        <meshLambertMaterial color="#fbfbfd" />
      </mesh>
      {/* a little funnel drawn on it */}
      {[
        [0, 0.22, 1.0],
        [0, 0.08, 0.72],
        [0, -0.06, 0.46],
        [0, -0.2, 0.24],
      ].map(([x, y, w], i) => (
        <mesh key={i} position={[x, y, 0.03]}>
          <planeGeometry args={[w, 0.07]} />
          <meshBasicMaterial color={["#5b4cf0", "#8b5cf6", "#0891b2", "#16a34a"][i]} />
        </mesh>
      ))}
      <Box p={[0, -0.5, 0.06]} s={[1.6, 0.03, 0.08]} c="#9095a8" />
    </group>
  );
}

// ---------- desks ----------

const SCREEN_COLORS: Record<ScreenState, string> = {
  working: "#38bdf8",
  idle: "#6366f1",
  off: "#11131c",
  error: "#ef4444",
  halted: "#7f1d1d",
};

/** A monitor whose screen shows what its agent is doing: busy lines when working, dark when off, red on error. */
function Monitor({ x, state, seed }: { x: number; state: ScreenState; seed: number }) {
  const screen = useRef<THREE.MeshBasicMaterial>(null);
  const lines = useRef<THREE.Group>(null);
  const target = useMemo(() => new THREE.Color(), []);
  useFrame(({ clock }) => {
    const tm = clock.elapsedTime + seed;
    if (screen.current) {
      target.set(SCREEN_COLORS[state]);
      if (state === "working") target.multiplyScalar(0.85 + Math.sin(tm * 9) * 0.05);
      if (state === "error") target.multiplyScalar(0.7 + Math.abs(Math.sin(tm * 3)) * 0.3);
      if (state === "idle") target.multiplyScalar(0.55 + Math.sin(tm * 0.8) * 0.08);
      screen.current.color.lerp(target, 0.2);
    }
    if (lines.current) {
      lines.current.visible = state === "working";
      lines.current.children.forEach((ch, i) => {
        ch.scale.x = 0.35 + Math.abs(Math.sin(tm * 2.3 + i * 1.7)) * 0.65;
      });
    }
  });
  return (
    <group position={[x, 0, 0]}>
      <Box p={[0, 0.5, 0]} s={[0.08, 0.1, 0.06]} c={METAL} />
      <Box p={[0, 0.47, 0]} s={[0.24, 0.02, 0.16]} c={METAL} />
      <Box p={[0, 0.72, 0]} s={[0.62, 0.38, 0.04]} c="#252838" />
      <mesh position={[0, 0.72, 0.021]}>
        <planeGeometry args={[0.56, 0.32]} />
        <meshBasicMaterial ref={screen} color={SCREEN_COLORS[state]} toneMapped={false} />
      </mesh>
      <group ref={lines} position={[-0.22, 0.72, 0.024]}>
        {[0.1, 0.04, -0.02, -0.08].map((y, i) => (
          <mesh key={i} position={[0.0, y, 0]} scale={[1, 1, 1]}>
            <planeGeometry args={[0.36, 0.018]} />
            <meshBasicMaterial color="#e0f2fe" toneMapped={false} />
          </mesh>
        ))}
      </group>
    </group>
  );
}

function OfficeChair({ color = METAL }: { color?: string }) {
  return (
    <group>
      <Box p={[0, 0.27, 0]} s={[0.42, 0.06, 0.42]} c={color} />
      <Box p={[0, 0.5, 0.2]} s={[0.4, 0.42, 0.06]} c={color} />
      <Box p={[0, 0.14, 0]} s={[0.05, 0.24, 0.05]} c="#2c2f40" />
      <Box p={[0, 0.03, 0]} s={[0.42, 0.03, 0.05]} c="#2c2f40" />
      <Box p={[0, 0.03, 0]} s={[0.05, 0.03, 0.42]} c="#2c2f40" />
    </group>
  );
}

export function Workstation({ desk, state, seed, hue }: { desk: Desk; state: ScreenState; seed: number; hue: string }) {
  const wide = desk.monitors && desk.monitors > 1;
  const w = wide ? DESK_W + 0.5 : DESK_W;
  return (
    <group position={[desk.x, 0, desk.z]} rotation={[0, desk.facing, 0]}>
      {/* the desk: the agent sits on its -z side, looking +z (local) */}
      <Box p={[0, 0.46, 0]} s={[w, 0.05, DESK_D]} c={WOOD} />
      {[
        [-w / 2 + 0.06, -DESK_D / 2 + 0.06],
        [w / 2 - 0.06, -DESK_D / 2 + 0.06],
        [-w / 2 + 0.06, DESK_D / 2 - 0.06],
        [w / 2 - 0.06, DESK_D / 2 - 0.06],
      ].map(([x, z], i) => (
        <Box key={i} p={[x, 0.22, z]} s={[0.06, 0.44, 0.06]} c={WOOD_DARK} />
      ))}
      <Box p={[w / 2 - 0.25, 0.3, 0.05]} s={[0.4, 0.3, DESK_D - 0.15]} c={WOOD_DARK} />
      {/* monitors face the chair */}
      <group position={[0, 0, 0.2]} rotation={[0, Math.PI, 0]}>
        {wide ? (
          <>
            <Monitor x={-0.68} state={state} seed={seed} />
            <Monitor x={0} state={state} seed={seed + 1} />
            <Monitor x={0.68} state={state} seed={seed + 2} />
          </>
        ) : (
          <Monitor x={0} state={state} seed={seed} />
        )}
      </group>
      {/* keyboard, mouse, mug, a little plant or a phone */}
      <Box p={[0, 0.495, -0.12]} s={[0.46, 0.02, 0.15]} c="#3a3e52" />
      <Box p={[0.34, 0.495, -0.12]} s={[0.07, 0.02, 0.1]} c="#3a3e52" />
      <mesh position={[-0.52, 0.53, -0.05]} castShadow>
        <cylinderGeometry args={[0.045, 0.04, 0.09, 10]} />
        <meshLambertMaterial color={hue} />
      </mesh>
      {desk.phone ? (
        <Box p={[0.55, 0.51, 0.12]} s={[0.18, 0.05, 0.12]} c="#1f2233" />
      ) : (
        <group position={[0.58, 0.49, 0.22]}>
          <mesh castShadow>
            <cylinderGeometry args={[0.05, 0.04, 0.07, 8]} />
            <meshLambertMaterial color="#e9e2d6" />
          </mesh>
          <mesh position={[0, 0.08, 0]} castShadow>
            <icosahedronGeometry args={[0.07, 0]} />
            <meshLambertMaterial color="#4fae8b" />
          </mesh>
        </group>
      )}
      {/* the chair, pushed out a little */}
      <group position={[0, 0, -0.72]} rotation={[0, Math.PI, 0]}>
        <OfficeChair />
      </group>
      {/* a name plate on the front edge */}
      <Box p={[0, 0.47, DESK_D / 2 + 0.005]} s={[0.4, 0.06, 0.01]} c={hue} />
    </group>
  );
}

// ---------- the rest of the office ----------

function Plant({ p, big }: { p: [number, number, number]; big?: boolean }) {
  const k = big ? 1.4 : 1;
  return (
    <group position={p} scale={k}>
      <mesh position={[0, 0.16, 0]} castShadow>
        <cylinderGeometry args={[0.17, 0.13, 0.32, 10]} />
        <meshLambertMaterial color="#ece6db" />
      </mesh>
      {[0, 1, 2, 3, 4].map((i) => (
        <mesh key={i} position={[Math.sin(i * 1.3) * 0.08, 0.5 + i * 0.07, Math.cos(i * 1.3) * 0.08]} rotation={[Math.sin(i) * 0.4, i, Math.cos(i) * 0.4]} castShadow>
          <coneGeometry args={[0.09, 0.42, 4]} />
          <meshLambertMaterial color={i % 2 ? "#3fa37d" : "#5cc39a"} />
        </mesh>
      ))}
    </group>
  );
}

function ServerRacks() {
  const leds = useRef<THREE.Group>(null);
  useFrame(({ clock }) => {
    leds.current?.children.forEach((m, i) => {
      const mat = (m as THREE.Mesh).material as THREE.MeshBasicMaterial;
      const on = Math.sin(clock.elapsedTime * (2 + (i % 5)) + i * 1.9) > -0.2;
      mat.color.set(on ? (i % 4 === 0 ? "#38bdf8" : "#22c55e") : "#14532d");
    });
  });
  const racks = [-10.4, -9.6, -8.8, -8.0];
  return (
    <group>
      {racks.map((x) => (
        <group key={x} position={[x, 0, -6.45]}>
          <Box p={[0, 0.8, 0]} s={[0.72, 1.6, 0.85]} c="#1f2233" />
          <Box p={[0, 0.8, 0.43]} s={[0.66, 1.52, 0.02]} c="#2b2f45" />
        </group>
      ))}
      <group ref={leds}>
        {racks.flatMap((x, r) =>
          Array.from({ length: 8 }, (_, i) => (
            <mesh key={`${r}-${i}`} position={[x - 0.22 + (i % 2) * 0.1, 0.35 + Math.floor(i / 2) * 0.32, -6.0]}>
              <planeGeometry args={[0.05, 0.03]} />
              <meshBasicMaterial color="#22c55e" toneMapped={false} />
            </mesh>
          )),
        )}
      </group>
    </group>
  );
}

function MeetingArea() {
  const seats = BREAK_SPOTS.filter((s) => s.pose === "sit");
  return (
    <group>
      <mesh position={[-0.45, 0.002, -4.6]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
        <circleGeometry args={[1.55, 32]} />
        <meshLambertMaterial color="#d9cdea" />
      </mesh>
      <mesh position={[-0.45, 0.46, -4.6]} castShadow receiveShadow>
        <cylinderGeometry args={[0.8, 0.8, 0.06, 28]} />
        <meshLambertMaterial color="#c98d5f" />
      </mesh>
      <mesh position={[-0.45, 0.22, -4.6]} castShadow>
        <cylinderGeometry args={[0.1, 0.2, 0.44, 10]} />
        <meshLambertMaterial color={WOOD_DARK} />
      </mesh>
      {seats.map((s, i) => (
        <group key={i} position={[s.x, 0, s.z]} rotation={[0, s.facing + Math.PI, 0]}>
          <OfficeChair color="#6b6f8e" />
        </group>
      ))}
      {/* the chair nobody uses, opposite the third seat */}
      <group position={[-0.45, 0, -5.9]} rotation={[0, Math.PI, 0]}>
        <OfficeChair color="#6b6f8e" />
      </group>
    </group>
  );
}

function Kitchen() {
  const steam = useRef<THREE.Group>(null);
  useFrame(({ clock }) => {
    steam.current?.children.forEach((m, i) => {
      const t = (clock.elapsedTime * 0.5 + i / 3) % 1;
      m.position.y = 0.95 + t * 0.35;
      m.scale.setScalar(0.6 + t);
      ((m as THREE.Mesh).material as THREE.MeshBasicMaterial).opacity = 0.35 * (1 - t);
    });
  });
  return (
    <group>
      <Box p={[4.6, 0.45, -6.55]} s={[3.0, 0.9, 0.8]} c="#eef0f5" />
      <Box p={[4.6, 0.92, -6.55]} s={[3.08, 0.05, 0.86]} c="#7a7f96" />
      {/* coffee machine */}
      <Box p={[3.9, 1.12, -6.65]} s={[0.4, 0.38, 0.36]} c="#2a2d3d" />
      <Box p={[3.9, 1.0, -6.42]} s={[0.12, 0.02, 0.1]} c="#9ca3af" />
      <group ref={steam} position={[3.9, 0, -6.4]}>
        {[0, 1, 2].map((i) => (
          <mesh key={i}>
            <sphereGeometry args={[0.04, 6, 6]} />
            <meshBasicMaterial color="#ffffff" transparent opacity={0.3} />
          </mesh>
        ))}
      </group>
      {/* kettle and cups */}
      <mesh position={[5.1, 1.03, -6.6]} castShadow>
        <cylinderGeometry args={[0.1, 0.12, 0.18, 10]} />
        <meshLambertMaterial color="#e07a5f" />
      </mesh>
      {[5.55, 5.75].map((x) => (
        <mesh key={x} position={[x, 0.99, -6.45]} castShadow>
          <cylinderGeometry args={[0.04, 0.035, 0.08, 8]} />
          <meshLambertMaterial color="#f8fafc" />
        </mesh>
      ))}
      {/* fridge */}
      <Box p={[6.55, 0.85, -6.5]} s={[0.75, 1.7, 0.8]} c="#e2e5ee" />
      <Box p={[6.25, 1.1, -6.08]} s={[0.04, 0.4, 0.04]} c="#9ca3af" />
      {/* water cooler */}
      <group position={[2.2, 0, -6.55]}>
        <Box p={[0, 0.45, 0]} s={[0.36, 0.9, 0.36]} c="#eef2f7" />
        <mesh position={[0, 1.08, 0]} castShadow>
          <cylinderGeometry args={[0.15, 0.15, 0.36, 12]} />
          <meshLambertMaterial color="#7dd3fc" transparent opacity={0.75} />
        </mesh>
      </group>
    </group>
  );
}

function MayaCorner() {
  return (
    <group>
      <mesh position={[8.3, 0.002, -5.3]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
        <planeGeometry args={[3.6, 2.6]} />
        <meshLambertMaterial color="#c9c2f3" />
      </mesh>
      {/* bookshelf */}
      <group position={[9.6, 0, -6.6]}>
        <Box p={[0, 0.75, 0]} s={[1.6, 1.5, 0.55]} c={WOOD_DARK} />
        {[0.35, 0.8, 1.22].map((y) => (
          <group key={y}>
            <Box p={[0, y, 0.2]} s={[1.5, 0.03, 0.2]} c={WOOD} />
            {[-0.6, -0.45, -0.32, -0.1, 0.1, 0.25, 0.5].map((x, i) => (
              <Box key={x} p={[x, y + 0.13, 0.2]} s={[0.1, 0.24 - (i % 3) * 0.03, 0.16]} c={["#5b4cf0", "#e07a5f", "#0891b2", "#f59e0b", "#16a34a"][(i + Math.round(y * 10)) % 5]} />
            ))}
          </group>
        ))}
      </group>
      <Plant p={[10.4, 0, -4.2]} big />
    </group>
  );
}

function Lounge() {
  const sofa = (p: [number, number, number], rot: number, color: string) => (
    <group position={p} rotation={[0, rot, 0]}>
      <Box p={[0, 0.22, 0]} s={[2.4, 0.28, 0.85]} c={color} />
      <Box p={[0, 0.5, 0.33]} s={[2.4, 0.5, 0.2]} c={color} />
      <Box p={[-1.12, 0.38, 0]} s={[0.2, 0.36, 0.85]} c={color} />
      <Box p={[1.12, 0.38, 0]} s={[0.2, 0.36, 0.85]} c={color} />
      {[-0.55, 0.55].map((x) => (
        <Box key={x} p={[x, 0.39, -0.05]} s={[1.0, 0.07, 0.7]} c={new THREE.Color(color).offsetHSL(0, 0, 0.06).getStyle()} />
      ))}
    </group>
  );
  return (
    <group>
      <mesh position={[8.2, 0.002, 3.9]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
        <planeGeometry args={[5, 4]} />
        <meshLambertMaterial color="#cfe3dc" />
      </mesh>
      {sofa([7.1, 0, 5.75], 0, "#5b5ea6")}
      {sofa([10.6, 0, 2.5], Math.PI / 2, "#e07a5f")}
      <Box p={[7.1, 0.22, 4.2]} s={[1.3, 0.06, 0.65]} c={WOOD} />
      <Box p={[7.1, 0.1, 4.2]} s={[1.1, 0.2, 0.5]} c={WOOD_DARK} />
      <mesh position={[6.8, 0.29, 4.15]} castShadow>
        <cylinderGeometry args={[0.04, 0.035, 0.08, 8]} />
        <meshLambertMaterial color="#f8fafc" />
      </mesh>
      {/* floor lamp */}
      <group position={[9.9, 0, 5.9]}>
        <Box p={[0, 0.02, 0]} s={[0.3, 0.04, 0.3]} c={METAL} />
        <Box p={[0, 0.65, 0]} s={[0.04, 1.3, 0.04]} c={METAL} />
        <mesh position={[0, 1.35, 0]}>
          <coneGeometry args={[0.2, 0.25, 12, 1, true]} />
          <meshLambertMaterial color="#fde68a" emissive="#fbbf24" emissiveIntensity={0.6} side={THREE.DoubleSide} />
        </mesh>
      </group>
    </group>
  );
}

function PingPong() {
  const ball = useRef<THREE.Mesh>(null);
  useFrame(({ clock }) => {
    if (!ball.current) return;
    const t = clock.elapsedTime * 1.4;
    ball.current.position.x = 2.5 + Math.sin(t) * 0.8;
    ball.current.position.y = 0.55 + Math.abs(Math.cos(t * 2)) * 0.18;
  });
  return (
    <group>
      <Box p={[2.5, 0.45, 3.6]} s={[2.0, 0.05, 1.1]} c="#2f8f6f" />
      <Box p={[2.5, 0.475, 3.6]} s={[0.02, 0.003, 1.1]} c="#f8fafc" />
      <Box p={[2.5, 0.53, 3.6]} s={[0.03, 0.12, 1.12]} c="#e5e7eb" />
      {[
        [1.65, 3.15],
        [3.35, 3.15],
        [1.65, 4.05],
        [3.35, 4.05],
      ].map(([x, z], i) => (
        <Box key={i} p={[x, 0.21, z]} s={[0.05, 0.42, 0.05]} c={METAL} />
      ))}
      <mesh ref={ball} position={[2.5, 0.55, 3.6]}>
        <sphereGeometry args={[0.035, 8, 8]} />
        <meshBasicMaterial color="#fb923c" />
      </mesh>
    </group>
  );
}

/** Everything that does not belong to one agent. */
export function OfficeProps() {
  return (
    <group>
      <ServerRacks />
      <MeetingArea />
      <Kitchen />
      <MayaCorner />
      <Lounge />
      <PingPong />
      <Plant p={[-10.3, 0, 6.2]} big />
      <Plant p={[10.3, 0, 6.2]} big />
      <Plant p={[-10.3, 0, -2.4]} />
      <Plant p={[-6.8, 0, -6.4]} />
      <Plant p={[-5.6, 0, 6.3]} />
      {/* a rug under each pod */}
      {[
        [-4, -0.6],
        [1.4, -0.6],
        [6.6, -0.6],
      ].map(([x, z]) => (
        <mesh key={x} position={[x, 0.002, z]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
          <planeGeometry args={[4.4, 3.4]} />
          <meshLambertMaterial color="#e2d6c3" />
        </mesh>
      ))}
    </group>
  );
}
