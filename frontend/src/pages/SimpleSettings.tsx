import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Icon } from '../components/common/Icon'
import {
  buttonClass,
  cardClass,
  Notice,
  Spinner,
} from '../components/common/ui'
import { PageContainer } from '../components/layout/PageContainer'
import { ModelSettingsForm } from '../components/settings/ModelSettingsForm'
import { useAuth } from '../lib/auth'
import { friendlyError } from '../lib/errors'
import { fetchRuntimes, getModelSettings } from '../lib/platformApi'
import type {
  ModelSettings,
  RuntimeDescriptor,
} from '../types/platform'

type AiStatus = 'loading' | 'ready' | 'missing' | 'unknown'

function evaluateAiStatus(
  settings: ModelSettings,
  runtimes: RuntimeDescriptor[],
  runtimesLoaded: boolean,
): AiStatus {
  const backend = (settings.agent_backend || 'api').toLowerCase()
  if (backend === 'api') {
    return settings.api_key_set && Boolean(settings.model) ? 'ready' : 'missing'
  }
  if (!runtimesLoaded) return 'unknown'
  const runtime = runtimes.find((item) => item.id === backend)
  return runtime?.detected && runtime.runnable && runtime.authenticated !== false
    ? 'ready'
    : 'missing'
}

export function SimpleSettingsPage() {
  const { me, signOut } = useAuth()
  const navigate = useNavigate()
  const [aiStatus, setAiStatus] = useState<AiStatus>('loading')
  const [aiBackend, setAiBackend] = useState('api')
  const [runtimes, setRuntimes] = useState<RuntimeDescriptor[]>([])
  const [runtimesLoaded, setRuntimesLoaded] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    void getModelSettings()
      .then(async (settings) => {
        if (!active) return
        setAiBackend((settings.agent_backend || 'api').toLowerCase())
        try {
          const runtimeList = await fetchRuntimes()
          if (!active) return
          setRuntimes(runtimeList)
          setRuntimesLoaded(true)
          setAiStatus(evaluateAiStatus(settings, runtimeList, true))
        } catch {
          if (!active) return
          setRuntimes([])
          setRuntimesLoaded(false)
          setAiStatus(evaluateAiStatus(settings, [], false))
        }
      })
      .catch(() => {
        if (active) setAiStatus('unknown')
      })
    return () => {
      active = false
    }
  }, [])

  async function handleSignOut() {
    setSigningOut(true)
    setError(null)
    try {
      await signOut()
      navigate('/login', { replace: true })
    } catch (err) {
      setError(friendlyError(err))
    } finally {
      setSigningOut(false)
    }
  }

  const displayName = me?.user?.name || me?.user?.login || '当前用户'
  const workspaceName = me?.tenant?.name || me?.workspace?.name || '默认工作区'

  return (
    <PageContainer>
      <div className="mx-auto w-full max-w-6xl space-y-6">
        <div>
          <div className="mb-2 text-xs font-semibold uppercase tracking-[0.14em] text-primary">
            账户
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-text sm:text-3xl">
            设置
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-text-muted">
            管理 AI 服务、账户和当前工作区。日常使用通常只需要完成一次配置。
          </p>
        </div>

        {error ? (
          <Notice tone="danger" title="退出登录没有完成">
            {error}
          </Notice>
        ) : null}

        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
          <section className={`${cardClass} p-5 sm:p-6`}>
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
                <Icon name="sparkles" className="h-5 w-5" />
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-base font-semibold text-text">AI 模型</h2>
                  {aiStatus === 'loading' ? (
                    <span className="text-xs text-text-muted">检查中…</span>
                  ) : aiStatus === 'ready' ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700">
                      <Icon name="check-circle" className="h-3.5 w-3.5" />
                      {aiBackend === 'api' ? '已就绪' : '已安装'}
                    </span>
                  ) : aiStatus === 'missing' ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-700">
                      <Icon name="alert" className="h-3.5 w-3.5" />
                      待配置
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full bg-surface-hover px-2 py-0.5 text-xs font-medium text-text-muted">
                      <Icon name="alert" className="h-3.5 w-3.5" />
                      请检查
                    </span>
                  )}
                </div>
                <p className="mt-1 text-sm leading-6 text-text-muted">
                  选择执行方式和模型。API 密钥只加密保存在平台中；本机工具使用自己的登录态。
                </p>
              </div>
            </div>
            <div className="mt-6">
              <ModelSettingsForm
                onSaved={(settings) => {
                  setAiBackend((settings.agent_backend || 'api').toLowerCase())
                  setAiStatus(
                    evaluateAiStatus(settings, runtimes, runtimesLoaded),
                  )
                }}
              />
            </div>
          </section>

          <div className="space-y-4">
            <section className={`${cardClass} p-5`}>
              <h2 className="text-sm font-semibold text-text">账户</h2>
              <div className="mt-4 flex items-center gap-3">
                {me?.user?.avatar_url ? (
                  <img
                    src={me.user.avatar_url}
                    alt=""
                    className="h-11 w-11 rounded-full border border-border object-cover"
                  />
                ) : (
                  <div className="flex h-11 w-11 items-center justify-center rounded-full bg-primary/10 text-primary">
                    <Icon name="user" className="h-5 w-5" />
                  </div>
                )}
                <div className="min-w-0">
                  <div className="truncate text-sm font-medium text-text">{displayName}</div>
                  <div className="truncate text-xs text-text-muted">
                    {me?.user?.login ? `GitHub · ${me.user.login}` : '已登录'}
                  </div>
                </div>
              </div>

              <dl className="mt-5 space-y-3 border-t border-border pt-4 text-sm">
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-text-muted">工作区</dt>
                  <dd className="min-w-0 truncate text-right font-medium text-text">
                    {workspaceName}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-3">
                  <dt className="text-text-muted">GitHub</dt>
                  <dd className="inline-flex items-center gap-1.5 font-medium text-text">
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${
                        me?.github.connected ? 'bg-success' : 'bg-text-muted/40'
                      }`}
                    />
                    {me?.github.connected ? '已连接' : '未连接仓库'}
                  </dd>
                </div>
              </dl>

              <div className="mt-5 space-y-2">
                <Link
                  to="/onboarding"
                  className={buttonClass('secondary', 'md', 'w-full')}
                >
                  <Icon name="refresh" className="h-4 w-4" />
                  重新检查设置
                </Link>
                <button
                  type="button"
                  className={buttonClass('ghost', 'md', 'w-full justify-start text-danger hover:text-danger')}
                  disabled={signingOut}
                  onClick={() => void handleSignOut()}
                >
                  {signingOut ? (
                    <Spinner />
                  ) : (
                    <Icon name="logout" className="h-4 w-4" />
                  )}
                  {signingOut ? '正在退出…' : '退出登录'}
                </button>
              </div>
            </section>

            <section className={`${cardClass} p-5`}>
              <div className="flex items-start gap-3">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
                  <Icon name="terminal" className="h-4 w-4" />
                </div>
                <div>
                  <h2 className="text-sm font-semibold text-text">高级工具</h2>
                  <p className="mt-1 text-xs leading-5 text-text-muted">
                    编排、审批、队列、日志和成本等专业功能集中在这里，日常使用无需关注。
                  </p>
                  <Link
                    to="/advanced"
                    className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
                  >
                    打开高级工具
                    <Icon name="arrow-right" className="h-4 w-4" />
                  </Link>
                </div>
              </div>
            </section>

          </div>
        </div>
      </div>
    </PageContainer>
  )
}
