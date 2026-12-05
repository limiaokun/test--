export type JobStatus = 'pending' | 'running' | 'succeeded' | 'failed' | 'dead' | string

export interface ConsoleJob {
  id: string
  repository: string
  status: JobStatus
  delivery_id: string | null
  attempts: number
  max_attempts: number
  created_at: string
  updated_at: string
  next_attempt_at: string | null
  last_error: string | null
  reason: string
  issue_number: number | null
  issue_title: string | null
  mode: string | null
}

export interface FleetRepo {
  repository: string
  installation_id: number
  private: boolean
  enabled: boolean
  disabled_reason: string | null
  daily_cost_usd: number | null
  daily_cost_limit: number | null
  cost_error: string | null
  bound?: boolean
  source?: string
}

export interface FleetStatus {
  fleet_path: string | null
  enabled_count: number
  disabled_count: number
  fleet_daily_cost_usd: number
  fleet_daily_cost_limit: number | null
  fleet_daily_cost_over: boolean
  platform_allowlist_active?: boolean
  repositories: FleetRepo[]
}

export interface QueueStatus {
  enabled: boolean
  backend: string
  directory: string
  location: string
  max_inflight: number
  max_attempts: number
  retry_backoff_seconds: number
  lease_seconds?: number
  pending: number
  running: number
  succeeded: number
  failed: number
  dead: number
}

export interface WorkerHeartbeat {
  path?: string
  alive: boolean
  stale: boolean
  seen: boolean
  updated_at: string | null
  age_seconds: number | null
  stale_after_seconds: number
  pid?: number | null
  hostname?: string | null
  source?: string | null
  last_processed?: number | null
  status: string
}

export interface WebhookHeartbeat {
  path?: string
  alive: boolean
  stale: boolean
  seen: boolean
  updated_at: string | null
  age_seconds?: number | null
  stale_after_seconds?: number
  pid?: number | null
  hostname?: string | null
  source?: string | null
  kind?: string | null
  ok?: boolean | null
  listener_started_at?: string | null
  last_delivery_at?: string | null
  last_event?: string | null
  last_delivery_id?: string | null
  last_repository?: string | null
  last_reason?: string | null
  last_should_dispatch?: boolean | null
  status: string
}

export interface ConsoleSnapshot {
  generated_at: string
  version: string
  repo_root: string
  fleet: FleetStatus | null
  fleet_error: string | null
  queue: QueueStatus
  jobs: ConsoleJob[]
  worker?: WorkerHeartbeat | null
  sandbox?: {
    docker_available?: boolean
    active_leases?: number
    error?: string
  } | null
  webhook?: WebhookHeartbeat | null
  operator?: string
  platform?: Record<string, unknown>
}

export interface WorkerOnceResult {
  ok: boolean
  processed: number
  operator?: string
  error?: string
}

export interface DrainPendingResult {
  ok: boolean
  drained: number
  job_ids?: string[]
  include_failed?: boolean
  reason?: string
  operator?: string
  error?: string
}

export interface ReclaimStaleResult {
  ok: boolean
  reclaimed_jobs?: number
  job_ids?: string[]
  synced_task_ids?: string[]
  reclaimed_sandboxes?: number
  operator?: string
  error?: string
}
