import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchStatus } from '../lib/api'
import type { ConsoleSnapshot } from '../types/status'

export function useConsoleStatus(pollMs = 5000) {
  const [data, setData] = useState<ConsoleSnapshot | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [stale, setStale] = useState(false)
  const visibleRef = useRef(true)

  const refresh = useCallback(async () => {
    try {
      const next = await fetchStatus()
      setData(next)
      setError(null)
      setStale(false)
    } catch (err) {
      setError(String(err))
      setStale(true)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    const onVis = () => {
      visibleRef.current = document.visibilityState === 'visible'
      if (visibleRef.current) void refresh()
    }
    document.addEventListener('visibilitychange', onVis)
    void refresh()
    const timer = window.setInterval(() => {
      if (visibleRef.current) void refresh()
    }, pollMs)
    return () => {
      document.removeEventListener('visibilitychange', onVis)
      window.clearInterval(timer)
    }
  }, [pollMs, refresh])

  return { data, error, loading, stale, refresh }
}
