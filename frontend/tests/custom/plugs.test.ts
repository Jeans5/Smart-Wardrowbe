import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { customMetadata } from '@/lib/custom/branding'
import manifest from '@/app/manifest'
import { CUSTOM_PAGES } from '@/lib/custom/navigation'
import { isValidLocale } from '@/lib/i18n/locales'
import { FRONTEND_ROOT } from '../source-files'

// Guards on the seams between the core and our own code. When one fails after taking in an
// upstream update, the update moved something the custom layer holds on to; CUSTOM.md in the
// repository root says how to put it back.

const read = (path: string) => readFileSync(join(FRONTEND_ROOT, path), 'utf8')
const json = (path: string) => JSON.parse(read(path))

function flatten(tree: Record<string, unknown>, prefix = ''): Record<string, unknown> {
  return Object.assign(
    {},
    ...Object.entries(tree).map(([key, value]) =>
      value && typeof value === 'object'
        ? flatten(value as Record<string, unknown>, `${prefix}${key}.`)
        : { [prefix + key]: value }
    )
  )
}

describe('the core still calls the plugs', () => {
  it.each([
    ['app/login/page.tsx', '<HouseholdPicker getCallbackUrl={getCallbackUrl}>'],
    ['components/header.tsx', '<SwitchProfile onSwitch={handleLogout}>'],
    ['app/auth/logout/route.ts', '|| requestOrigin(request)'],
    ['app/layout.tsx', '...customMetadata'],
    ['app/layout.tsx', '...customViewport'],
    ['i18n/request.ts', 'await customizeMessages(locale, await loadMessages(locale))'],
    ['components/sidebar.tsx', '...useCustomNavigation()'],
    ['components/mobile-sidebar.tsx', '...useCustomNavigation()'],
    ['components/item-detail-dialog.tsx', '<BackgroundIcon'],
    ['components/bulk-action-toolbar.tsx', '<BackgroundIcon'],
  ])('%s: %s', (path, call) => {
    expect(read(path)).toContain(call)
  })
})

describe('product photo texts', () => {
  const locales = readdirSync(join(FRONTEND_ROOT, 'messages'))

  it.each(locales)('%s only replaces texts the core still has', (locale) => {
    const { productPhoto } = json(`messages/${locale}/custom.json`)
    for (const [namespace, texts] of Object.entries<Record<string, unknown>>(productPhoto)) {
      const core = flatten(json(`messages/${locale}/${namespace}.json`))
      const gone = Object.keys(flatten(texts)).filter((key) => !(key in core))
      expect(gone, `renamed or removed upstream in ${namespace}.json`).toEqual([])
    }
  })

  it('leaves no text behind that still talks about removing a background', () => {
    const { productPhoto } = json('messages/en/custom.json')
    const left = ['common', 'errors', 'wardrobe'].flatMap((namespace) => {
      const replaced = flatten(productPhoto[namespace] ?? {})
      return Object.entries(flatten(json(`messages/en/${namespace}.json`)))
        .filter(([key, text]) => /remov\w+ (the )?background|background remov/i.test(String(text)) && !(key in replaced))
        .map(([key]) => `${namespace}.${key}`)
    })
    // No component shows this one; the dialog reports the queued job instead.
    expect(left).toEqual(['wardrobe.itemDetail.actions.backgroundRemoved'])
  })
})

describe('our own files are in place', () => {
  it('Dutch is a language of the app', () => {
    expect(isValidLocale('nl')).toBe(true)
  })

  it('every icon the app points to exists', () => {
    const icons = customMetadata.icons as { icon: { url: string }[]; apple: { url: string }[] }
    const urls = [...icons.icon, ...icons.apple].map(({ url }) => url)
    urls.push(...(manifest().icons ?? []).map(({ src }) => src))
    expect(urls.filter((url) => !existsSync(join(FRONTEND_ROOT, 'public', url)))).toEqual([])
  })

  it('every menu entry has a page and a text', () => {
    const texts = flatten(json('messages/en/custom.json'))
    for (const { href, label } of CUSTOM_PAGES) {
      expect(existsSync(join(FRONTEND_ROOT, 'app', href, 'page.tsx'))).toBe(true)
      expect(texts).toHaveProperty([`nav.${label}`])
    }
  })
})
