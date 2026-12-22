import { describe, it, expect } from 'vitest'
import { householdProfilesFromEnv, parseHouseholdProfiles } from '@/lib/custom/household'

describe('parseHouseholdProfiles', () => {
  it('gives each bare name a home.arpa address', () => {
    expect(parseHouseholdProfiles('Alex, Robin ,Sam')).toEqual([
      { name: 'Alex', email: 'alex@home.arpa' },
      { name: 'Robin', email: 'robin@home.arpa' },
      { name: 'Sam', email: 'sam@home.arpa' },
    ])
  })

  it('keeps an explicit address after the colon', () => {
    expect(parseHouseholdProfiles('Robin:robin@example.com')).toEqual([
      { name: 'Robin', email: 'robin@example.com' },
    ])
  })

  it('slugs accents and spaces out of the generated address', () => {
    expect(parseHouseholdProfiles('Zoë Van Den Broeck')).toEqual([
      { name: 'Zoë Van Den Broeck', email: 'zoe-van-den-broeck@home.arpa' },
    ])
  })

  it('skips blanks, names without letters or digits, and duplicate addresses', () => {
    expect(parseHouseholdProfiles(' , ✨ ,Alex,levi')).toEqual([{ name: 'Alex', email: 'alex@home.arpa' }])
  })

  it('returns nothing for an unset variable', () => {
    expect(parseHouseholdProfiles(undefined)).toEqual([])
    expect(parseHouseholdProfiles('')).toEqual([])
  })
})

describe('householdProfilesFromEnv', () => {
  it('stays off unless the passwordless dev sign-in is on', () => {
    const env = { HOUSEHOLD_PROFILES: 'Alex', NODE_ENV: 'production' } as unknown as NodeJS.ProcessEnv
    expect(householdProfilesFromEnv(env)).toEqual([])
    expect(householdProfilesFromEnv({ ...env, DEV_MODE: 'true' })).toEqual([
      { name: 'Alex', email: 'alex@home.arpa' },
    ])
  })
})
