import { createContext, useContext } from 'react'
import type { ConsoleSnapshot } from '../types/status'

export interface StatusContextValue {
  data: ConsoleSnapshot | null
  error: string | null
  loading: boolean
  stale: boolean
  refresh: () => Promise<void>
}

export const StatusContext = createContext<StatusContextValue | null>(null)

export function useStatus() {
  const ctx = useContext(StatusContext)
  if (!ctx) throw new Error('useStatus 必须在 ConsoleLayout 内使用')
  return ctx
}
