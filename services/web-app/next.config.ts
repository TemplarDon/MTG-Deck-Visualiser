import type { NextConfig } from "next";

// The browser only ever talks to this Next.js app. Requests to /api/* are proxied to the Go api service.
// Rewrites are fixed at build time: Docker builds with API_URL=http://hub-api-server:8000; local dev defaults to 127.0.0.1:8000
// (the real api, or the mock server from `pnpm mock`).
const apiUrl = process.env.API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  // Playwright and local tools open the dev server on 127.0.0.1; Next 16 blocks that origin in dev unless listed.
  allowedDevOrigins: ["127.0.0.1"],
  images: {
    remotePatterns: [{ protocol: "https", hostname: "cards.scryfall.io" }],
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
};

export default nextConfig;
