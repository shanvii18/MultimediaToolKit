/**
 * The browser talks to the API through this app's own origin: /api/*, /health, /docs and /openapi.json
 * are proxied to API_PROXY_TARGET. Same origin means the httpOnly refresh cookie is a first-party
 * cookie (works with SameSite=Lax, no third-party-cookie blocking) and no CORS preflight is needed.
 *
 * API_PROXY_TARGET   where the API runs, as seen from the Next.js server (Docker: http://backend:8000).
 *                    Defaults to NEXT_PUBLIC_API_URL, then http://localhost:8000.
 * NEXT_PUBLIC_API_URL optional public API URL; when set, large uploads and downloads go to it directly.
 *
 * @type {import('next').NextConfig}
 */
const apiTarget = (process.env.API_PROXY_TARGET || process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(
  /\/$/,
  "",
);

const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  async redirects() {
    // The old "Modules" catalogue was replaced by the Convert pages.
    return [
      { source: "/modules", destination: "/convert", permanent: true },
      { source: "/modules/:path*", destination: "/convert", permanent: true },
    ];
  },
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${apiTarget}/api/:path*` },
      { source: "/health", destination: `${apiTarget}/health` },
      { source: "/docs", destination: `${apiTarget}/docs` },
      { source: "/openapi.json", destination: `${apiTarget}/openapi.json` },
    ];
  },
};

export default nextConfig;
