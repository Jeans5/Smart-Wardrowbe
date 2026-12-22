import type { MetadataRoute } from 'next';
import { APP_COLOR, APP_NAME } from '@/lib/custom/branding';

// What a tablet or phone uses for the home-screen icon: name, icons, and opening without the
// browser's address bar. Served as /manifest.webmanifest, which the middleware leaves alone
// like every other path with an extension.
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: APP_NAME,
    short_name: APP_NAME,
    start_url: '/',
    scope: '/',
    display: 'standalone',
    background_color: APP_COLOR,
    theme_color: APP_COLOR,
    icons: [
      { src: '/custom/icon-192.png', sizes: '192x192', type: 'image/png', purpose: 'any' },
      { src: '/custom/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'any' },
      {
        src: '/custom/icon-maskable-512.png',
        sizes: '512x512',
        type: 'image/png',
        purpose: 'maskable',
      },
    ],
  };
}
