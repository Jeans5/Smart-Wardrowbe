'use client';

import type { LucideIcon } from 'lucide-react';
import { useTranslations } from 'next-intl';

interface CustomPage {
  // Key under custom.nav in messages/<locale>/custom.json.
  label: string;
  // A page under app/dashboard/, e.g. /dashboard/wishlist.
  href: string;
  icon: LucideIcon;
}

// The one place where a page of our own gets its menu entry.
export const CUSTOM_PAGES: CustomPage[] = [];

/** Menu entries for our own pages, in the shape both sidebars list. */
export function useCustomNavigation(pages: CustomPage[] = CUSTOM_PAGES) {
  const t = useTranslations('custom');
  return pages.map(({ label, href, icon }) => ({ name: t(`nav.${label}`), href, icon }));
}
