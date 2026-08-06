import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

/** @type {import('next').NextConfig} */
const nextConfig = {
  allowedDevOrigins: ["127.0.0.1"],
  distDir: process.env.NEXT_DIST_DIR || ".next",
  experimental: {
    // /_backend proxies to the FastAPI dev server on :8000. Reddit-backed
    // work (e.g. subreddit discovery) can legitimately take tens of seconds
    // while upstream rate-limit windows unwind. Raise the proxy timeout well
    // above Next's default so the dev proxy doesn't drop the connection
    // ("socket hang up") mid-request and surface as an intermittent 500.
    proxyTimeout: 120_000,
  },
  async rewrites() {
    const backendUrl = process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000";
    return [
      {
        source: "/_backend/:path*",
        destination: `${backendUrl}/:path*`,
      },
    ];
  },
  turbopack: {
    root: __dirname,
  },
};

export default nextConfig;
