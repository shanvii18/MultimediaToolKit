import type { Metadata } from "next";
import localFont from "next/font/local";
import "./globals.css";
import { AppShell } from "@/components/shell/AppShell";

// One angular face for UI text and headings, a monospace for data and labels (D57).
// The font files ship with the app (latin subset, SIL OFL 1.1, see ./fonts), so the build never
// downloads from Google Fonts; that download failed intermittently in CI.
const uiFont = localFont({
  src: [
    { path: "./fonts/ChakraPetch-400.woff2", weight: "400", style: "normal" },
    { path: "./fonts/ChakraPetch-500.woff2", weight: "500", style: "normal" },
    { path: "./fonts/ChakraPetch-600.woff2", weight: "600", style: "normal" },
    { path: "./fonts/ChakraPetch-700.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-sans",
  display: "swap",
});
const monoFont = localFont({
  src: [
    { path: "./fonts/JetBrainsMono-400.woff2", weight: "400", style: "normal" },
    { path: "./fonts/JetBrainsMono-500.woff2", weight: "500", style: "normal" },
    { path: "./fonts/JetBrainsMono-700.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-mono",
  display: "swap",
});

const SITE_TITLE = "MultimediaToolKit: free online media converter";
const SITE_DESCRIPTION = "20 conversions between text, image, audio, video and animation. Try it free, no account needed.";
const PREVIEW_IMAGE = {
  url: "/og.png",
  width: 1200,
  height: 630,
  alt: "MultimediaToolKit: 20 conversions between text, image, audio, video and animation",
};

export const metadata: Metadata = {
  metadataBase: new URL("https://multimedia-tool-kit.vercel.app"),
  title: SITE_TITLE,
  description: SITE_DESCRIPTION,
  // Link previews on LinkedIn, X, WhatsApp and Slack (image source: scripts/og.html).
  openGraph: {
    type: "website",
    url: "/",
    siteName: "MultimediaToolKit",
    title: SITE_TITLE,
    description: SITE_DESCRIPTION,
    images: [PREVIEW_IMAGE],
  },
  twitter: {
    card: "summary_large_image",
    title: SITE_TITLE,
    description: SITE_DESCRIPTION,
    images: [PREVIEW_IMAGE.url],
  },
};

// Applies the saved theme before first paint (no flash of the wrong theme).
const themeScript = `(function(){try{var t=localStorage.getItem("mtk_theme");if(!t){t=window.matchMedia("(prefers-color-scheme: light)").matches?"light":"dark"}var c=document.documentElement.classList;c.remove("dark","light");c.add(t)}catch(e){}})();`;

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={`dark ${uiFont.variable} ${monoFont.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body className="font-sans">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
