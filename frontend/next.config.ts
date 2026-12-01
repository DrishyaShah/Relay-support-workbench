import type { NextConfig } from "next";

const config: NextConfig = {
  // Cover four bounded provider attempts (context + answer, each with one retry).
  experimental: { proxyTimeout: 510000 },
  async rewrites() {
    const backend = process.env.RELAY_BACKEND_ORIGIN || "http://127.0.0.1:8000";
    return [
      {
        source: "/api/:path*",
        destination: new URL("/api/:path*", backend).href,
      },
    ];
  },
};
export default config;
