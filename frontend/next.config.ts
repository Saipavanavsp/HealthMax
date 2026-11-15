import type { NextConfig } from "next";

// Server-side address of the FastAPI backend. Rewrites are resolved at build
// time, so set this as a build arg/env when building the production image.
const backend = process.env.BACKEND_INTERNAL_URL ?? "http://localhost:8000";

// Content-Security-Policy (Phase 7). Next.js emits inline bootstrap scripts, so script-src needs 'unsafe-inline'
// (and 'unsafe-eval' only for the development server). Everything else is same-origin: API calls go through the
// /api/v1 rewrite, page images are blob: URLs, presigned downloads are top-level navigations (not fetches).
const dev = process.env.NODE_ENV !== "production";
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  `connect-src 'self'${dev ? " ws: wss:" : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: csp },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  cacheComponents: true,
  partialPrefetching: true,
  experimental: {
    // Rewrites to the API time out after 30 s by default; local LLM answers (first request loads the model
    // into GPU memory) can take longer. The API enforces its own LLM timeout (LLM_TIMEOUT_SECONDS).
    proxyTimeout: 180_000,
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // The browser only ever talks to this origin; /api/v1 is proxied to FastAPI.
  // This keeps the HttpOnly refresh cookie first-party and avoids CORS entirely.
  rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${backend}/api/v1/:path*` }];
  },
  headers() {
    return Promise.resolve([{ source: "/:path*", headers: securityHeaders }]);
  },
};

export default nextConfig;
