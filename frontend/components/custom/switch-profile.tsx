'use client';

import type { ReactNode } from 'react';
import { UsersRound } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { Button } from '@/components/ui/button';
import { useHouseholdProfiles } from '@/lib/custom/use-household-profiles';

/**
 * On a shared household tablet signing out is how people switch, so the button says so. Without
 * household profiles the header's own sign-out button, given as children, stays.
 */
export function SwitchProfile({
  onSwitch,
  children,
}: {
  onSwitch: () => void;
  children: ReactNode;
}) {
  const household = useHouseholdProfiles();
  const t = useTranslations('custom');
  if (!household.data?.length) return <>{children}</>;
  return (
    <Button variant="outline" onClick={onSwitch} aria-label={t('household.switchProfile')}>
      <UsersRound className="h-5 w-5" />
      <span className="ml-2 hidden sm:inline">{t('household.switchProfile')}</span>
    </Button>
  );
}
