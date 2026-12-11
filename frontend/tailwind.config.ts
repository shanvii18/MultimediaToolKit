import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  darkMode: "class",
  theme: {
    extend: {
      // Brand: "Ocean + Mint" (D55). Blue for actions, mint for success/highlights;
      // amber stays for warnings and rose for errors.
      colors: {
        brand: {
          blue: "#3B82F6",
          "blue-deep": "#1D4ED8",
          mint: "#86EFAC",
          navy: "#0B1220",
        },
      },
      keyframes: {
        marquee: { from: { transform: "translateX(0)" }, to: { transform: "translateX(-50%)" } },
        aurora: {
          "0%, 100%": { transform: "translate(0, 0) scale(1)" },
          "33%": { transform: "translate(8%, -6%) scale(1.15)" },
          "66%": { transform: "translate(-6%, 5%) scale(0.95)" },
        },
        "word-in": {
          from: { opacity: "0", transform: "translateY(0.35em) rotate(-2deg)" },
          to: { opacity: "1", transform: "translateY(0) rotate(0)" },
        },
      },
      animation: {
        marquee: "marquee 40s linear infinite",
        aurora: "aurora 18s ease-in-out infinite",
        "aurora-slow": "aurora 26s ease-in-out infinite reverse",
        "word-in": "word-in 0.45s cubic-bezier(0.2, 0.8, 0.2, 1) both",
      },
      fontFamily: {
        sans: ["var(--font-sans)", '"Segoe UI"', "Roboto", "sans-serif"],
        display: ["var(--font-display)", "var(--font-sans)", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
