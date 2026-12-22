import type { NextConfig } from "next";

// The browser only calls /api/* on this origin. Next forwards it to the gateway, so there is no CORS.
const apiUrl = (process.env.API_URL || `http://127.0.0.1:${process.env.API_PORT || "8401"}`).replace(/\/$/, "");

const nextConfig: NextConfig = {
  output: "standalone",
  devIndicators: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
};

export default nextConfig;
