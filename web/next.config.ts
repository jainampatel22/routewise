import type { NextConfig } from "next";

// The browser only calls /api/* on this origin. Next forwards it to the gateway, so there is no CORS.
// API_URL wins; on Vercel the default is the routewise-api project.
const apiUrl = (
  process.env.API_URL ||
  (process.env.VERCEL ? "https://routewise-api-hazel.vercel.app" : `http://127.0.0.1:${process.env.API_PORT || "8401"}`)
).replace(/\/$/, "");

const nextConfig: NextConfig = {
  // The Docker image uses the standalone server; Vercel does not.
  ...(process.env.VERCEL ? {} : { output: "standalone" as const }),
  devIndicators: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
};

export default nextConfig;
