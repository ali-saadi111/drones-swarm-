/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  // no AGENTS.md written into the tree by `next dev`
  agentRules: false,
  experimental: { agentUpgrade: false },
  // Fonts are self-hosted from @fontsource (bundled at build time); nothing is fetched from a CDN.
};

export default nextConfig;
