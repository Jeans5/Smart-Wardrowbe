'use client';

import { Wand2, type LucideIcon, type LucideProps } from 'lucide-react';
import { useTranslations } from 'next-intl';

// Present only while product photos are on (see lib/custom/messages.ts), so the icon always
// agrees with the text next to it.
const PRODUCT_PHOTO_TEXT = 'productPhoto.common.bulkActions.removeBackground';

/** A wand while the background button makes a product photo, the core's own icon otherwise. */
export function BackgroundIcon({
  fallback: Fallback,
  ...props
}: LucideProps & { fallback: LucideIcon }) {
  const t = useTranslations('custom');
  return t.has(PRODUCT_PHOTO_TEXT) ? <Wand2 {...props} /> : <Fallback {...props} />;
}
