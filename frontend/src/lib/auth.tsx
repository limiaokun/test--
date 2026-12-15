import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { fetchMe, logout } from './platformApi'
import type { PlatformMe } from '../types/platform'

interface AuthContextValue {
  me: PlatformMe | null
  loading: boolean
  error: string | null
  authenticated: boolean
  refresh: () => Promise<PlatformMe | null>
  signOut: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    try {
      const next = await fetchMe()
      setMe(next)
      setError(null)
      return next
    } catch (err) {
      setMe(null)
      setError(err instanceof Error ? err.message : String(err))
      return null
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const signOut = useCallback(async () => {
    await logout()
    setMe(null)
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({
      me,
      loading,
      error,
      authenticated: Boolean(me?.authenticated),
      refresh,
      signOut,
    }),
    [error, loading, me, refresh, signOut],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth 必须在 AuthProvider 内使用')
  return context
}
