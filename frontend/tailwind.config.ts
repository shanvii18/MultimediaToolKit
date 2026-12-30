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
      // Brand: "Crimson Core" (D57). Crimson for actions and highlights on near-black;
      // emerald stays for success, amber for warnings, rose for errors.
      colors: {
        crimson: {
          50: "#FFF0F2",
          100: "#FFDDE2",
          200: "#FFBFC8",
          300: "#FF8A9A",
          400: "#FF4D63",
          500: "#FF1F3D",
          600: "#E0102D",
          700: "#B80A24",
          800: "#8F0A1F",
          900: "#5E0815",
          950: "#33040B",
        },
        // The app is written with Tailwind's slate greys, which are tinted blue. Re-map them to
        // neutral greys so every surface, border and muted text is a true black/grey.
        slate: {
          50: "#FAFAFA",
          100: "#F4F4F5",
          200: "#E4E4E7",
          300: "#D4D4D8",
          400: "#A1A1AA",
          500: "#71717A",
          600: "#52525B",
          700: "#2E2E33",
          800: "#1C1C1F",
          900: "#0E0E10",
          950: "#050505",
        },
      },
      keyframes: {
        marquee: { from: { transform: "translateX(0)" }, to: { transform: "translateX(-50%)" } },
      },
      animation: {
        marquee: "marquee 40s linear infinite",
      },
      // Sharp, machined corners everywhere (D57); pills and avatars keep rounded-full.
      borderRadius: {
        sm: "1px",
        DEFAULT: "2px",
        md: "2px",
        lg: "3px",
        xl: "3px",
        "2xl": "4px",
        "3xl": "6px",
      },
      fontFamily: {
        sans: ["var(--font-sans)", '"Segoe UI"', "Roboto", "sans-serif"],
        display: ["var(--font-display)", "Georgia", "serif"],
        mono: ["var(--font-mono)", "ui-monospace", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
