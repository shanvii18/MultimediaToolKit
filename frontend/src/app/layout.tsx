import type { Metadata } from "next";
import { Chakra_Petch, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import { AppShell } from "@/components/shell/AppShell";

// One angular face for UI text and headings, a monospace for data and labels (D57).
const uiFont = Chakra_Petch({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-sans",
  display: "swap",
});
const monoFont = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "700"],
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
