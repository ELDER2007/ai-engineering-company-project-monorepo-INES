// Next.js config for the backoffice.
//
// In development the API calls are same-origin and Next forwards them to the local API (no CORS, and in
// Codespaces only the backoffice port needs forwarding), like the Vite proxy used to. /api and /auth have no
// pages here, so they always go to the API. /users (sign-up) and /profiles (my profile) are forwarded only
// for API calls: a browser page load (Accept: text/html) is left to the app. /suppliers is also an API route,
// but the app calls it as /api/suppliers so it never clashes with the /suppliers page.
// API_PROXY_TARGET changes where they go; with NEXT_PUBLIC_API_BASE_URL set, the app calls the API directly.
const API = process.env.API_PROXY_TARGET ?? "http://localhost:8000";
// Where the inventory API (/inventory/*) lives, from .env.local. Next loads it into process.env before this file
// runs. The browser still calls the same origin (/api/inventory/*, below), so there is no CORS to configure.
const INVENTORY_API = (process.env.NEXT_PUBLIC_INVENTORY_API_URL || API).replace(/\/+$/, "");
const notAPage = [{ type: "header", key: "accept", value: ".*text/html.*" }];

// `next dev` only serves its dev assets (JS chunks, live reload) to localhost. In a GitHub Codespace the browser
// comes through the forwarded URL (<codespace>-5174.app.github.dev), which it would answer with 403, leaving the
// pages without JavaScript. Allow exactly this codespace's forwarded hostname; nothing changes elsewhere.
const { CODESPACE_NAME, GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN } = process.env;
// DEV_ALLOWED_ORIGINS (comma-separated hostnames or IPs) does the same for a server reached by IP or domain,
// e.g. a Docker stack running `next dev` on a VPS.
const allowedDevOrigins = [
  ...(CODESPACE_NAME && GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN
    ? [`${CODESPACE_NAME}-5174.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN}`]
    : []),
  ...(process.env.DEV_ALLOWED_ORIGINS ?? "")
    .split(",")
    .map((host) => host.trim())
    .filter(Boolean),
];

/** @type {import('next').NextConfig} */
const nextConfig = {
  // packages/shared ships TypeScript source (no build step), so Next compiles it with the app.
  transpilePackages: ["@repo/shared-types"],
  allowedDevOrigins,
  async rewrites() {
    return [
      // Before the generic /api rule: the inventory routes are /inventory/* on the API, not /api/inventory/*.
      // The prefix keeps them apart from the /inventory/* pages of the app (/inventory/orders is both).
      { source: "/api/inventory/:path*", destination: `${INVENTORY_API}/inventory/:path*` },
      // The business dashboard (the /reporting page of the app) reads /reporting/* on the API through the same kind of prefix.
      { source: "/api/reporting/:path*", destination: `${API}/reporting/:path*` },
      // The RFP tickets (the /rfp pages of the app) are /rfp/* on the API: same kind of prefix.
      { source: "/api/rfp/:path*", destination: `${API}/rfp/:path*` },
      // The assistant of the sales team (the /knowledge page of the app) asks POST /knowledge/query on the API through the same kind of prefix.
      { source: "/api/knowledge/:path*", destination: `${API}/knowledge/:path*` },
      { source: "/api/:path*", destination: `${API}/api/:path*` },
      { source: "/auth/:path*", destination: `${API}/auth/:path*` },
      { source: "/users", destination: `${API}/users`, missing: notAPage },
      { source: "/users/:path*", destination: `${API}/users/:path*`, missing: notAPage },
      { source: "/profiles/:path*", destination: `${API}/profiles/:path*`, missing: notAPage },
      // Telemetry batches (NEXT_PUBLIC_TELEMETRY_ENDPOINT=/telemetry/events): same origin as the app, so there is no CORS to configure and it
      // also works in a Codespace opened in the browser, where "localhost:8000" would be the visitor's own machine. No page lives here.
      { source: "/telemetry/:path*", destination: `${API}/telemetry/:path*` },
    ];
  },
};

export default nextConfig;
