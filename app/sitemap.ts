import type { MetadataRoute } from 'next'

export default function sitemap(): MetadataRoute.Sitemap {
  return [
    {
      url: 'https://app.navigenpharma.org/',
      changeFrequency: 'weekly',
      priority: 1.0,
    },
  ]
}
