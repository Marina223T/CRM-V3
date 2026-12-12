/** @type {import('next').NextConfig} */
const nextConfig = {
  typescript: {
    ignoreBuildErrors: true,
  },
  images: {
    unoptimized: true,
  },
  // Exclude everything from output file tracing to prevent the build from
  // hanging indefinitely during the "Collecting build traces" step on Windows.
  outputFileTracingExcludes: {
    '*': ['**/*'],
  },
}

export default nextConfig
