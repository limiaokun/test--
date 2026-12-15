import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Icon } from '../common/Icon'
import {
  buttonClass,
  inputClass,
  labelClass,
  Notice,
  Skeleton,
  Spinner,
} from '../common/ui'
import { friendlyError } from '../../lib/errors'
import {
  fetchRuntimes,
  getModelSettings,
  putModelSettings,
} from '../../lib/platformApi'
import type { ModelSettings, RuntimeDescriptor } from '../../types/platform'

const PROVIDERS = [
  { value: 'deepseek', label: 'DeepSeek' },
  { value: 'openai', label: 'OpenAI' },
  { value: 'anthropic', label: 'Anthropic' },
  { value: 'openrouter', label: 'OpenRouter' },
]

const BACKEND_LABELS: Record<string, string> = {
  'claude-code': 'Claude Code',
  codex: 'Codex',
  'cursor-agent': 'Cursor Agent',
  'deepseek-harness': 'DeepSeek Harness',
}

function runtimeStatus(runtime: RuntimeDescriptor): string {
  if (!runtime.detected) return '未安装'
  if (!runtime.runnable) return '仅检测'
  if (runtime.authenticated === false) return '未登录'
  return '可用'
}

function runtimeDotClass(runtime: RuntimeDescriptor): string {
  if (!runtime.detected) return 'bg-text-faint/50'
  if (!runtime.runnable || runtime.authenticated === false) return 'bg-warning'
  return 'bg-success'
}

function readOptionalNumber(value: string, label: string): number | null {
  const trimmed = value.trim()
  if (!trimmed) return null
  const parsed = Number(trimmed)
  if (!Number.isFinite(parsed) || parsed < 0) {
    throw new Error(`${label}请填写不小于 0 的数字`)
  }
  return parsed
}

export function ModelSettingsForm({
  onSaved,
  submitLabel = '保存设置',
}: {
  onSaved?: (settings: ModelSettings) => void
  submitLabel?: string
}) {
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [ok, setOk] = useState<string | null>(null)

  const [provider, setProvider] = useState('deepseek')
  const [agentBackend, setAgentBackend] = useState('api')
  const [runtimes, setRuntimes] = useState<RuntimeDescriptor[]>([])
  const [runtimesLoading, setRuntimesLoading] = useState(true)
  const [runtimeError, setRuntimeError] = useState(false)
  const [apiBaseUrl, setApiBaseUrl] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [apiKeySet, setApiKeySet] = useState(false)
  const [apiKeyMasked, setApiKeyMasked] = useState<string | null>(null)
  const [model, setModel] = useState('deepseek/deepseek-chat')
  const [fallback, setFallback] = useState('')
  const [costLimit, setCostLimit] = useState('3')
  const [dailyLimit, setDailyLimit] = useState('10')
  const [maxSteps, setMaxSteps] = useState('')
  const [timeoutSeconds, setTimeoutSeconds] = useState('')

  useEffect(() => {
    let active = true
    setLoading(true)
    void getModelSettings()
      .then((settings) => {
        if (!active) return
        setProvider(settings.provider || 'deepseek')
        setAgentBackend(settings.agent_backend || 'api')
        setApiBaseUrl(settings.api_base_url || '')
        setApiKeySet(settings.api_key_set)
        setApiKeyMasked(settings.api_key_masked)
        setModel(settings.model || 'deepseek/deepseek-chat')
        setFallback((settings.fallback_models || []).join(', '))
        setCostLimit(settings.cost_limit != null ? String(settings.cost_limit) : '')
        setDailyLimit(
          settings.daily_cost_limit != null ? String(settings.daily_cost_limit) : '',
        )
        setMaxSteps(settings.max_steps != null ? String(settings.max_steps) : '')
        setTimeoutSeconds(
          settings.timeout_seconds != null ? String(settings.timeout_seconds) : '',
        )
        setLoadError(null)
      })
      .catch((err: unknown) => {
        if (active) setLoadError(friendlyError(err))
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    void fetchRuntimes()
      .then((runtimeList) => {
        if (!active) return
        setRuntimes(runtimeList)
        setRuntimeError(false)
      })
      .catch(() => {
        if (active) {
          setRuntimes([])
          setRuntimeError(true)
        }
      })
      .finally(() => {
        if (active) setRuntimesLoading(false)
      })

    return () => {
      active = false
    }
  }, [])

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSaving(true)
    setError(null)
    setOk(null)
    try {
      const fallbackModels = fallback
        .split(/[,，\n]/)
        .map((value) => value.trim())
        .filter(Boolean)
      const saved = await putModelSettings({
        provider: provider.trim() || 'deepseek',
        api_base_url: apiBaseUrl.trim() || null,
        api_key: apiKey.trim() || undefined,
        model: model.trim() || null,
        fallback_models: fallbackModels,
        cost_limit: readOptionalNumber(costLimit, '单任务成本上限'),
        daily_cost_limit: readOptionalNumber(dailyLimit, '每日成本上限'),
        max_steps: readOptionalNumber(maxSteps, '最多执行步数'),
        timeout_seconds: readOptionalNumber(timeoutSeconds, '单任务超时时间'),
        agent_backend: agentBackend,
      })
      setApiKey('')
      setApiKeySet(saved.api_key_set)
      setApiKeyMasked(saved.api_key_masked)
      setOk('AI 配置已保存')
      onSaved?.(saved)
    } catch (err) {
      setError(friendlyError(err))
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return (
      <div className="space-y-4" aria-busy="true" aria-label="正在加载 AI 配置">
        <Skeleton className="h-5 w-24" />
        <Skeleton className="h-11 w-full rounded-xl" />
        <Skeleton className="h-5 w-20" />
        <Skeleton className="h-11 w-full rounded-xl" />
        <Skeleton className="h-11 w-32 rounded-xl" />
      </div>
    )
  }

  if (loadError) {
    return (
      <Notice tone="danger" title="无法加载 AI 配置">
        {loadError}
      </Notice>
    )
  }

  const cliRuntimes = runtimes.filter((runtime) => runtime.kind === 'cli')
  const isCli = agentBackend !== 'api'
  const selectedRuntime = cliRuntimes.find((runtime) => runtime.id === agentBackend)

  let runtimeSummary = ''
  if (runtimesLoading) {
    runtimeSummary = '正在检查本机工具…'
  } else if (runtimeError) {
    runtimeSummary = '暂时无法检查本机工具，请稍后重试。'
  } else if (!selectedRuntime) {
    runtimeSummary = '没有找到这个本机工具，请重新检测。'
  } else if (!selectedRuntime.detected) {
    runtimeSummary = `未检测到 ${selectedRuntime.label}，请先在本机安装并登录。`
  } else if (!selectedRuntime.runnable) {
    runtimeSummary = `${selectedRuntime.label} 已安装，但当前版本暂不支持运行。`
  } else if (selectedRuntime.authenticated === false) {
    runtimeSummary = `${selectedRuntime.label} 已安装但未登录，请先运行 ${
      selectedRuntime.auth_hint || '该工具的登录命令'
    }。`
  } else {
    runtimeSummary = `${selectedRuntime.label} 已安装，将使用本机登录态。`
  }

  return (
    <form className="space-y-5" onSubmit={(event) => void handleSubmit(event)}>
      {error ? (
        <Notice tone="danger" title="配置没有保存">
          {error}
        </Notice>
      ) : null}
      {ok ? (
        <Notice tone="success" title={ok}>
          新的配置会用于之后创建的任务。
        </Notice>
      ) : null}

      <div>
        <label htmlFor="model-backend" className={labelClass}>
          执行方式
        </label>
        <select
          id="model-backend"
          className={inputClass}
          value={agentBackend}
          onChange={(event) => setAgentBackend(event.target.value)}
        >
          <option value="api">API 模型（平台代跑）</option>
          {isCli && !selectedRuntime ? (
            <option value={agentBackend}>
              {BACKEND_LABELS[agentBackend] || agentBackend}（状态未知）
            </option>
          ) : null}
          {cliRuntimes.map((runtime) => (
            <option
              key={runtime.id}
              value={runtime.id}
              disabled={!runtime.runnable || runtime.authenticated === false}
            >
              {runtime.label}
              {runtime.runnable
                ? ''
                : runtime.detected
                  ? '（暂不可运行）'
                  : '（未安装）'}
            </option>
          ))}
        </select>
        {isCli ? (
          <>
            <div className="mt-2.5 flex items-start gap-2.5 rounded-xl border border-border bg-bg/50 px-3.5 py-3">
              <span
                className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${
                  selectedRuntime ? runtimeDotClass(selectedRuntime) : 'bg-text-faint/50'
                }`}
              />
              <div className="min-w-0">
                <p className="text-sm font-medium text-text">
                  {selectedRuntime?.label || BACKEND_LABELS[agentBackend] || '本机工具'}
                </p>
                <p className="mt-0.5 text-xs leading-5 text-text-muted">
                  {runtimeSummary}
                </p>
              </div>
            </div>
            <p className="mt-2 text-xs leading-5 text-text-muted">
              本机工具使用自身登录态，平台不需要保存它的 API Key。切回“API
              模型”即可配置服务商与密钥。
            </p>
          </>
        ) : (
          <p className="mt-1.5 text-xs leading-5 text-text-muted">
            由平台代跑任务，使用下方保存的 API Key 和模型。
          </p>
        )}
      </div>

      {!isCli ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="model-provider" className={labelClass}>
                AI 服务商
              </label>
              <select
                id="model-provider"
                className={inputClass}
                value={provider}
                onChange={(event) => setProvider(event.target.value)}
              >
                {provider && !PROVIDERS.some((item) => item.value === provider) ? (
                  <option value={provider}>{provider}</option>
                ) : null}
                {PROVIDERS.map((item) => (
                  <option key={item.value} value={item.value}>
                    {item.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="model-name" className={labelClass}>
                主模型
              </label>
              <input
                id="model-name"
                className={inputClass}
                value={model}
                onChange={(event) => setModel(event.target.value)}
                placeholder="deepseek/deepseek-chat"
                autoComplete="off"
              />
            </div>
          </div>

          <div>
            <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
              <label htmlFor="model-api-key" className="text-sm font-medium text-text">
                API Key
              </label>
              <span className="text-xs text-text-muted">
                {apiKeySet
                  ? `已配置${apiKeyMasked ? `（${apiKeyMasked}）` : ''}，留空不修改`
                  : '尚未配置'}
              </span>
            </div>
            <input
              id="model-api-key"
              className={inputClass}
              type="password"
              autoComplete="new-password"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
              placeholder={apiKeySet ? '留空保持现有密钥' : '填写服务商提供的 API Key'}
            />
            <p className="mt-1.5 flex items-start gap-1.5 text-xs leading-5 text-text-muted">
              <Icon name="shield" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              密钥会加密保存，不会显示在任务详情或日志中。
            </p>
          </div>
        </>
      ) : null}

      <details className="rounded-xl border border-border bg-bg/50">
        <summary className="flex cursor-pointer items-center justify-between gap-3 px-4 py-3 text-sm font-medium text-text">
          <span className="inline-flex items-center gap-2">
            <Icon name="settings" className="h-4 w-4 text-text-muted" />
            高级参数
            <span className="font-normal text-text-muted">通常无需修改</span>
          </span>
          <Icon name="chevron-down" className="h-4 w-4 text-text-muted" />
        </summary>
        <div className="space-y-4 border-t border-border px-4 py-4">
          {isCli ? (
            <div>
              <h3 className="text-sm font-medium text-text">本机工具检测</h3>
              {runtimesLoading ? (
                <p className="mt-2 text-xs text-text-muted">正在检查本机工具…</p>
              ) : runtimeError ? (
                <p className="mt-2 text-xs text-danger">
                  暂时无法检查本机工具，请确认服务正在运行后刷新页面。
                </p>
              ) : (
                <div className="mt-2 space-y-2">
                  {cliRuntimes.map((runtime) => (
                    <div
                      key={runtime.id}
                      className="flex items-start gap-2.5 rounded-lg border border-border bg-surface px-3 py-2"
                    >
                      <span
                        className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${runtimeDotClass(runtime)}`}
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                          <span className="text-xs font-medium text-text">
                            {runtime.label}
                          </span>
                          <span className="text-[11px] text-text-faint">
                            {runtime.version || (runtime.detected ? '已安装' : '未安装')}
                          </span>
                        </div>
                        {runtime.notes ? (
                          <p className="mt-0.5 text-[11px] leading-4 text-text-muted">
                            {runtime.notes}
                          </p>
                        ) : null}
                      </div>
                      <span className="shrink-0 text-[11px] text-text-faint">
                        {runtimeStatus(runtime)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
              <p className="mt-2 text-xs leading-5 text-text-muted">
                “可用”只表示本机已安装；是否已登录、模型是否可用，请以对应工具自身为准。
              </p>
            </div>
          ) : null}

          <div>
            <label htmlFor="model-base-url" className={labelClass}>
              自定义服务地址
            </label>
            <input
              id="model-base-url"
              className={inputClass}
              value={apiBaseUrl}
              onChange={(event) => setApiBaseUrl(event.target.value)}
              placeholder="留空使用服务商默认地址"
              autoComplete="off"
            />
          </div>

          <div>
            <label htmlFor="model-fallback" className={labelClass}>
              备用模型
            </label>
            <input
              id="model-fallback"
              className={inputClass}
              value={fallback}
              onChange={(event) => setFallback(event.target.value)}
              placeholder="多个模型用逗号分隔"
              autoComplete="off"
            />
            <p className="mt-1.5 text-xs text-text-muted">
              主模型繁忙或不可用时，系统会按顺序尝试备用模型。
            </p>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="model-cost-limit" className={labelClass}>
                单任务成本上限（USD）
              </label>
              <input
                id="model-cost-limit"
                className={inputClass}
                value={costLimit}
                onChange={(event) => setCostLimit(event.target.value)}
                placeholder="不限制"
                inputMode="decimal"
              />
            </div>
            <div>
              <label htmlFor="model-daily-limit" className={labelClass}>
                每日成本上限（USD）
              </label>
              <input
                id="model-daily-limit"
                className={inputClass}
                value={dailyLimit}
                onChange={(event) => setDailyLimit(event.target.value)}
                placeholder="不限制"
                inputMode="decimal"
              />
            </div>
            <div>
              <label htmlFor="model-max-steps" className={labelClass}>
                最多执行步数
              </label>
              <input
                id="model-max-steps"
                className={inputClass}
                value={maxSteps}
                onChange={(event) => setMaxSteps(event.target.value)}
                placeholder="使用系统默认"
                inputMode="numeric"
              />
            </div>
            <div>
              <label htmlFor="model-timeout" className={labelClass}>
                单任务超时（秒）
              </label>
              <input
                id="model-timeout"
                className={inputClass}
                value={timeoutSeconds}
                onChange={(event) => setTimeoutSeconds(event.target.value)}
                placeholder="使用系统默认"
                inputMode="numeric"
              />
            </div>
          </div>
        </div>
      </details>

      <div className="flex flex-col gap-3 border-t border-border pt-4 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-xs leading-5 text-text-muted">
          保存后，之后创建的任务会自动使用新配置。
        </p>
        <button
          type="submit"
          className={buttonClass('primary', 'md')}
          disabled={saving}
        >
          {saving ? <Spinner /> : <Icon name="check" className="h-4 w-4" />}
          {saving ? '保存中…' : submitLabel}
        </button>
      </div>
    </form>
  )
}
