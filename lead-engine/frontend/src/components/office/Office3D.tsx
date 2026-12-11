import { OrbitControls, OrthographicCamera } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Eye, EyeOff, Maximize2, Minimize2, RotateCcw } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { agentState, type AgentsData } from "@/lib/agents";
import { isDark, useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";

import { AgentFigure, type Look, type Sim, type Status } from "./Agent";
import { OfficeProps, PALETTES, Room, Workstation, type ScreenState } from "./Furniture";
import { BOARD_SPOT, BREAK_SPOTS, DESKS, findPath, seatOf, type Spot } from "./layout";

type Controls = { reset: () => void; saveState: () => void };

/** How each agent looks: shirt in its own colour, the rest varied so the team reads as people. */
const LOOKS: Record<string, Look> = {
  maya: { shirt: "#5b4cf0", skin: "#c68863", hair: "#1c1410", trousers: "#2d3142", longHair: true },
  farhan: { shirt: "#0ea5e9", skin: "#a86f4c", hair: "#231a14", trousers: "#334155" },
  rakib: { shirt: "#f59e0b", skin: "#b67a54", hair: "#16110e", trousers: "#3b3f52", headset: true },
  imran: { shirt: "#10b981", skin: "#9c6644", hair: "#2a1d16", trousers: "#2f3a4a" },
  sadia: { shirt: "#ec4899", skin: "#d39b76", hair: "#2b1b12", trousers: "#383c52", longHair: true },
  tania: { shirt: "#d946ef", skin: "#c99272", hair: "#3a2418", trousers: "#2f3346", longHair: true },
  zara: { shirt: "#0d9488", skin: "#b9805a", hair: "#2a1a12", trousers: "#2d3446", longHair: true },
  kabir: { shirt: "#ca8a04", skin: "#a86f4c", hair: "#16110e", trousers: "#334155" },
  laila: { shirt: "#be123c", skin: "#d39b76", hair: "#1c1410", trousers: "#2f3346", longHair: true },
  rumi: { shirt: "#7c3aed", skin: "#b07a56", hair: "#1b1410", trousers: "#273043" },
  sumon: { shirt: "#475569", skin: "#9c6644", hair: "#111111", trousers: "#1f2937" },
  arif: { shirt: "#6366f1", skin: "#b07850", hair: "#3a2a1e", trousers: "#2b3040" },
  mithila: { shirt: "#14b8a6", skin: "#c98f6a", hair: "#1a120d", trousers: "#2d3446", longHair: true },
  tanvir: { shirt: "#64748b", skin: "#a2704f", hair: "#111111", trousers: "#1f2937" },
  nadia: { shirt: "#8b5cf6", skin: "#d6a27d", hair: "#4a2f20", trousers: "#2f3346", longHair: true },
  rafi: { shirt: "#06b6d4", skin: "#b9805a", hair: "#1d1510", trousers: "#334155" },
  nusrat: { shirt: "#f97316", skin: "#cf9873", hair: "#24170f", trousers: "#3a3d50", longHair: true },
  sentinel: { shirt: "#334155", skin: "#9a6646", hair: "#0f0f10", trousers: "#111827" },
};

const WALK_SPEED = 1.35; // metres per second

function statusOf(code: string, data: AgentsData, preview: boolean): Status {
  const a = data.agents.find((x) => x.code === code);
  if (!a) return "off";
  const s = agentState(a, data.halted);
  if (preview && s !== "error") return "working";
  if (s === "running") return "working";
  if (s === "soon") return "off";
  return s;
}

/** What an agent does while it works. */
function workSpot(code: string, now: number, sim: Sim): Spot {
  const seat = seatOf(DESKS[code]);
  if (code === "nadia") return BOARD_SPOT;
  if (code === "rakib") return { ...seat, activity: "call" };
  if (code === "sentinel") return { ...seat, activity: "scan" };
  if (code === "maya") {
    // Maya walks round the floor and stops by each desk for a word
    if (sim.goal === "patrol" && now < sim.until && sim.target) return sim.target;
    const others = Object.keys(DESKS).filter((c) => c !== "maya" && c !== "sentinel");
    const visit = others[Math.floor(Math.random() * others.length)];
    const d = DESKS[visit];
    const side = seatOf(d);
    return {
      x: side.x + Math.cos(d.facing) * 0.55,
      z: side.z - Math.sin(d.facing) * 0.55,
      facing: d.facing - Math.PI / 2,
      pose: "stand",
      activity: "talk",
    };
  }
  return { ...seat, activity: "type" };
}

function Simulation({ sims, statuses, reduced }: { sims: React.RefObject<Map<string, Sim>>; statuses: Record<string, Status>; reduced: boolean }) {
  const taken = useRef(new Map<number, string>());
  useFrame(({ clock }, delta) => {
    const now = clock.elapsedTime;
    const dt = Math.min(delta, 0.05);
    for (const sim of sims.current.values()) {
      const status = statuses[sim.code] ?? "off";
      const seat = seatOf(DESKS[sim.code]);
      let want: Spot = { ...seat, activity: status === "error" ? "error" : "relax" };
      let goal: Sim["goal"] = "desk";

      if (status === "working") {
        want = workSpot(sim.code, now, sim);
        goal = sim.code === "maya" ? "patrol" : sim.code === "nadia" ? "board" : "desk";
        if (sim.code === "maya" && want !== sim.target) sim.until = now + 14 + Math.random() * 6;
      } else if (status !== "error" && !reduced) {
        // nothing to do: now and then a break (coffee, the sofa, the window, a chat), then back to the desk
        if (sim.goal === "break" && now < sim.until && sim.target) {
          want = sim.target;
          goal = "break";
        } else if (sim.goal !== "break" && now > sim.nextBreak && !sim.walking) {
          const freeSpots = BREAK_SPOTS.map((s, i) => [s, i] as const).filter(([, i]) => !taken.current.has(i));
          if (freeSpots.length) {
            const [spot, i] = freeSpots[Math.floor(Math.random() * freeSpots.length)];
            taken.current.set(i, sim.code);
            sim.breakSpot = i;
            sim.until = now + 9 + Math.random() * 10;
            want = spot;
            goal = "break";
          }
        }
      }
      if (goal !== "break" && sim.breakSpot >= 0) {
        taken.current.delete(sim.breakSpot);
        sim.breakSpot = -1;
        sim.nextBreak = now + 18 + Math.random() * 40;
      }
      sim.goal = goal;

      // a new place to be: plan the walk there
      const moved = !sim.target || sim.target.x !== want.x || sim.target.z !== want.z;
      sim.target = want;
      if (moved) {
        if (reduced) {
          sim.x = want.x;
          sim.z = want.z;
          sim.path = [];
        } else {
          sim.path = findPath({ x: sim.x, z: sim.z }, want);
        }
      }
      if (sim.path.length) {
        const next = sim.path[0];
        const dx = next.x - sim.x;
        const dz = next.z - sim.z;
        const dist = Math.hypot(dx, dz);
        const step = WALK_SPEED * dt;
        if (dist <= step) {
          sim.x = next.x;
          sim.z = next.z;
          sim.path.shift();
        } else {
          sim.x += (dx / dist) * step;
          sim.z += (dz / dist) * step;
          sim.facing = Math.atan2(dx, dz);
        }
        sim.walking = sim.path.length > 0;
      } else {
        sim.walking = false;
      }
      if (!sim.walking) {
        sim.facing = want.facing;
        sim.pose = want.pose;
        sim.activity = want.activity;
      }
    }
  });
  return null;
}

/** Fits the whole floor in view when the panel changes size. */
function FitZoom({ controls }: { controls: React.RefObject<Controls | null> }) {
  const { camera, size } = useThree();
  useEffect(() => {
    const zoom = Math.min(size.width / 27, size.height / 17);
    camera.zoom = zoom;
    camera.updateProjectionMatrix();
    controls.current?.saveState();
  }, [camera, size.width, size.height, controls]);
  return null;
}

export default function Office3D({ data, onOpen }: { data: AgentsData; onOpen: (code: string) => void }) {
  const { t } = useTranslation();
  const theme = useTheme((s) => s.theme); // re-render when the theme changes
  const palette = PALETTES[theme && isDark() ? "dark" : "light"];
  const [preview, setPreview] = useState(false);
  const [full, setFull] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const controls = useRef<Controls | null>(null);
  const reduced = useMemo(() => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches, []);

  const codes = Object.keys(DESKS);
  const statuses = useMemo(
    () => Object.fromEntries(codes.map((c) => [c, statusOf(c, data, preview)])) as Record<string, Status>,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [data, preview],
  );
  const sims = useRef<Map<string, Sim>>(new Map());
  if (!sims.current.size) {
    codes.forEach((code, i) => {
      const seat = seatOf(DESKS[code]);
      sims.current.set(code, {
        code, x: seat.x, z: seat.z, facing: seat.facing, path: [], walking: false, pose: "sit", activity: "relax",
        target: null, goal: "desk", until: 0, nextBreak: 6 + i * 4 + Math.random() * 10, phase: i * 1.7, breakSpot: -1,
      });
    });
  }

  useEffect(() => {
    const onChange = () => setFull(document.fullscreenElement === wrap.current);
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);
  useEffect(() => () => void (document.body.style.cursor = ""), []);

  const count = (s: Status) => codes.filter((c) => statuses[c] === s).length;
  const tags: Partial<Record<string, string>> = {
    rakib: t("office.tag.call"),
    nadia: t("office.tag.board"),
    maya: t("office.tag.rounds"),
    sentinel: t("office.tag.watch"),
  };

  return (
    <div ref={wrap} className={cn("relative overflow-hidden rounded-panel border border-border bg-[radial-gradient(ellipse_at_50%_35%,var(--surface)_0%,var(--bg)_75%)] shadow-card", full ? "h-screen" : "h-[min(72vh,680px)] min-h-[420px]")}>
      <Canvas shadows dpr={[1, 1.75]} gl={{ antialias: true, alpha: true }} frameloop={reduced ? "demand" : "always"}>
        <OrthographicCamera makeDefault position={[17, 16, 17]} zoom={40} near={-100} far={200} />
        <OrbitControls
          ref={controls as never}
          makeDefault
          target={[0, 0.4, 0]}
          enableDamping
          dampingFactor={0.12}
          minZoom={18}
          maxZoom={160}
          minPolarAngle={0.45}
          maxPolarAngle={1.2}
          minAzimuthAngle={0.05}
          maxAzimuthAngle={1.5}
          screenSpacePanning
        />
        <FitZoom controls={controls} />
        <hemisphereLight args={["#ffffff", "#b8ae9c", palette.dark ? 0.75 : 1.05]} />
        <directionalLight
          position={[9, 18, 12]}
          intensity={palette.dark ? 1.0 : 1.35}
          castShadow
          shadow-mapSize={[2048, 2048]}
          shadow-camera-left={-16}
          shadow-camera-right={16}
          shadow-camera-top={16}
          shadow-camera-bottom={-16}
          shadow-bias={-0.0005}
        />
        <Room palette={palette} />
        <OfficeProps />
        {codes.map((code, i) => (
          <Workstation key={code} desk={DESKS[code]} state={statuses[code] as ScreenState} seed={i * 3.1} hue={LOOKS[code].shirt} />
        ))}
        <Simulation sims={sims} statuses={statuses} reduced={reduced} />
        {codes.map((code) => (
          <AgentFigure
            key={code}
            sims={sims}
            code={code}
            look={LOOKS[code]}
            name={t(`agents.${code}.name`)}
            status={statuses[code]}
            tag={statuses[code] === "working" ? tags[code] ?? null : null}
            onOpen={onOpen}
          />
        ))}
      </Canvas>

      {/* controls over the scene */}
      <div className="pointer-events-none absolute inset-x-0 top-0 flex items-start justify-between gap-2 p-3">
        <div className="pointer-events-auto flex flex-wrap gap-1.5">
          <Chip tone="#22c55e" label={t("office.working", { count: count("working") })} />
          <Chip tone="#f59e0b" label={t("office.idle", { count: count("idle") })} />
          <Chip tone="#94a3b8" label={t("office.off", { count: count("off") })} />
          {count("error") + count("halted") > 0 && <Chip tone="#ef4444" label={t("office.error", { count: count("error") + count("halted") })} />}
        </div>
        <div className="pointer-events-auto flex gap-1.5">
          <OverlayButton onClick={() => setPreview((p) => !p)} active={preview} label={preview ? t("office.previewOff") : t("office.previewOn")}>
            {preview ? <EyeOff /> : <Eye />}
            <span className="hidden sm:inline">{preview ? t("office.previewOff") : t("office.previewOn")}</span>
          </OverlayButton>
          <OverlayButton onClick={() => controls.current?.reset()} label={t("office.reset")}>
            <RotateCcw />
          </OverlayButton>
          <OverlayButton
            onClick={() => (document.fullscreenElement ? void document.exitFullscreen() : void wrap.current?.requestFullscreen())}
            label={full ? t("office.exitFull") : t("office.full")}
          >
            {full ? <Minimize2 /> : <Maximize2 />}
          </OverlayButton>
        </div>
      </div>
      {preview && (
        <p className="pointer-events-none absolute inset-x-0 top-14 mx-auto w-fit rounded-full bg-[#0f1426]/80 px-3 py-1 text-[12px] font-medium text-white backdrop-blur">
          {t("office.previewNote")}
        </p>
      )}
      <p className="pointer-events-none absolute bottom-3 left-3 rounded-full bg-[#0f1426]/70 px-3 py-1.5 text-[12px] text-white/85 backdrop-blur">
        {t("office.hint")}
      </p>
    </div>
  );
}

function Chip({ tone, label }: { tone: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-[#0f1426]/75 px-2.5 py-1 text-[12px] font-semibold text-white backdrop-blur">
      <span className="size-2 rounded-full" style={{ background: tone }} />
      {label}
    </span>
  );
}

function OverlayButton({ onClick, label, active, children }: { onClick: () => void; label: string; active?: boolean; children: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className={cn(
        "inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-[12px] font-semibold text-white backdrop-blur transition-colors [&_svg]:size-3.5",
        active ? "bg-primary/90 hover:bg-primary" : "bg-[#0f1426]/75 hover:bg-[#0f1426]/90",
      )}
    >
      {children}
    </button>
  );
}
