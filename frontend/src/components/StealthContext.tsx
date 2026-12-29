import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react'

const STORAGE_KEY = 'orbitreel_stealth'

export interface StealthContextValue {
  stealth: boolean
  toggleStealth: () => void
  setStealth: (value: boolean) => void
  maskChannel: (name: string, fleetCode?: string, index?: number) => string
  maskHandle: (handle: string | null | undefined, region?: string, index?: number) => string
  maskId: (id: string | number | null | undefined) => string
}

function readInitialStealth(): boolean {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    return raw === 'true' || raw === '1'
  } catch {
    return false
  }
}

function writeStealth(value: boolean): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, value ? 'true' : 'false')
  } catch {
    // Ignore storage errors in restricted environments
  }
}

function defaultMaskChannel(name: string, fleetCode?: string, index?: number): string {
  if (typeof index === 'number') {
    return `Channel #${String(index + 1).padStart(2, '0')}`
  }
  if (fleetCode) {
    return `Channel #${fleetCode}`
  }
  return name ? 'Channel #01' : 'Channel'
}

function defaultMaskHandle(handle: string | null | undefined, region?: string, index?: number): string {
  const suffix = typeof index === 'number' ? `-${String(index + 1).padStart(2, '0')}` : ''
  const regionCode = (region || 'global').toLowerCase()
  if (!handle && !region) return '@hidden-channel'
  return `@hidden-${regionCode}${suffix}`
}

function defaultMaskId(id: string | number | null | undefined): string {
  if (id === null || id === undefined || id === '') return '—'
  return '••••••••'
}

const StealthContext = createContext<StealthContextValue>({
  stealth: false,
  toggleStealth: () => {},
  setStealth: () => {},
  maskChannel: (name) => name,
  maskHandle: (handle) => handle || '—',
  maskId: (id) => (id === null || id === undefined || id === '' ? '—' : String(id)),
})

export function StealthProvider({ children }: { children: ReactNode }) {
  const [stealth, setStealthState] = useState<boolean>(readInitialStealth)

  const setStealth = useCallback((value: boolean) => {
    setStealthState(value)
    writeStealth(value)
  }, [])

  const toggleStealth = useCallback(() => {
    setStealthState((prev) => {
      const next = !prev
      writeStealth(next)
      return next
    })
  }, [])

  const maskChannel = useCallback(
    (name: string, fleetCode?: string, index?: number) => {
      if (!stealth) return name
      return defaultMaskChannel(name, fleetCode, index)
    },
    [stealth],
  )

  const maskHandle = useCallback(
    (handle: string | null | undefined, region?: string, index?: number) => {
      if (!stealth) return handle || '—'
      return defaultMaskHandle(handle, region, index)
    },
    [stealth],
  )

  const maskId = useCallback(
    (id: string | number | null | undefined) => {
      if (!stealth) {
        if (id === null || id === undefined || id === '') return '—'
        return String(id)
      }
      return defaultMaskId(id)
    },
    [stealth],
  )

  const value = useMemo<StealthContextValue>(
    () => ({
      stealth,
      toggleStealth,
      setStealth,
      maskChannel,
      maskHandle,
      maskId,
    }),
    [stealth, toggleStealth, setStealth, maskChannel, maskHandle, maskId],
  )

  return <StealthContext.Provider value={value}>{children}</StealthContext.Provider>
}

export function useStealth(): StealthContextValue {
  return useContext(StealthContext)
}
