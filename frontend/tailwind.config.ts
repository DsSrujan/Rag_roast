import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "#F7F5F0",
        surface: "#FFFFFF",
        "surface-muted": "#EFECE4",
        ink: "#161513",
        "ink-muted": "#5E5B55",
        hairline: "#DDD7CA",
        rust: {
          DEFAULT: "#C8432B",
          hover: "#AD3721",
          soft: "#F9EAE6",
        },
        pine: {
          DEFAULT: "#1E5B4C",
          soft: "#E7F1EE",
        },
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', "system-ui", "-apple-system", "sans-serif"],
        serif: ['"Newsreader"', "Georgia", "serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
    },
  },
  plugins: [],
} satisfies Config;
