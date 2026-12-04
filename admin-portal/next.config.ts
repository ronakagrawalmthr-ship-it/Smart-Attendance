import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  allowedDevOrigins: [
    "*.trycloudflare.com",
    "*.ngrok-free.app",
    "*.ngrok.io",
    "10.244.36.38",
    "10.41.253.38",
    "10.*",
    "192.168.*",
    "172.*",
    "*.local",
    "*.ngrok-free.dev",
    "localhost",
    "127.0.0.1",
  ],
  async rewrites() {
    return [
      {
        source: '/api/:path*',
        destination: 'http://127.0.0.1:8000/api/:path*',
      },
    ];
  },
};

export default nextConfig;

