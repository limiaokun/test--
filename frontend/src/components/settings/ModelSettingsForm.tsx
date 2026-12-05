import { useEffect, useState } from 'react'
import { getModelSettings, putModelSettings } from '../../lib/platformApi'
import type { ModelSettings } from '../../types/platform'

const inputClass =
  'mt-1 h-9 w-full rounded border border-border bg-bg px-3 text-sm outline-none focus:border-primary'
const labelClass = 'block text-xs font-medium text-text-muted'

export function ModelSettingsForm({
  onSaved,
  submitLabel = '保存',
}: {
  onSaved?: (settings: ModelSettings) => void
  submitLabel?: string
}) {
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [ok, setOk] = useState<string | null>(null)
  const [provider, setProvider] = useState('deepseek')
  const [apiBaseUrl, setApiBaseUrl] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [apiKeySet, setApiKeySet] = useState(false)
  const [apiKeyMasked, setApiKeyMasked] = useState<string | null>(null)
  const [model, setModel] = useState('deepseek/deepseek-flash')
  const [fallback, setFallback] = useState('deepseek/deepseek-chat')
  const [costLimit, setCostLimit] = useState('3')
  const [dailyLimit, setDailyLimit] = useState('10')

  useEffect(() => {
    setLoading(true)
    void getModelSettings()
      .then((s) => {
        setProvider(s.provider || 'deepseek')
        setApiBaseUrl(s.api_base_url || '')
        setApiKeySet(s.api_key_set)
        setApiKeyMasked(s.api_key_masked)
        setModel(s.model || 'deepseek/deepseek-flash')
        setFallback((s.fallback_models || []).join(', ') || 'deepseek/deepseek-chat')
        setCostLimit(s.cost_limit != null ? String(s.cost_limit) : '3')
        setDailyLimit(s.daily_cost_limit != null ? String(s.daily_cost_limit) : '10')
      })
      .catch((err) => setError(err instanceof Error ? err.message : String(err)))
      .finally(() => setLoading(false))
  }, [])

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault()
    setSaving(true)
    setError(null)
    setOk(null)
    try {
      const fallbackModels = fallback
        .split(/[,，\n]/)
        .map((x) => x.trim())
        .filter(Boolean)
      const saved = await putModelSettings({
        provider: provider.trim() || 'deepseek',
        api_base_url: apiBaseUrl.trim() || null,
        api_key: apiKey.trim() || undefined,
        model: model.trim() || null,
        fallback_models: fallbackModels,
        cost_limit: costLimit.trim() ? Number(costLimit) : null,
        daily_cost_limit: dailyLimit.trim() ? Number(dailyLimit) : null,
      })
      setApiKey('')
      setApiKeySet(saved.api_key_set)
      setApiKeyMasked(saved.api_key_masked)
      setOk('已保存')
      onSaved?.(saved)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return <p className="text-sm text-text-muted">加载模型配置…</p>
  }

  return (
    <form className="space-y-4" onSubmit={(e) => void onSubmit(e)}>
      {error ? <p className="text-sm text-danger">{error}</p> : null}
      {ok ? <p className="text-sm text-success">{ok}</p> : null}

      <label className="block">
        <span className={labelClass}>Provider</span>
        <select
          className={inputClass}
          value={provider}
          onChange={(e) => setProvider(e.target.value)}
        >
          <option value="deepseek">deepseek</option>
          <option value="openai">openai</option>
          <option value="anthropic">anthropic</option>
          <option value="openrouter">openrouter</option>
        </select>
      </label>

      <label className="block">
        <span className={labelClass}>主模型</span>
        <input
          className={inputClass}
          value={model}
          onChange={(e) => setModel(e.target.value)}
          placeholder="deepseek/deepseek-flash"
        />
      </label>

      <label className="block">
        <span className={labelClass}>Fallback 模型（逗号分隔）</span>
        <input
          className={inputClass}
          value={fallback}
          onChange={(e) => setFallback(e.target.value)}
          placeholder="deepseek/deepseek-chat"
        />
      </label>

      <label className="block">
        <span className={labelClass}>
          API Key
          {apiKeySet ? (
            <span className="ml-2 font-normal text-text-muted">
              已配置{apiKeyMasked ? `（${apiKeyMasked}）` : ''}，留空则不修改
            </span>
          ) : (
            <span className="ml-2 font-normal text-text-muted">未配置</span>
          )}
        </span>
        <input
          className={inputClass}
          type="password"
          autoComplete="off"
          value={apiKey}
          onChange={(e) => setApiKey(e.target.value)}
          placeholder={apiKeySet ? '••••••••' : 'sk-…'}
        />
      </label>

      <label className="block">
        <span className={labelClass}>API Base URL（可选）</span>
        <input
          className={inputClass}
          value={apiBaseUrl}
          onChange={(e) => setApiBaseUrl(e.target.value)}
          placeholder="https://api.deepseek.com"
        />
      </label>

      <div className="grid grid-cols-2 gap-3">
        <label className="block">
          <span className={labelClass}>单任务成本上限（USD）</span>
          <input
            className={inputClass}
            value={costLimit}
            onChange={(e) => setCostLimit(e.target.value)}
            inputMode="decimal"
          />
        </label>
        <label className="block">
          <span className={labelClass}>日成本上限（USD）</span>
          <input
            className={inputClass}
            value={dailyLimit}
            onChange={(e) => setDailyLimit(e.target.value)}
            inputMode="decimal"
          />
        </label>
      </div>

      <p className="text-xs text-text-muted">
        Key 加密保存在平台库。远程 GHA 仍需目标仓 Secrets；本机 prepare/agent 可自动注入 Key。
      </p>

      <button
        type="submit"
        disabled={saving}
        className="h-10 rounded bg-primary px-4 text-sm text-white disabled:opacity-50"
      >
        {saving ? '保存中…' : submitLabel}
      </button>
    </form>
  )
}
