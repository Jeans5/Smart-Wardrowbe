import type { Metadata, Viewport } from 'next';

export const APP_NAME = 'Kleerkast';
export const APP_COLOR = '#3A0F27';

/** Spread over the core's metadata in app/layout.tsx. */
export const customMetadata: Metadata = {
  title: APP_NAME,
  applicationName: APP_NAME,
  // Added to an iPad or iPhone home screen, the app opens full screen under this name.
  appleWebApp: { capable: true, title: APP_NAME, statusBarStyle: 'default' },
  icons: {
    icon: [
      { url: '/custom/favicon.ico', sizes: 'any' },
      { url: '/custom/icon-16.png', sizes: '16x16', type: 'image/png' },
      { url: '/custom/icon-32.png', sizes: '32x32', type: 'image/png' },
      { url: '/custom/icon-192.png', sizes: '192x192', type: 'image/png' },
      { url: '/custom/icon-512.png', sizes: '512x512', type: 'image/png' },
    ],
    apple: [{ url: '/custom/apple-touch-icon.png', sizes: '180x180', type: 'image/png' }],
  },
};

export const customViewport: Viewport = { themeColor: APP_COLOR };
