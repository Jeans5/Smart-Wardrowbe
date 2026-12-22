'use client';

import { useState, type ReactNode } from 'react';
import { signIn } from 'next-auth/react';
import { Loader2 } from 'lucide-react';
import { useTranslations } from 'next-intl';
import type { HouseholdProfile } from '@/lib/custom/household';
import { useHouseholdProfiles } from '@/lib/custom/use-household-profiles';

const PROFILE_COLORS = [
  'bg-rose-500',
  'bg-sky-500',
  'bg-amber-500',
  'bg-emerald-500',
  'bg-violet-500',
  'bg-teal-500',
] as const;

function profileInitial(name: string) {
  return Array.from(name.trim())[0]?.toUpperCase() ?? '';
}

/**
 * "Who is getting dressed?": one tap per household profile, in place of the sign-in form given
 * as children. Without profiles, or after "other account", the form shows as usual.
 */
export function HouseholdPicker({
  getCallbackUrl,
  children,
}: {
  getCallbackUrl: () => string;
  children: ReactNode;
}) {
  const household = useHouseholdProfiles();
  const [showForm, setShowForm] = useState(false);
  const [pendingEmail, setPendingEmail] = useState<string | null>(null);
  const t = useTranslations('custom');
  const profiles = household.data ?? [];

  if (household.isPending) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="h-12 bg-muted rounded-md" />
      </div>
    );
  }
  if (profiles.length === 0 || showForm) return <>{children}</>;

  const choose = async (profile: HouseholdProfile) => {
    setPendingEmail(profile.email);
    await signIn('dev-credentials', {
      email: profile.email,
      name: profile.name,
      callbackUrl: getCallbackUrl(),
    });
  };

  return (
    <div className="space-y-6">
      <h2 className="text-center text-xl font-semibold">{t('household.title')}</h2>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
        {profiles.map((profile, index) => (
          <button
            key={profile.email}
            type="button"
            onClick={() => choose(profile)}
            disabled={pendingEmail !== null}
            aria-label={t('household.signInAs', { name: profile.name })}
            className="flex flex-col items-center gap-3 rounded-xl border bg-card p-5 transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
          >
            <span
              aria-hidden="true"
              className={`flex h-20 w-20 items-center justify-center rounded-full text-3xl font-semibold text-white ${PROFILE_COLORS[index % PROFILE_COLORS.length]}`}
            >
              {pendingEmail === profile.email ? (
                <Loader2 className="h-8 w-8 animate-spin" />
              ) : (
                profileInitial(profile.name)
              )}
            </span>
            <span className="text-lg font-medium">{profile.name}</span>
          </button>
        ))}
      </div>
      <button
        type="button"
        onClick={() => setShowForm(true)}
        className="block w-full text-center text-sm text-muted-foreground underline-offset-4 hover:underline"
      >
        {t('household.otherAccount')}
      </button>
    </div>
  );
}
