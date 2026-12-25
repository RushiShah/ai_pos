import type { NextConfig } from "next";

const API = process.env.API_URL ?? "http://127.0.0.1:8000";

// The API sets its own, stricter headers. Inline scripts are how Next starts a page, so scripts are limited to this site.
const SECURITY = [
  ["X-Content-Type-Options", "nosniff"],
  ["X-Frame-Options", "DENY"],
  ["Referrer-Policy", "strict-origin-when-cross-origin"],
  ["Permissions-Policy", "camera=(), microphone=(), geolocation=()"],
  ["Strict-Transport-Security", "max-age=31536000; includeSubDomains"],
  ["Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'" + (process.env.NODE_ENV === "production" ? "" : " 'unsafe-eval'")
    + "; style-src 'self' 'unsafe-inline'; "
    + "img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'"],
].map(([key, value]) => ({ key, value }));

const config: NextConfig = {
  headers: async () => [{ source: "/((?!api/).*)", headers: SECURITY }],
  // same origin for the browser, so the session cookie stays first-party
  rewrites: async () => [{ source: "/api/:path*", destination: `${API}/api/:path*` }],
};

export default config;
