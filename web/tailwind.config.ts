import type { Config } from "tailwindcss";

export default {
  darkMode: "class",
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: "var(--bg)",
        surface: "var(--surface)",
        "surface-2": "var(--surface-2)",
        "surface-3": "var(--surface-3)",
        border: "var(--border)",
        text: "var(--text)",
        muted: "var(--muted)",
        accent: "var(--accent)",
        "accent-soft": "var(--accent-soft)",
        "accent-ink": "var(--accent-ink)",
        hi: "var(--hi)",
        "hi-ink": "var(--hi-ink)",
        coral: "var(--coral)",
        "coral-ink": "var(--coral-ink)",
        lavender: "var(--lavender)",
        "lavender-ink": "var(--lavender-ink)",
        needs: "rgb(var(--needs-rgb) / <alpha-value>)",
        "needs-soft": "var(--needs-soft)",
        danger: "rgb(var(--danger-rgb) / <alpha-value>)",
        "danger-soft": "var(--danger-soft)",
        success: "rgb(var(--success-rgb) / <alpha-value>)",
        "success-soft": "var(--success-soft)",
        // These carry an alpha channel: the `/20` in `ring-danger/20` and the
        // `/60` in `bg-surface-2/60` are used throughout the app.
        bg: "rgb(var(--bg-rgb) / <alpha-value>)",
        border: "rgb(var(--border-rgb) / <alpha-value>)",
        text: "rgb(var(--text-rgb) / <alpha-value>)",
        muted: "rgb(var(--muted-rgb) / <alpha-value>)",
        accent: "rgb(var(--accent-rgb) / <alpha-value>)",
        hi: "rgb(var(--hi-rgb) / <alpha-value>)",
        coral: "rgb(var(--coral-rgb) / <alpha-value>)",
        "coral-ink": "rgb(var(--coral-ink-rgb) / <alpha-value>)",
        "surface-2": "rgb(var(--surface-2-rgb) / <alpha-value>)",
      },
      // Tailwind v3's ring palette does not inherit these names, so
      // `ring-danger` alone emitted nothing and `ring-1` fell back to the
      // default blue. Declared explicitly.
      ringColor: {
        danger: "rgb(var(--danger-rgb) / <alpha-value>)",
        success: "rgb(var(--success-rgb) / <alpha-value>)",
        needs: "rgb(var(--needs-rgb) / <alpha-value>)",
        coral: "rgb(var(--coral-rgb) / <alpha-value>)",
        accent: "rgb(var(--accent-rgb) / <alpha-value>)",
        hi: "rgb(var(--hi-rgb) / <alpha-value>)",
        text: "rgb(var(--text-rgb) / <alpha-value>)",
        "surface-2": "rgb(var(--surface-2-rgb) / <alpha-value>)",
      },
      borderRadius: {
        sm: "var(--radius-sm)",
        DEFAULT: "var(--radius)",
        md: "var(--radius-md)",
        lg: "var(--radius-lg)",
        sheet: "var(--radius-sheet)",
      },
      spacing: {
        1: "var(--space-1)",
        2: "var(--space-2)",
        3: "var(--space-3)",
        4: "var(--space-4)",
        6: "var(--space-6)",
        8: "var(--space-8)",
        12: "var(--space-12)",
        16: "var(--space-16)",
        24: "var(--space-24)",
      },
      fontFamily: {
        display: ["var(--font-bricolage)", "Arial Narrow", "Helvetica Neue", "Arial", "sans-serif"],
        serif: ["var(--font-instrument)", "Iowan Old Style", "Georgia", "serif"],
        mono: ["var(--font-geist-mono)", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      fontSize: {
        base: ["var(--step-body)", "1.55"],
        sm: ["var(--step-small)", "1.5"],
      },
      transitionTimingFunction: {
        out: "var(--ease-out)",
        "in-out": "var(--ease-in-out)",
        snap: "var(--ease-snap)",
      },
      transitionDuration: {
        1: "var(--dur-1)",
        2: "var(--dur-2)",
        3: "var(--dur-3)",
        4: "var(--dur-4)",
      },
      boxShadow: {
        float: "var(--shadow-float)",
        bar: "var(--shadow-bar)",
      },
    },
  },
  plugins: [],
} satisfies Config;
