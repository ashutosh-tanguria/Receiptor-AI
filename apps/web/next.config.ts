import { resolve } from "node:path";
import type { NextConfig } from "next";

const apiOrigin = new URL(process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").origin;
const authOrigin = process.env.NEXT_PUBLIC_SUPABASE_URL ? new URL(process.env.NEXT_PUBLIC_SUPABASE_URL).origin : "";
const scripts = process.env.NODE_ENV === "development" ? "'self' 'unsafe-inline' 'unsafe-eval'" : "'self' 'unsafe-inline'";

const config: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  turbopack: { root: resolve(process.cwd()) },
  agentRules: false,
  experimental: { agentUpgrade: false },
  async headers() {
    return [{ source: "/:path*", headers: [
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "X-Frame-Options", value: "DENY" },
      { key: "Referrer-Policy", value: "no-referrer" },
      { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
      { key: "Content-Security-Policy", value: [
        "default-src 'self'", `script-src ${scripts}`, "style-src 'self' 'unsafe-inline'",
        "font-src 'self'", "img-src 'self' data: blob:", `connect-src 'self' ${apiOrigin} ${authOrigin}`,
        "object-src 'none'", "base-uri 'self'", "frame-ancestors 'none'", "form-action 'self'",
      ].join("; ") },
    ] }];
  },
};

export default config;
