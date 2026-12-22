import { DEFAULT_LOCALE, NAMESPACES, type SupportedLocale } from '@/lib/i18n/locales';

type Tree = { [key: string]: unknown };
type Messages = Record<string, Record<string, unknown>>;

function isTree(value: unknown): value is Tree {
  return !!value && typeof value === 'object' && !Array.isArray(value);
}

/** `over` on top of `base`, key by key at every depth. Neither is changed. */
export function deepMerge(base: Tree, over: Tree): Tree {
  const result: Tree = { ...base };
  for (const [key, value] of Object.entries(over)) {
    const current = result[key];
    result[key] = isTree(current) && isTree(value) ? deepMerge(current, value) : value;
  }
  return result;
}

/** Product photos take the place of background removal when the backend draws them. */
export function productPhotosOn(env: NodeJS.ProcessEnv = process.env): boolean {
  return env.BG_REMOVAL_PROVIDER === 'gemini';
}

async function loadCustom(locale: string): Promise<Tree> {
  return (await import(`../../messages/${locale}/custom.json`)).default;
}

async function loadEnglish(): Promise<Tree> {
  const entries = await Promise.all(
    NAMESPACES.map(async (namespace) => [
      namespace,
      (await import(`../../messages/${DEFAULT_LOCALE}/${namespace}.json`)).default,
    ])
  );
  return Object.fromEntries(entries);
}

/**
 * Adds our own texts to the core's, without editing the core's files:
 *
 * - the `custom` namespace, for our own components;
 * - `custom.productPhoto`, which mirrors the core's keys and replaces those texts while
 *   product photos are on, so that the core's own buttons say what they now do;
 * - English under every key. The core falls back per top-level group only, so a text an
 *   upstream update adds inside a group would show as a raw key until it is translated.
 */
export async function customizeMessages(
  locale: SupportedLocale,
  core: Messages
): Promise<Messages> {
  const complete =
    locale === DEFAULT_LOCALE ? (core as Tree) : deepMerge(await loadEnglish(), core as Tree);
  const { productPhoto, ...custom } = deepMerge(
    await loadCustom(DEFAULT_LOCALE),
    await loadCustom(locale)
  );
  if (!productPhotosOn()) return { ...complete, custom } as Messages;
  return {
    ...deepMerge(complete, productPhoto as Tree),
    custom: { ...custom, productPhoto },
  } as Messages;
}
