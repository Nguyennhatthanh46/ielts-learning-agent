/**
 * Authored SVG agent mascots for the landing page. One drawing system (same head, stroke and
 * palette); the accessory and its loop tell which real agent of the system it stands for:
 * examiner (UC-02/07), moderator (UC-07), speaking examiner (UC-03), generator + validator
 * (UC-04), planner (UC-05), assistant (AssistantAgent), reporter (UC-10).
 * Decorative: every use sits next to a text label, so the SVGs are aria-hidden.
 * Motion lives in index.css (.bot-*) and stops under prefers-reduced-motion.
 */

import { useEffect, useRef } from "react";
import { canAnimate, hasFinePointer, subscribePointer } from "./motion";

export type AgentRole =
  | "examiner"
  | "moderator"
  | "speaking"
  | "generator"
  | "planner"
  | "assistant"
  | "reporter";

const NAVY = "#0f2557";
const SCREEN = "#0b1d47";
const EYE = "#8fbaff";
const LINE = "#0f2557";

const CHEST: Record<AgentRole, string> = {
  examiner: "#f5a64b",
  moderator: "#2f7be0",
  speaking: "#34c38f",
  generator: "#f5a64b",
  planner: "#2f7be0",
  assistant: "#34c38f",
  reporter: "#f5a64b",
};

function Accessory({ role }: { role: AgentRole }) {
  switch (role) {
    case "examiner":
      return (
        <g>
          <rect x="88" y="62" width="26" height="34" rx="3" fill="#fff" stroke={LINE} strokeWidth="2.5" />
          <path d="M93 70h16M93 76h16M93 82h10" stroke="#c3cfe2" strokeWidth="2" strokeLinecap="round" />
          <path className="bot-check" d="M94 89l4 4 8-9" fill="none" stroke="#34c38f" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
          <g className="bot-pen">
            <path d="M84 98l14-22" stroke={NAVY} strokeWidth="4" strokeLinecap="round" />
            <path d="M98 76l2.5-4" stroke="#f5a64b" strokeWidth="4" strokeLinecap="round" />
          </g>
        </g>
      );
    case "moderator":
      return (
        <g>
          <path d="M101 60v40M93 100h16" stroke={NAVY} strokeWidth="3" strokeLinecap="round" />
          <g className="bot-tilt">
            <path d="M86 62h30" stroke={NAVY} strokeWidth="3" strokeLinecap="round" />
            <path d="M88 62l-4 10h8zM114 62l-4 10h8z" fill="#e6eefb" stroke={NAVY} strokeWidth="2" strokeLinejoin="round" />
          </g>
          <circle cx="101" cy="60" r="3" fill="#f5a64b" />
        </g>
      );
    case "speaking":
      return (
        <g>
          <path d="M28 46a32 32 0 0 1 64 0" fill="none" stroke={NAVY} strokeWidth="4" strokeLinecap="round" />
          <rect x="22" y="40" width="9" height="16" rx="4" fill="#2f7be0" />
          <rect x="89" y="40" width="9" height="16" rx="4" fill="#2f7be0" />
          <path d="M93 56c0 8-6 11-14 11" fill="none" stroke={NAVY} strokeWidth="2.5" strokeLinecap="round" />
          <circle cx="78" cy="67" r="3" fill="#f5a64b" />
          <path className="bot-wave" d="M12 40a14 14 0 0 0 0 20" fill="none" stroke="#2f7be0" strokeWidth="2.5" strokeLinecap="round" />
          <path className="bot-wave bot-wave-2" d="M6 34a22 22 0 0 0 0 32" fill="none" stroke="#2f7be0" strokeWidth="2.5" strokeLinecap="round" />
        </g>
      );
    case "generator":
      return (
        <g>
          <rect x="88" y="64" width="24" height="30" rx="3" fill="#fff" stroke={LINE} strokeWidth="2.5" />
          <path className="bot-type" d="M92 72h16M92 78h16M92 84h12" stroke="#c3cfe2" strokeWidth="2" strokeLinecap="round" />
          <g className="bot-shield">
            <path d="M104 86l9-3 9 3v6c0 6-4 9-9 11-5-2-9-5-9-11z" fill="#34c38f" stroke={NAVY} strokeWidth="2" strokeLinejoin="round" />
            <path d="M109 93l3 3 5-6" fill="none" stroke="#fff" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
          </g>
        </g>
      );
    case "planner":
      return (
        <g>
          <rect x="86" y="62" width="30" height="30" rx="4" fill="#fff" stroke={LINE} strokeWidth="2.5" />
          <path d="M86 70h30" stroke={NAVY} strokeWidth="2.5" />
          <path d="M93 58v7M109 58v7" stroke={NAVY} strokeWidth="2.5" strokeLinecap="round" />
          {[0, 1, 2].map((r) =>
            [0, 1, 2].map((c) => (
              <rect
                key={`${r}-${c}`}
                className={r === 1 && c === 1 ? "bot-cell" : undefined}
                x={90 + c * 8}
                y={74 + r * 6}
                width="6"
                height="4"
                rx="1"
                fill={r === 1 && c === 1 ? "#f5a64b" : "#d6e0ee"}
              />
            )),
          )}
        </g>
      );
    case "assistant":
      return (
        <g>
          <path d="M84 30h30a6 6 0 0 1 6 6v14a6 6 0 0 1-6 6H96l-8 7v-7h-4a6 6 0 0 1-6-6V36a6 6 0 0 1 6-6z" fill="#fff" stroke={LINE} strokeWidth="2.5" strokeLinejoin="round" />
          <circle className="bot-dot" cx="91" cy="43" r="3" fill="#2f7be0" />
          <circle className="bot-dot bot-dot-2" cx="99" cy="43" r="3" fill="#2f7be0" />
          <circle className="bot-dot bot-dot-3" cx="107" cy="43" r="3" fill="#2f7be0" />
        </g>
      );
    case "reporter":
      return (
        <g>
          <rect x="86" y="62" width="30" height="32" rx="4" fill="#fff" stroke={LINE} strokeWidth="2.5" />
          <rect className="bot-bar" x="91" y="78" width="5" height="11" rx="1" fill="#2f7be0" />
          <rect className="bot-bar bot-bar-2" x="99" y="72" width="5" height="17" rx="1" fill="#f5a64b" />
          <rect className="bot-bar bot-bar-3" x="107" y="68" width="5" height="21" rx="1" fill="#34c38f" />
        </g>
      );
  }
}

// ---------------------------------------------------------------------------
// Eyes that follow the pointer: one shared pointer subscription for every bot on the page.
// All bounding boxes are read first, then all eye offsets written, so there is no layout thrash.
// ---------------------------------------------------------------------------

interface EyeWatcher {
  svg: SVGSVGElement;
  look: SVGGElement;
}

const eyeWatchers = new Set<EyeWatcher>();
let stopWatchingPointer: (() => void) | null = null;

function lookAt(px: number, py: number) {
  const list = Array.from(eyeWatchers);
  const rects = list.map((w) => w.svg.getBoundingClientRect());
  list.forEach((w, i) => {
    const r = rects[i];
    if (r.bottom < 0 || r.top > window.innerHeight) return;
    const dx = px - (r.left + r.width * 0.48);
    const dy = py - (r.top + r.height * 0.42);
    const dist = Math.hypot(dx, dy) || 1;
    const reach = Math.min(1, dist / 260);
    // CSS px on an SVG element are user units: the eyes stay inside the face screen.
    w.look.style.transform = `translate(${((dx / dist) * 3.2 * reach).toFixed(2)}px, ${((dy / dist) * 2.4 * reach).toFixed(2)}px)`;
  });
}

function watchPointer(watcher: EyeWatcher): () => void {
  eyeWatchers.add(watcher);
  if (!stopWatchingPointer) stopWatchingPointer = subscribePointer(lookAt);
  return () => {
    eyeWatchers.delete(watcher);
    if (eyeWatchers.size === 0 && stopWatchingPointer) {
      stopWatchingPointer();
      stopWatchingPointer = null;
    }
  };
}

export function AgentBot({ role, size = 96, delay = 0 }: { role: AgentRole; size?: number; delay?: number }) {
  const style = { animationDelay: `${delay}ms` };
  const svgRef = useRef<SVGSVGElement | null>(null);
  const lookRef = useRef<SVGGElement | null>(null);

  useEffect(() => {
    const svg = svgRef.current;
    const look = lookRef.current;
    if (!svg || !look || !canAnimate() || !hasFinePointer()) return;
    return watchPointer({ svg, look });
  }, []);

  return (
    <svg
      ref={svgRef}
      aria-hidden="true"
      viewBox="0 0 124 112"
      width={size}
      height={(size * 112) / 124}
      className="agent-bot overflow-visible"
    >
      <g className="bot-bob" style={style}>
        <path d="M60 14v12" stroke={NAVY} strokeWidth="3" strokeLinecap="round" />
        <circle className="bot-antenna" cx="60" cy="11" r="4.5" fill="#f5a64b" />
        <rect x="30" y="26" width="60" height="44" rx="14" fill="#fff" stroke={NAVY} strokeWidth="3" />
        <rect x="38" y="35" width="44" height="27" rx="9" fill={SCREEN} />
        <g ref={lookRef} className="bot-look">
          <g className="bot-eyes" style={style}>
            <rect x="47" y="44" width="8" height="9" rx="4" fill={EYE} />
            <rect x="65" y="44" width="8" height="9" rx="4" fill={EYE} />
          </g>
        </g>
        <path d="M54 57q6 3.5 12 0" fill="none" stroke={EYE} strokeWidth="2" strokeLinecap="round" />
        <rect x="38" y="72" width="44" height="30" rx="11" fill="#fff" stroke={NAVY} strokeWidth="3" />
        <circle className="bot-core" cx="60" cy="87" r="5.5" fill={CHEST[role]} />
        <Accessory role={role} />
      </g>
    </svg>
  );
}
