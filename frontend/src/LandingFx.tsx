import { CSSProperties, Fragment, ReactNode, useEffect, useRef, useState } from "react";
import { canAnimate, clamp, hasFinePointer, prefersReducedMotion, subscribePointer, subscribeScroll } from "./motion";

/**
 * Landing-page effect primitives (presentation only).
 * Each one keeps its content fully visible and static when IntersectionObserver or
 * requestAnimationFrame is missing (tests) or when the user prefers reduced motion.
 */

// ---------------------------------------------------------------------------
// In-view detection and reveal
// ---------------------------------------------------------------------------

/** Turns `inView` on once, the first time the element scrolls into view; `true` at once without IO. */
export function useInView<T extends Element>(threshold = 0.15) {
  const ref = useRef<T | null>(null);
  const supported = typeof IntersectionObserver !== "undefined";
  const [inView, setInView] = useState(!supported);
  useEffect(() => {
    const el = ref.current;
    if (!el || !supported) return;
    const io = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setInView(true);
          io.disconnect();
        }
      },
      { threshold, rootMargin: "0px 0px -8% 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [supported, threshold]);
  return { ref, inView, supported };
}

/**
 * Scroll reveal: the block rises and comes into focus once. Content is hidden only after JS
 * confirms IntersectionObserver support and motion is allowed, so it can never stay invisible.
 */
export function Reveal({
  children,
  delay = 0,
  className = "",
}: {
  children: ReactNode;
  delay?: number;
  className?: string;
}) {
  const { ref, inView, supported } = useInView<HTMLDivElement>();
  const armed = supported && !prefersReducedMotion();
  return (
    <div
      ref={ref}
      className={`${armed ? `reveal${inView ? " is-visible" : ""}` : ""} ${className}`}
      style={armed ? { transitionDelay: `${delay}ms` } : undefined}
    >
      {children}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Kinetic headings
// ---------------------------------------------------------------------------

interface SplitTextProps {
  text: string;
  as?: "h1" | "h2" | "h3";
  id?: string;
  className?: string;
  /** An exact run of words inside `text` that gets the highlighter underline after the words land. */
  highlight?: string;
  /** Play on mount (hero) instead of when scrolled into view. */
  onMount?: boolean;
  delay?: number;
}

/**
 * Heading whose words rise out of a mask one after another. The heading keeps its full text
 * (screen readers read it normally); words are plain inline spans separated by real spaces.
 */
export function SplitText({ text, as = "h2", id, className = "", highlight, onMount = false, delay = 0 }: SplitTextProps) {
  const { ref, inView, supported } = useInView<HTMLHeadingElement>(0.35);
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    if (!onMount || typeof window.requestAnimationFrame !== "function") return;
    const frame = window.requestAnimationFrame(() => setMounted(true));
    return () => window.cancelAnimationFrame(frame);
  }, [onMount]);

  const armed = supported && !prefersReducedMotion();
  const visible = onMount ? mounted : inView;
  const words = text.split(" ");

  let hlStart = -1;
  let hlEnd = -2;
  if (highlight) {
    const target = highlight.split(" ");
    for (let i = 0; i + target.length <= words.length; i += 1) {
      if (target.every((w, k) => words[i + k] === w)) {
        hlStart = i;
        hlEnd = i + target.length - 1;
        break;
      }
    }
  }

  const Tag = as;
  return (
    <Tag
      ref={ref}
      id={id}
      className={`${className}${armed ? " split" : ""}${armed && visible ? " is-visible" : ""}`}
    >
      {words.map((word, i) => (
        <Fragment key={`${word}-${i}`}>
          <span className="split-word">
            <span
              className={`split-inner${i >= hlStart && i <= hlEnd ? " split-hl" : ""}`}
              style={{ "--i": i, "--d": `${delay}ms` } as CSSProperties}
            >
              {word}
            </span>
          </span>
          {i < words.length - 1 ? " " : null}
        </Fragment>
      ))}
    </Tag>
  );
}

// ---------------------------------------------------------------------------
// Small pieces
// ---------------------------------------------------------------------------

export function ArrowIcon() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className="h-4 w-4 transition-transform duration-150 group-hover:translate-x-0.5"
    >
      <path d="M5 12h14M13 6l6 6-6 6" />
    </svg>
  );
}

/** Thin reading-progress bar pinned to the top of the viewport. */
export function ScrollProgress() {
  const ref = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    return subscribeScroll(() => {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      el.style.transform = `scaleX(${max > 0 ? clamp(window.scrollY / max) : 0})`;
    });
  }, []);
  return <div ref={ref} aria-hidden="true" className="scroll-progress" />;
}

/**
 * A ring that trails the native cursor (which stays visible) and grows over anything
 * clickable. Mouse/trackpad only; nothing on touch or with reduced motion.
 */
export function CursorFollower() {
  const ref = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || !canAnimate() || !hasFinePointer()) return;

    let targetX = 0;
    let targetY = 0;
    let x = 0;
    let y = 0;
    let frame = 0;
    let shown = false;

    const tick = () => {
      x += (targetX - x) * 0.22;
      y += (targetY - y) * 0.22;
      el.style.transform = `translate3d(${x}px, ${y}px, 0)`;
      frame = Math.abs(targetX - x) + Math.abs(targetY - y) > 0.2 ? window.requestAnimationFrame(tick) : 0;
    };
    const unsubscribe = subscribePointer((px, py) => {
      targetX = px;
      targetY = py;
      if (!shown) {
        shown = true;
        x = px;
        y = py;
        el.classList.add("is-on");
      }
      if (!frame) frame = window.requestAnimationFrame(tick);
    });
    const onOver = (event: PointerEvent) => {
      const target = event.target instanceof Element ? event.target : null;
      el.classList.toggle(
        "is-hover",
        Boolean(target?.closest("a, button, select, input, textarea, summary, [role='button']")),
      );
    };
    const onLeave = () => {
      shown = false;
      el.classList.remove("is-on");
    };
    window.addEventListener("pointerover", onOver, { passive: true });
    document.documentElement.addEventListener("pointerleave", onLeave);
    return () => {
      unsubscribe();
      window.cancelAnimationFrame(frame);
      window.removeEventListener("pointerover", onOver);
      document.documentElement.removeEventListener("pointerleave", onLeave);
    };
  }, []);
  return (
    <div ref={ref} aria-hidden="true" className="cursor-ring">
      <span />
    </div>
  );
}

/** Pulls its child a few pixels toward a nearby pointer, then springs back. */
export function Magnetic({ children, max = 10 }: { children: ReactNode; max?: number }) {
  const ref = useRef<HTMLSpanElement | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || !canAnimate() || !hasFinePointer()) return;
    let pulled = false;
    const unsubscribe = subscribePointer((px, py) => {
      const r = el.getBoundingClientRect();
      const dx = px - (r.left + r.width / 2);
      const dy = py - (r.top + r.height / 2);
      if (Math.abs(dx) < r.width / 2 + 40 && Math.abs(dy) < r.height / 2 + 40) {
        pulled = true;
        el.style.transform = `translate3d(${clamp(dx * 0.22, -max, max)}px, ${clamp(dy * 0.3, -max, max)}px, 0)`;
      } else if (pulled) {
        pulled = false;
        el.style.transform = "";
      }
    });
    return () => {
      unsubscribe();
      el.style.transform = "";
    };
  }, [max]);
  return (
    <span ref={ref} className="magnetic">
      {children}
    </span>
  );
}

/**
 * Pointer spotlight for a group of `.spot` cards: each card receives --mx/--my relative to
 * itself, so the glow (and border light) follows the cursor across neighbouring cards.
 */
export function useSpotlight<T extends HTMLElement>() {
  const ref = useRef<T | null>(null);
  useEffect(() => {
    const root = ref.current;
    if (!root || !hasFinePointer() || typeof window.requestAnimationFrame !== "function") return;
    let frame = 0;
    let px = 0;
    let py = 0;
    const apply = () => {
      frame = 0;
      const cards = Array.from(root.querySelectorAll<HTMLElement>(".spot"));
      const rects = cards.map((card) => card.getBoundingClientRect());
      cards.forEach((card, i) => {
        card.style.setProperty("--mx", `${px - rects[i].left}px`);
        card.style.setProperty("--my", `${py - rects[i].top}px`);
      });
    };
    const onMove = (event: PointerEvent) => {
      px = event.clientX;
      py = event.clientY;
      if (!frame) frame = window.requestAnimationFrame(apply);
    };
    root.addEventListener("pointermove", onMove);
    return () => {
      root.removeEventListener("pointermove", onMove);
      window.cancelAnimationFrame(frame);
    };
  }, []);
  return ref;
}

/**
 * Publishes the pointer position over an element as CSS variables: --mx/--my in pixels and
 * --px/--py from 0 to 1. Used by the hero spotlight and its parallax layers.
 */
export function usePointerVars<T extends HTMLElement>() {
  const ref = useRef<T | null>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || !canAnimate() || !hasFinePointer()) return;
    return subscribePointer((px, py) => {
      const r = el.getBoundingClientRect();
      if (py < r.top || py > r.bottom) return;
      el.style.setProperty("--mx", `${px - r.left}px`);
      el.style.setProperty("--my", `${py - r.top}px`);
      el.style.setProperty("--px", clamp((px - r.left) / r.width).toFixed(3));
      el.style.setProperty("--py", clamp((py - r.top) / r.height).toFixed(3));
    });
  }, []);
  return ref;
}

/** Infinite ticker. The second copy makes the loop seamless; the whole strip is decorative. */
export function Marquee({ items, reverse = false, seconds = 48 }: { items: string[]; reverse?: boolean; seconds?: number }) {
  const row = (copy: number) => (
    <ul className="marquee-row" key={copy}>
      {items.map((item) => (
        <li key={item}>
          <span>{item}</span>
          <span aria-hidden="true" className="marquee-sep" />
        </li>
      ))}
    </ul>
  );
  return (
    <div
      aria-hidden="true"
      className={`marquee${reverse ? " marquee-reverse" : ""}`}
      style={{ "--marquee-duration": `${seconds}s` } as CSSProperties}
    >
      <div className="marquee-track">
        {row(0)}
        {row(1)}
      </div>
    </div>
  );
}

/**
 * Types, holds, erases and cycles through status lines while on screen. Static first line
 * without IntersectionObserver or with reduced motion.
 */
export function TypewriterStatus({ lines }: { lines: string[] }) {
  const ref = useRef<HTMLSpanElement | null>(null);
  const [text, setText] = useState(lines[0] ?? "");

  useEffect(() => {
    const el = ref.current;
    if (!el || lines.length < 2 || !canAnimate() || typeof IntersectionObserver === "undefined") return;

    const chars = lines.map((line) => Array.from(line));
    let lineIdx = 0;
    let charIdx = chars[0].length;
    let mode: "hold" | "erase" | "type" = "hold";
    let timer: number | undefined;
    let onScreen = false;

    const step = () => {
      timer = undefined;
      if (!onScreen) return;
      if (mode === "hold") {
        mode = "erase";
        timer = window.setTimeout(step, 1900);
        return;
      }
      if (mode === "erase") {
        charIdx -= 1;
        setText(chars[lineIdx].slice(0, Math.max(0, charIdx)).join(""));
        if (charIdx <= 0) {
          mode = "type";
          lineIdx = (lineIdx + 1) % chars.length;
          timer = window.setTimeout(step, 260);
        } else {
          timer = window.setTimeout(step, 16);
        }
        return;
      }
      charIdx += 1;
      setText(chars[lineIdx].slice(0, charIdx).join(""));
      if (charIdx >= chars[lineIdx].length) mode = "hold";
      timer = window.setTimeout(step, mode === "hold" ? 0 : 34);
    };

    const io = new IntersectionObserver(([entry]) => {
      onScreen = entry.isIntersecting;
      if (onScreen && timer === undefined) timer = window.setTimeout(step, 600);
      if (!onScreen && timer !== undefined) {
        window.clearTimeout(timer);
        timer = undefined;
      }
    });
    io.observe(el);
    return () => {
      io.disconnect();
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [lines]);

  return (
    <span ref={ref} className="typewriter">
      {text}
      <span aria-hidden="true" className="type-caret" />
    </span>
  );
}
