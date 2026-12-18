/** @type {import('next').NextConfig} */
const nextConfig = {
  ...(process.env.NEXT_DIST_DIR ? { distDir: process.env.NEXT_DIST_DIR } : {}),
  images: {
    unoptimized: true,
  },
  // Exclude everything from output file tracing to prevent the build from
  // hanging indefinitely during the "Collecting build traces" step on Windows.
  outputFileTracingExcludes: {
    '*': ['**/*'],
  },
  async rewrites() {
    const backendOrigin = process.env.BACKEND_ORIGIN?.replace(/\/+$/, '')
    if (!backendOrigin) return []
    return [
      {
        source: '/api/:path*',
        destination: `${backendOrigin}/api/:path*`,
      },
    ]
  },
}

export default nextConfig
