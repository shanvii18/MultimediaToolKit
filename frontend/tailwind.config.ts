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
      fontFamily: {
        sans: ["var(--font-sans)", '"Segoe UI"', "Roboto", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
