import type { NextConfig } from "next";

const API = process.env.API_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  // same origin for the browser, so the session cookie stays first-party
  rewrites: async () => [{ source: "/api/:path*", destination: `${API}/api/:path*` }],
};

export default config;
