import type {
  ConsoleSnapshot,
  DrainPendingResult,
  ReclaimStaleResult,
  WorkerOnceResult,
} from '../types/status'
import { apiUrl } from './config'

async function readJson<T>(res: Response): Promise<T> {
  const text = await res.text()
  try {
    return JSON.parse(text) as T
  } catch {
    throw new Error(text || `HTTP ${res.status}`)
  }
}

export async function fetchHealth(): Promise<boolean> {
  try {
    // health 挂在进程根路径，不走租户前缀
    const res = await fetch('/health', { credentials: 'same-origin' })
    if (!res.ok) return false
    const data = (await res.json()) as { ok?: boolean }
    return Boolean(data.ok)
  } catch {
    return false
  }
}

export async function fetchStatus(): Promise<ConsoleSnapshot> {
  const res = await fetch(apiUrl('/api/status'), { credentials: 'same-origin' })
  if (!res.ok) {
    const body = await readJson<{ error?: string }>(res).catch(
      (): { error?: string } => ({}),
    )
    throw new Error(body.error || `获取状态失败（HTTP ${res.status}）`)
  }
  return readJson<ConsoleSnapshot>(res)
}

export async function runWorkerOnce(): Promise<WorkerOnceResult> {
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), 60_000)
  try {
    const res = await fetch(apiUrl('/api/queue/worker-once'), {
      method: 'POST',
      credentials: 'same-origin',
      signal: controller.signal,
    })
    const data = await readJson<WorkerOnceResult>(res)
    if (!res.ok) {
      return { ok: false, processed: 0, error: data.error || `HTTP ${res.status}` }
    }
    return data
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      return { ok: false, processed: 0, error: 'TIMEOUT' }
    }
    return { ok: false, processed: 0, error: String(err) }
  } finally {
    window.clearTimeout(timer)
  }
}

export async function drainPendingJobs(options?: {
  include_failed?: boolean
  reason?: string
}): Promise<DrainPendingResult> {
  try {
    const res = await fetch(apiUrl('/api/queue/drain-pending'), {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        include_failed: options?.include_failed ?? true,
        reason: options?.reason ?? 'drained by operator',
      }),
    })
    const data = await readJson<DrainPendingResult>(res)
    if (!res.ok) {
      return { ok: false, drained: 0, error: data.error || `HTTP ${res.status}` }
    }
    return data
  } catch (err) {
    return { ok: false, drained: 0, error: String(err) }
  }
}

export async function reclaimStaleLeases(): Promise<ReclaimStaleResult> {
  try {
    const res = await fetch(apiUrl('/api/queue/reclaim-stale'), {
      method: 'POST',
      credentials: 'same-origin',
    })
    const data = await readJson<ReclaimStaleResult>(res)
    if (!res.ok) {
      return { ok: false, error: data.error || `HTTP ${res.status}` }
    }
    return data
  } catch (err) {
    return { ok: false, error: String(err) }
  }
}
