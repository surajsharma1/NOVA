import type { NextConfig } from "next";

// Static export: the Python shell serves ./out over its private nova:// scheme.
// NEXT_PUBLIC_WEB_EDITION=1 builds the public web demo (mock data, no Python) into ./out-web instead, so the desktop build is untouched.
const web = process.env.NEXT_PUBLIC_WEB_EDITION === "1";
const config: NextConfig = {
  output: "export",
  distDir: web ? "out-web" : ".next",
  trailingSlash: true,
  images: { unoptimized: true },
  reactStrictMode: true,
};

export default config;
