/**
 * Presentation-only motion helpers shared by the landing page and the app shell.
 *
 * - One window listener per event type (pointer, scroll) fans out to all subscribers once per
 *   animation frame, so many effects cost a single handler.
 * - Every helper degrades to a no-op where the browser APIs are missing (jsdom in tests) and
 *   where the user asked for reduced motion. Nothing here touches application state.
 */

export function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

/** True when frame-driven animation is both possible and wanted. */
export function canAnimate(): boolean {
  return (
    typeof window !== "undefined" && typeof window.requestAnimationFrame === "function" && !prefersReducedMotion()
  );
}

/** True for a mouse or trackpad: hover-capable with a precise pointer. */
export function hasFinePointer(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(hover: hover) and (pointer: fine)").matches
  );
}

export function clamp(value: number, min = 0, max = 1): number {
  return Math.min(max, Math.max(min, value));
}

// ---------------------------------------------------------------------------
// Pointer
// ---------------------------------------------------------------------------

type PointerListener = (x: number, y: number) => void;

const pointerListeners = new Set<PointerListener>();
let pointerX = -9999;
let pointerY = -9999;
let pointerFrame = 0;

function onPointerMove(event: PointerEvent) {
  pointerX = event.clientX;
  pointerY = event.clientY;
  if (pointerFrame) return;
  pointerFrame = window.requestAnimationFrame(() => {
    pointerFrame = 0;
    pointerListeners.forEach((listener) => listener(pointerX, pointerY));
  });
}

/** Calls `listener` with viewport coordinates at most once per frame while the pointer moves. */
export function subscribePointer(listener: PointerListener): () => void {
  if (typeof window === "undefined" || typeof window.requestAnimationFrame !== "function") {
    return () => undefined;
  }
  if (pointerListeners.size === 0) {
    window.addEventListener("pointermove", onPointerMove, { passive: true });
  }
  pointerListeners.add(listener);
  return () => {
    pointerListeners.delete(listener);
    if (pointerListeners.size === 0) {
      window.removeEventListener("pointermove", onPointerMove);
    }
  };
}

// ---------------------------------------------------------------------------
// Scroll
// ---------------------------------------------------------------------------

type ScrollListener = () => void;

const scrollListeners = new Set<ScrollListener>();
let scrollFrame = 0;

function onScrollOrResize() {
  if (scrollFrame) return;
  scrollFrame = window.requestAnimationFrame(() => {
    scrollFrame = 0;
    scrollListeners.forEach((listener) => listener());
  });
}

/** Calls `listener` once now and then at most once per frame on scroll and resize. */
export function subscribeScroll(listener: ScrollListener): () => void {
  if (typeof window === "undefined" || typeof window.requestAnimationFrame !== "function") {
    return () => undefined;
  }
  if (scrollListeners.size === 0) {
    window.addEventListener("scroll", onScrollOrResize, { passive: true });
    window.addEventListener("resize", onScrollOrResize);
  }
  scrollListeners.add(listener);
  listener();
  return () => {
    scrollListeners.delete(listener);
    if (scrollListeners.size === 0) {
      window.removeEventListener("scroll", onScrollOrResize);
      window.removeEventListener("resize", onScrollOrResize);
    }
  };
}
