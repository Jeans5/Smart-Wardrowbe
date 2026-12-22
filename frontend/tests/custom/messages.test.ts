import { afterEach, describe, expect, it, vi } from 'vitest'
import { customizeMessages, deepMerge } from '@/lib/custom/messages'
import wardrobe from '@/messages/nl/wardrobe.json'
import common from '@/messages/nl/common.json'

type Tree = Record<string, never>
const core = () => structuredClone({ wardrobe, common }) as unknown as Record<string, Tree>
const at = (tree: unknown, path: string) =>
  path.split('.').reduce<unknown>((node, key) => (node as Tree)?.[key], tree)

describe('customizeMessages', () => {
  afterEach(() => vi.unstubAllEnvs())

  it("keeps the core's texts while product photos are off", async () => {
    vi.stubEnv('BG_REMOVAL_PROVIDER', 'rembg')
    const messages = await customizeMessages('nl', core())
    expect(at(messages, 'common.bulkActions.removeBackground')).toBe('Achtergrond verwijderen')
    expect(at(messages, 'custom.household.title')).toBe('Wie kleedt zich aan?')
    expect(at(messages, 'custom.productPhoto')).toBeUndefined()
  })

  it('says product photo everywhere once they are on', async () => {
    vi.stubEnv('BG_REMOVAL_PROVIDER', 'gemini')
    const messages = await customizeMessages('nl', core())
    expect(at(messages, 'common.bulkActions.removeBackground')).toBe('Productfoto maken')
    expect(at(messages, 'wardrobe.itemDetail.titles.removeBackground')).toBe('Productfoto maken')
    expect(at(messages, 'wardrobe.ai.removingBackgroundElapsed')).toBe(
      'Productfoto maken… {elapsed}'
    )
    // The icon looks at this one to decide between the wand and the eraser.
    expect(at(messages, 'custom.productPhoto.common.bulkActions.removeBackground')).toBeTruthy()
    // Neighbouring texts are untouched.
    expect(at(messages, 'wardrobe.itemDetail.titles.rotateLeft')).toBe('Links draaien')
  })

  it('shows English for a text an update added inside a translated group', async () => {
    const messages = core()
    delete (messages.wardrobe.splitPhoto as Tree).title
    const complete = await customizeMessages('nl', messages)
    expect(at(complete, 'wardrobe.splitPhoto.title')).toBe('Split photo')
    expect(at(complete, 'wardrobe.splitPhoto.addBox')).toBe('Kader toevoegen')
  })
})

describe('deepMerge', () => {
  it('leaves its inputs alone', () => {
    const base = { a: { b: 1 } }
    expect(deepMerge(base, { a: { c: 2 } })).toEqual({ a: { b: 1, c: 2 } })
    expect(base).toEqual({ a: { b: 1 } })
  })
})
