import type { NextConfig } from "next";

// Static export: the Python shell serves ./out over its private nova:// scheme.
const config: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  reactStrictMode: true,
};

export default config;
