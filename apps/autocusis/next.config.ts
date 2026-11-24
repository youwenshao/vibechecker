import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

const config: NextConfig = {
  distDir: process.env.AUTOCUSIS_E2E_BUILD === "1" ? ".next-e2e" : ".next",
  poweredByHeader: false,
  transpilePackages: [
    "@vibechecker/server-kit",
    "@vibechecker/cusis-catalog",
    "@vibechecker/cusis-solver",
    "@vibechecker/cusis-requirements",
  ],
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          {
            key: "Content-Security-Policy",
            value: "frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'",
          },
        ],
      },
    ];
  },
};
export default createNextIntlPlugin()(config);
