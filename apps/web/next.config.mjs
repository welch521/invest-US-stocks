/** @type {import('next').NextConfig} */
const nextConfig = {
  experimental: {
    typedRoutes: false
  },
  async rewrites() {
    const apiBase = process.env.INTERNAL_API_BASE || "http://127.0.0.1:8000";
    return [
      {
        source: "/auth/:path*",
        destination: `${apiBase}/auth/:path*`
      },
      {
        source: "/api/:path*",
        destination: `${apiBase}/api/:path*`
      },
      {
        source: "/health",
        destination: `${apiBase}/health`
      }
    ];
  }
};

export default nextConfig;
