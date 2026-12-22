import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, renderHook, screen } from '@testing-library/react'
import { signIn } from 'next-auth/react'
import type { ReactNode } from 'react'
import { Eraser, Shirt } from 'lucide-react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { BackgroundIcon } from '@/components/custom/background-icon'
import { HouseholdPicker } from '@/components/custom/household-picker'
import { SwitchProfile } from '@/components/custom/switch-profile'
import { useCustomNavigation } from '@/lib/custom/navigation'

const texts = vi.hoisted(() => ({ productPhoto: false }))
vi.mock('next-intl', () => ({
  useTranslations: () =>
    Object.assign((key: string, values?: { name?: string }) => values?.name ?? key, {
      has: () => texts.productPhoto,
    }),
}))

const PROFILES = [
  { name: 'Levi', email: 'levi@home.arpa' },
  { name: 'Julie', email: 'julie@home.arpa' },
  { name: 'Sienna', email: 'sienna@home.arpa' },
]

function show(ui: ReactNode, profiles: unknown[]) {
  global.fetch = vi.fn(async () => new Response(JSON.stringify({ profiles }))) as typeof fetch
  render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>)
}

beforeEach(() => vi.mocked(signIn).mockClear())

describe('HouseholdPicker', () => {
  const picker = (
    <HouseholdPicker getCallbackUrl={() => '/dashboard'}>
      <p>the sign-in form</p>
    </HouseholdPicker>
  )

  it('signs in with one tap on a name', async () => {
    show(picker, PROFILES)
    expect(await screen.findAllByRole('button', { name: /Levi|Julie|Sienna/ })).toHaveLength(3)
    expect(screen.queryByText('the sign-in form')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Julie' }))
    expect(signIn).toHaveBeenCalledWith('dev-credentials', {
      email: 'julie@home.arpa',
      name: 'Julie',
      callbackUrl: '/dashboard',
    })
  })

  it('gives way to the form on request, or without profiles', async () => {
    show(picker, PROFILES)
    fireEvent.click(await screen.findByText('household.otherAccount'))
    expect(screen.getByText('the sign-in form')).toBeInTheDocument()
  })

  it('stays out of the way without profiles', async () => {
    show(picker, [])
    expect(await screen.findByText('the sign-in form')).toBeInTheDocument()
  })
})

describe('SwitchProfile', () => {
  const onSwitch = vi.fn()
  const button = (
    <SwitchProfile onSwitch={onSwitch}>
      <button>sign out</button>
    </SwitchProfile>
  )

  it('replaces sign-out on a household tablet', async () => {
    show(button, PROFILES)
    fireEvent.click(await screen.findByRole('button', { name: 'household.switchProfile' }))
    expect(onSwitch).toHaveBeenCalled()
    expect(screen.queryByText('sign out')).toBeNull()
  })

  it('leaves the sign-out button without profiles', async () => {
    show(button, [])
    expect(await screen.findByText('sign out')).toBeInTheDocument()
  })
})

describe('BackgroundIcon', () => {
  it.each([
    [true, 'lucide-wand2'],
    [false, 'lucide-eraser'],
  ])('product photos %s: %s', (on, icon) => {
    texts.productPhoto = on
    const { container } = render(<BackgroundIcon fallback={Eraser} className="h-5 w-5" />)
    expect(container.querySelector('svg')).toHaveClass(icon, 'h-5')
  })
})

describe('useCustomNavigation', () => {
  it('lists our own pages the way the sidebars expect', () => {
    const page = { label: 'wishlist', href: '/dashboard/wishlist', icon: Shirt }
    const { result } = renderHook(() => useCustomNavigation([page]))
    expect(result.current).toEqual([
      { name: 'nav.wishlist', href: '/dashboard/wishlist', icon: Shirt },
    ])
  })
})
