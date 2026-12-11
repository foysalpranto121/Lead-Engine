import { Html } from "@react-three/drei";
import { useFrame } from "@react-three/fiber";
import { memo, useRef, type RefObject } from "react";
import * as THREE from "three";

import type { Activity, Pose, Pt, Spot } from "./layout";

/** What the office simulation knows about one agent, updated every frame. */
export interface Sim {
  code: string;
  x: number;
  z: number;
  facing: number;
  path: Pt[];
  walking: boolean;
  pose: Pose;
  activity: Activity;
  target: Spot | null;
  goal: "desk" | "break" | "board" | "patrol";
  until: number;
  nextBreak: number;
  phase: number;
  breakSpot: number;
}

export interface Look {
  shirt: string;
  skin: string;
  hair: string;
  trousers: string;
  headset?: boolean;
  longHair?: boolean;
}

export type Status = "working" | "idle" | "off" | "error" | "halted";

const DOT: Record<Status, string> = {
  working: "#22c55e",
  idle: "#f59e0b",
  off: "#94a3b8",
  error: "#ef4444",
  halted: "#ef4444",
};

function Part({ p, s, c }: { p: [number, number, number]; s: [number, number, number]; c: string }) {
  return (
    <mesh position={p} castShadow>
      <boxGeometry args={s} />
      <meshLambertMaterial color={c} />
    </mesh>
  );
}

const SIT_HEIGHT: Record<Pose, number> = { sit: 0.36, lounge: 0.48, stand: 0.42 };

/**
 * A voxel person. Its pose comes from its Sim: walking (legs and arms swing), sitting at the desk (typing,
 * on the phone, watching screens, resting), standing (coffee, window, whiteboard, a chat) or lounging.
 */
export const AgentFigure = memo(function AgentFigure({
  sims,
  code,
  look,
  name,
  status,
  tag,
  onOpen,
}: {
  sims: RefObject<Map<string, Sim>>;
  code: string;
  look: Look;
  name: string;
  status: Status;
  tag: string | null;
  onOpen: (code: string) => void;
}) {
  const root = useRef<THREE.Group>(null);
  const body = useRef<THREE.Group>(null);
  const head = useRef<THREE.Group>(null);
  const hipL = useRef<THREE.Group>(null);
  const hipR = useRef<THREE.Group>(null);
  const kneeL = useRef<THREE.Group>(null);
  const kneeR = useRef<THREE.Group>(null);
  const armL = useRef<THREE.Group>(null);
  const armR = useRef<THREE.Group>(null);
  const elbowL = useRef<THREE.Group>(null);
  const elbowR = useRef<THREE.Group>(null);
  const phone = useRef<THREE.Group>(null);
  const cup = useRef<THREE.Group>(null);
  const pen = useRef<THREE.Group>(null);
  const ring = useRef<THREE.Mesh>(null);

  useFrame(({ clock }, dt) => {
    const sim = sims.current?.get(code);
    if (!sim || !root.current) return;
    const t = clock.elapsedTime + sim.phase;
    const g = root.current;
    // position and turn, smoothed
    g.position.x += (sim.x - g.position.x) * Math.min(1, dt * 14);
    g.position.z += (sim.z - g.position.z) * Math.min(1, dt * 14);
    let d = sim.facing - g.rotation.y;
    while (d > Math.PI) d -= Math.PI * 2;
    while (d < -Math.PI) d += Math.PI * 2;
    g.rotation.y += d * Math.min(1, dt * 8);

    const walking = sim.walking;
    const pose: Pose = walking ? "stand" : sim.pose;
    const act: Activity = walking ? "look" : sim.activity;
    const seated = pose !== "stand";
    const set = (r: RefObject<THREE.Group | null>, x = 0, y = 0, z = 0) => {
      if (r.current) r.current.rotation.set(x, y, z);
    };

    // body height: standing hips at 0.42; sitting lowers them onto the seat
    const bob = walking ? Math.abs(Math.sin(t * 9)) * 0.035 : 0;
    if (body.current) {
      body.current.position.y = SIT_HEIGHT[pose] - 0.42 + bob;
      body.current.position.z = seated && (act === "type" || act === "scan" || act === "error") ? 0.1 : 0;
      body.current.rotation.x = seated && act === "type" ? 0.12 : pose === "lounge" ? -0.18 : 0;
    }

    // legs
    if (walking) {
      const s = Math.sin(t * 9) * 0.55;
      set(hipL, s);
      set(hipR, -s);
      set(kneeL, Math.max(0, -s) * 0.9);
      set(kneeR, Math.max(0, s) * 0.9);
    } else if (seated) {
      const k = pose === "lounge" ? -1.35 : -Math.PI / 2;
      set(hipL, k, 0, 0.04);
      set(hipR, k, 0, -0.04);
      set(kneeL, Math.PI / 2 - 0.05);
      set(kneeR, Math.PI / 2 - 0.05);
    } else {
      set(hipL);
      set(hipR);
      set(kneeL);
      set(kneeR);
    }

    // arms and head, by what they are doing
    let headX = 0;
    let headY = 0;
    let headZ = 0;
    const showPhone = act === "call";
    const showCup = act === "coffee";
    const showPen = act === "board";
    if (walking) {
      const s = Math.sin(t * 9) * 0.5;
      set(armL, -s);
      set(armR, s);
      set(elbowL, -0.25);
      set(elbowR, -0.25);
    } else if (act === "type" || act === "scan") {
      const fast = act === "type" ? 13 : 5;
      set(armL, -0.75, 0, 0.12);
      set(armR, -0.75, 0, -0.12);
      set(elbowL, -0.75 + Math.sin(t * fast) * 0.12);
      set(elbowR, -0.75 + Math.sin(t * fast + Math.PI) * 0.12);
      headX = act === "type" ? 0.12 + Math.sin(t * 2.1) * 0.03 : 0.05;
      headY = act === "scan" ? Math.sin(t * 0.7) * 0.55 : Math.sin(t * 0.4) * 0.08;
    } else if (act === "call") {
      set(armR, -0.25, 0, -0.55);
      set(elbowR, -2.45);
      set(armL, -0.7 + Math.sin(t * 2.2) * 0.35, 0, 0.18);
      set(elbowL, -0.9 + Math.sin(t * 3.1) * 0.25);
      headZ = -0.14;
      headY = Math.sin(t * 1.3) * 0.2;
      headX = Math.sin(t * 6) * 0.04; // talking
    } else if (act === "board") {
      set(armR, -2.3 + Math.sin(t * 2.4) * 0.18, 0, -0.15 + Math.cos(t * 2.4) * 0.15);
      set(elbowR, -0.35);
      set(armL, 0.1, 0, 0.08);
      set(elbowL, -0.2);
      headX = -0.12;
    } else if (act === "coffee") {
      const sip = Math.sin(t * 0.9) > 0.75;
      set(armR, sip ? -1.25 : -0.55, 0, -0.1);
      set(elbowR, sip ? -1.65 : -0.95);
      set(armL, 0.05, 0, 0.06);
      set(elbowL, -0.1);
      headX = sip ? -0.18 : 0.05;
      headY = sip ? 0 : Math.sin(t * 0.5) * 0.3;
    } else if (act === "talk") {
      set(armL, -0.45 + Math.sin(t * 2.0) * 0.4, 0, 0.15);
      set(armR, -0.35 + Math.sin(t * 2.6 + 1) * 0.35, 0, -0.15);
      set(elbowL, -0.9);
      set(elbowR, -0.8);
      headY = Math.sin(t * 0.9) * 0.25;
      headX = Math.sin(t * 5) * 0.03;
    } else if (act === "error") {
      set(armR, -2.6, 0, -0.35);
      set(elbowR, -1.5);
      set(armL, -0.6, 0, 0.1);
      set(elbowL, -0.6);
      headY = Math.sin(t * 4) * 0.18;
      headX = 0.1;
    } else if (seated) {
      // resting: hands on the lap, now and then a stretch, looking around
      const stretch = Math.sin(t * 0.21) > 0.93;
      if (stretch) {
        set(armL, -2.9, 0, 0.25);
        set(armR, -2.9, 0, -0.25);
        set(elbowL, -0.3);
        set(elbowR, -0.3);
        headX = -0.25;
      } else {
        set(armL, -0.5, 0, 0.1);
        set(armR, -0.5, 0, -0.1);
        set(elbowL, -0.55);
        set(elbowR, -0.55);
        headY = Math.sin(t * 0.35) * 0.45;
      }
    } else {
      // standing and looking out (window) or waiting
      set(armL, 0.05 + Math.sin(t * 1.1) * 0.03, 0, 0.06);
      set(armR, 0.05 - Math.sin(t * 1.1) * 0.03, 0, -0.06);
      set(elbowL, -0.15);
      set(elbowR, -0.15);
      headY = Math.sin(t * 0.4) * 0.35;
    }
    if (head.current) head.current.rotation.set(headX, headY, headZ);
    if (phone.current) phone.current.visible = showPhone;
    if (cup.current) cup.current.visible = showCup;
    if (pen.current) pen.current.visible = showPen;
    if (ring.current) {
      ring.current.visible = showPhone;
      const k = (t * 0.9) % 1;
      ring.current.scale.setScalar(0.6 + k * 0.9);
      (ring.current.material as THREE.MeshBasicMaterial).opacity = 0.6 * (1 - k);
    }
  });

  const { shirt, skin, hair, trousers } = look;
  return (
    <group ref={root}>
      {/* soft shadow under the feet */}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.004, 0]}>
        <circleGeometry args={[0.2, 14]} />
        <meshBasicMaterial color="#000000" transparent opacity={0.16} />
      </mesh>
      <group
        ref={body}
        onClick={(e) => {
          e.stopPropagation();
          onOpen(code);
        }}
        onPointerOver={(e) => {
          e.stopPropagation();
          document.body.style.cursor = "pointer";
        }}
        onPointerOut={() => {
          document.body.style.cursor = "";
        }}
      >
        {/* legs: hip and knee joints */}
        {([
          [hipL, kneeL, 0.075],
          [hipR, kneeR, -0.075],
        ] as const).map(([hip, knee, x]) => (
          <group key={x} ref={hip} position={[x, 0.42, 0]}>
            <Part p={[0, -0.1, 0]} s={[0.12, 0.2, 0.14]} c={trousers} />
            <group ref={knee} position={[0, -0.2, 0]}>
              <Part p={[0, -0.09, 0]} s={[0.11, 0.18, 0.13]} c={trousers} />
              <Part p={[0, -0.195, 0.03]} s={[0.12, 0.05, 0.19]} c="#22252f" />
            </group>
          </group>
        ))}
        {/* torso */}
        <Part p={[0, 0.61, 0]} s={[0.34, 0.4, 0.2]} c={shirt} />
        <Part p={[0, 0.43, 0]} s={[0.35, 0.05, 0.21]} c="#2b2e3c" />
        {/* arms: shoulder and elbow joints */}
        {([
          [armL, elbowL, 0.225, null],
          [armR, elbowR, -0.225, "r"],
        ] as const).map(([arm, elbow, x, side]) => (
          <group key={x} ref={arm} position={[x, 0.78, 0]}>
            <Part p={[0, -0.09, 0]} s={[0.1, 0.19, 0.12]} c={shirt} />
            <group ref={elbow} position={[0, -0.18, 0]}>
              <Part p={[0, -0.08, 0]} s={[0.09, 0.17, 0.11]} c={shirt} />
              <Part p={[0, -0.2, 0]} s={[0.09, 0.08, 0.1]} c={skin} />
              {side === "r" && (
                <>
                  <group ref={phone} position={[0.03, -0.22, 0.04]}>
                    <Part p={[0, 0, 0]} s={[0.04, 0.16, 0.07]} c="#111827" />
                  </group>
                  <group ref={cup} position={[0, -0.25, 0.06]}>
                    <mesh>
                      <cylinderGeometry args={[0.045, 0.04, 0.09, 8]} />
                      <meshLambertMaterial color="#f8fafc" />
                    </mesh>
                  </group>
                  <group ref={pen} position={[0, -0.27, 0.02]}>
                    <Part p={[0, 0, 0]} s={[0.025, 0.12, 0.025]} c="#5b4cf0" />
                  </group>
                </>
              )}
            </group>
          </group>
        ))}
        {/* head */}
        <group ref={head} position={[0, 0.82, 0]}>
          <Part p={[0, 0.15, 0]} s={[0.3, 0.3, 0.28]} c={skin} />
          <Part p={[0, 0.31, -0.01]} s={[0.32, 0.07, 0.31]} c={hair} />
          <Part p={[0, 0.2, -0.145]} s={[0.32, look.longHair ? 0.34 : 0.2, 0.04]} c={hair} />
          {look.longHair && (
            <>
              <Part p={[0.155, 0.12, -0.04]} s={[0.03, 0.32, 0.22]} c={hair} />
              <Part p={[-0.155, 0.12, -0.04]} s={[0.03, 0.32, 0.22]} c={hair} />
            </>
          )}
          <Part p={[0.065, 0.17, 0.142]} s={[0.045, 0.05, 0.01]} c="#1f2233" />
          <Part p={[-0.065, 0.17, 0.142]} s={[0.045, 0.05, 0.01]} c="#1f2233" />
          <Part p={[0, 0.07, 0.142]} s={[0.08, 0.02, 0.01]} c="#9a5b52" />
          {look.headset && (
            <>
              <Part p={[0, 0.34, 0]} s={[0.34, 0.03, 0.04]} c="#1f2233" />
              <Part p={[0.165, 0.17, 0]} s={[0.04, 0.1, 0.08]} c="#1f2233" />
              <Part p={[0.12, 0.06, 0.1]} s={[0.12, 0.02, 0.02]} c="#1f2233" />
            </>
          )}
          {/* sound rings while on a call */}
          <mesh ref={ring} position={[-0.32, 0.18, 0]} rotation={[0, Math.PI / 2, 0]}>
            <ringGeometry args={[0.07, 0.09, 16]} />
            <meshBasicMaterial color="#22c55e" transparent opacity={0.5} side={THREE.DoubleSide} />
          </mesh>
        </group>
      </group>
      {/* the name tag above the head */}
      <Html position={[0, 1.55, 0]} center zIndexRange={[10, 0]} style={{ pointerEvents: "none" }}>
        <button
          type="button"
          onClick={() => onOpen(code)}
          style={{ pointerEvents: "auto" }}
          className="flex items-center gap-1.5 rounded-full border border-white/15 bg-[#0f1426]/85 px-2.5 py-1 text-[12px] leading-none font-semibold whitespace-nowrap text-white shadow-lg backdrop-blur-sm transition-transform hover:scale-105"
        >
          <span className="size-2 rounded-full" style={{ background: DOT[status], boxShadow: status === "working" ? `0 0 8px ${DOT[status]}` : undefined }} />
          {name}
          {tag && <span className="font-medium text-white/65">{tag}</span>}
        </button>
      </Html>
    </group>
  );
});
