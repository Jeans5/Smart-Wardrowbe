// @vitest-environment node
import { NextRequest } from 'next/server'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { GET } from '@/app/auth/logout/route'

// The app answers on the home network and over the VPN; signing out must stay on the address
// the browser used.
const logout = async (headers: Record<string, string>) =>
  (await GET(new NextRequest('http://0.0.0.0:3000/auth/logout', { headers }))).headers.get(
    'location'
  )

describe('/auth/logout with AUTH_TRUST_HOST', () => {
  afterEach(() => vi.unstubAllEnvs())

  it.each([
    [{ host: '192.168.0.95:3000' }, 'http://192.168.0.95:3000/login?loggedOut=1'],
    [{ host: '100.120.177.109:3000' }, 'http://100.120.177.109:3000/login?loggedOut=1'],
    [
      { 'x-forwarded-host': 'kast.example.com', 'x-forwarded-proto': 'https', host: 'x' },
      'https://kast.example.com/login?loggedOut=1',
    ],
  ])('%o', async (headers, expected) => {
    vi.stubEnv('NEXTAUTH_URL', '')
    vi.stubEnv('AUTH_TRUST_HOST', 'true')
    expect(await logout(headers as Record<string, string>)).toBe(expected)
  })
})
