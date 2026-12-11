/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "var(--bg-paper)",
        surface: "var(--bg-surface)",
        subtle: "var(--bg-subtle)",
        ink: "var(--text-ink)",
        muted: "var(--text-muted)",
        line: "var(--border-line)",
        accent: "var(--accent-primary)",
        "accent-hover": "var(--accent-hover)",
        "accent-soft": "var(--accent-soft)",
        coral: "var(--brand-coral)",
        sun: "var(--brand-sun)",
        navy: "var(--brand-navy)",
      },
      fontFamily: {
        // Body text: Open Sans. Headings: Inter (see index.css @layer base).
        sans: ["'Open Sans'", "system-ui", "-apple-system", "sans-serif"],
        display: ["'Inter'", "system-ui", "-apple-system", "sans-serif"],
        mono: ["'JetBrains Mono'", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(15, 31, 51, 0.04), 0 6px 16px -8px rgba(15, 31, 51, 0.12)",
        lift: "0 2px 4px rgba(15, 31, 51, 0.06), 0 16px 36px -14px rgba(15, 31, 51, 0.28)",
      },
      // Motion only for continuity (overlays, panels) and feedback (new chat message).
      keyframes: {
        "fade-up": {
          "0%": { opacity: "0", transform: "translateY(6px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        "scale-in": {
          "0%": { opacity: "0", transform: "translateY(6px) scale(0.98)" },
          "100%": { opacity: "1", transform: "translateY(0) scale(1)" },
        },
        "slide-in-right": {
          "0%": { opacity: "0", transform: "translateX(24px)" },
          "100%": { opacity: "1", transform: "translateX(0)" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.2s cubic-bezier(0.16, 1, 0.3, 1) both",
        "scale-in": "scale-in 0.3s cubic-bezier(0.16, 1, 0.3, 1) both",
        "slide-in-right": "slide-in-right 0.35s cubic-bezier(0.16, 1, 0.3, 1) both",
      },
    },
  },
  plugins: [],
};
