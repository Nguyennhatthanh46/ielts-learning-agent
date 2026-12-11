import { useEffect, useRef } from "react";
import { hasFinePointer, subscribePointer } from "./motion";

/**
 * Generated hero "video": a canvas scene of the learning process.
 * - IELTS vocabulary drifts upward like notes being reviewed.
 * - Some phrases rise as a common learner error (coral, struck through) and turn into the
 *   corrected form (cyan) halfway up: the product's core loop, mistake -> feedback -> fix.
 * - A speech waveform runs along the bottom for Listening and Speaking.
 * Decorative only (aria-hidden). Pauses offscreen and in hidden tabs; draws one still frame
 * under prefers-reduced-motion; does nothing where IntersectionObserver is unavailable (tests).
 */

const WORDS = [
  "coherence", "paraphrase", "however", "Task 2", "Part 3", "cohesive devices", "band 7.0",
  "lexical resource", "on the other hand", "significantly", "Cue Card", "overall trend",
  "in contrast", "fluency", "pronunciation", "skimming", "scanning", "True / False / Not Given",
  "collocation", "complex sentences", "Task Response", "furthermore", "a steady increase",
];

const CORRECTIONS: Array<[string, string]> = [
  ["informations", "information"],
  ["less people", "fewer people"],
  ["the cost are", "the cost is"],
  ["discuss about", "discuss"],
  ["more better", "much better"],
  ["an university", "a university"],
];

const CYAN = "120, 172, 255";
const WHITE = "236, 244, 250";
const ORANGE = "245, 166, 75";
const CORAL = "239, 116, 82";

interface Particle {
  x: number;
  y: number;
  speed: number;
  sway: number;
  phase: number;
  size: number;
  weight: number;
  text: string;
  fixed?: string;
  color: string;
}

function makeParticle(w: number, h: number, initial: boolean): Particle {
  const isCorrection = Math.random() < 0.12;
  const pair = CORRECTIONS[Math.floor(Math.random() * CORRECTIONS.length)];
  const size = isCorrection ? 15 + Math.random() * 4 : 12 + Math.random() * 9;
  // On wide screens corrections rise through the gutter between the copy and the product card,
  // so they never sit on top of the headline or the buttons.
  const x = isCorrection && w >= 1024 ? w * (0.42 + Math.random() * 0.07) : Math.random() * w;
  return {
    x,
    y: initial ? Math.random() * h : h + 20 + Math.random() * 60,
    speed: 0.12 + Math.random() * 0.22,
    sway: 6 + Math.random() * 14,
    phase: Math.random() * Math.PI * 2,
    size,
    weight: isCorrection ? 600 : Math.random() < 0.3 ? 600 : 400,
    text: isCorrection ? pair[0] : WORDS[Math.floor(Math.random() * WORDS.length)],
    fixed: isCorrection ? pair[1] : undefined,
    color: isCorrection ? CORAL : Math.random() < 0.18 ? ORANGE : Math.random() < 0.5 ? CYAN : WHITE,
  };
}

export function LandingHeroScene({ className = "" }: { className?: string }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || typeof IntersectionObserver === "undefined") return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const reduced =
      typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let width = 0;
    let height = 0;
    let particles: Particle[] = [];
    let frame = 0;
    let rafId: number | null = null;
    let onScreen = true;
    // Pointer in canvas coordinates: nearby words drift aside, so the scene answers the cursor.
    let pointerX = -9999;
    let pointerY = -9999;

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = canvas.clientWidth;
      height = canvas.clientHeight;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const count = Math.round(Math.min(34, Math.max(12, (width * height) / 34000)));
      particles = Array.from({ length: count }, () => makeParticle(width, height, true));
    };

    const drawWave = (t: number) => {
      const base = height - 46;
      const layers: Array<[string, number, number, number]> = [
        [CYAN, 0.5, 18, 0.012],
        [ORANGE, 0.32, 11, 0.019],
        [WHITE, 0.18, 7, 0.027],
      ];
      for (const [rgb, alpha, amp, freq] of layers) {
        ctx.beginPath();
        for (let x = 0; x <= width; x += 6) {
          // Amplitude envelope makes the line read as speech, not a plain sine.
          const envelope = 0.35 + 0.65 * Math.abs(Math.sin(x * 0.004 + t * 0.6));
          const y = base + Math.sin(x * freq + t * 2.2) * amp * envelope;
          if (x === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.strokeStyle = `rgba(${rgb}, ${alpha})`;
        ctx.lineWidth = 2;
        ctx.stroke();
      }
    };

    const draw = () => {
      const t = frame / 60;
      ctx.clearRect(0, 0, width, height);
      ctx.textBaseline = "middle";

      for (const p of particles) {
        const progress = 1 - p.y / height; // 0 at bottom, 1 at top
        const fade = Math.min(1, progress * 4) * Math.min(1, (1 - progress) * 3);
        let x = p.x + Math.sin(t * 0.5 + p.phase) * p.sway;
        const pdx = x - pointerX;
        const pdy = p.y - pointerY;
        const pdist = Math.hypot(pdx, pdy);
        if (pdist < 140 && pdist > 0.01) x += (pdx / pdist) * (1 - pdist / 140) * 36;
        const corrected = p.fixed !== undefined && progress > 0.5;
        const label = corrected ? (p.fixed as string) : p.text;
        const rgb = p.fixed !== undefined ? (corrected ? CYAN : CORAL) : p.color;
        const alpha = (p.fixed !== undefined ? 0.72 : 0.3) * Math.max(0, fade);

        ctx.font = `${p.weight} ${p.size}px Inter, system-ui, sans-serif`;
        ctx.fillStyle = `rgba(${rgb}, ${alpha})`;
        ctx.fillText(label, x, p.y);

        if (p.fixed !== undefined && !corrected) {
          const w = ctx.measureText(label).width;
          ctx.fillRect(x, p.y, w, 1.5);
        }
        if (p.fixed !== undefined && corrected && progress < 0.58) {
          // Brief confirmation tick right after the fix.
          const w = ctx.measureText(label).width;
          ctx.strokeStyle = `rgba(${CYAN}, ${alpha})`;
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.moveTo(x + w + 8, p.y);
          ctx.lineTo(x + w + 12, p.y + 4);
          ctx.lineTo(x + w + 19, p.y - 5);
          ctx.stroke();
        }

        if (!reduced) {
          p.y -= p.speed;
          if (p.y < -30) Object.assign(p, makeParticle(width, height, false));
        }
      }
      drawWave(reduced ? 0 : t);
    };

    const loop = () => {
      frame += 1;
      draw();
      rafId = window.requestAnimationFrame(loop);
    };
    const start = () => {
      if (reduced || rafId !== null || !onScreen || document.hidden) return;
      rafId = window.requestAnimationFrame(loop);
    };
    const stop = () => {
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      rafId = null;
    };

    resize();
    draw();
    start();

    const io = new IntersectionObserver(([entry]) => {
      onScreen = entry.isIntersecting;
      if (onScreen) start();
      else stop();
    });
    io.observe(canvas);

    const stopPointer = hasFinePointer()
      ? subscribePointer((px, py) => {
          const r = canvas.getBoundingClientRect();
          pointerX = px - r.left;
          pointerY = py - r.top;
        })
      : () => undefined;

    const onVisibility = () => (document.hidden ? stop() : start());
    document.addEventListener("visibilitychange", onVisibility);

    let resizeTimer: number | undefined;
    const onResize = () => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(() => {
        resize();
        draw();
      }, 150);
    };
    window.addEventListener("resize", onResize);

    return () => {
      stopPointer();
      stop();
      io.disconnect();
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("resize", onResize);
      window.clearTimeout(resizeTimer);
    };
  }, []);

  return <canvas ref={canvasRef} aria-hidden="true" className={className} />;
}
