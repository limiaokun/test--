import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ModelSettingsForm } from '../components/settings/ModelSettingsForm'
import {
  bindRepository,
  fetchAvailableRepos,
  fetchMe,
  loginUrl,
} from '../lib/platformApi'
import type { AvailableRepository, PlatformMe } from '../types/platform'

type Step = 'welcome' | 'app' | 'repos' | 'model'

export function OnboardingPage() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [step, setStep] = useState<Step>('welcome')
  const [available, setAvailable] = useState<AvailableRepository[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const refresh = async () => {
    const next = await fetchMe()
    setMe(next)
    return next
  }

  useEffect(() => {
    void refresh()
      .then((next) => {
        if (!next.authenticated) return
        const forced = params.get('step')
        if (forced === 'repos' || forced === 'app' || forced === 'model' || forced === 'welcome') {
          setStep(forced)
          return
        }
        if (next.onboarding.needs_app) setStep('app')
        else if (next.onboarding.needs_repo) setStep('repos')
        else if (next.onboarding.complete) setStep('model')
        else setStep('welcome')
      })
      .catch((err) => setError(String(err)))
  }, [params])

  useEffect(() => {
    if (step !== 'repos' || !me?.authenticated) return
    setBusy('加载可绑定仓库…')
    void fetchAvailableRepos()
      .then(setAvailable)
      .catch((err) => setError(String(err)))
      .finally(() => setBusy(null))
  }, [step, me?.authenticated])

  const steps = useMemo(
    () => [
      { id: 'welcome' as const, label: '欢迎' },
      { id: 'app' as const, label: '连接 App' },
      { id: 'repos' as const, label: '选择仓库' },
      { id: 'model' as const, label: '模型配置' },
    ],
    [],
  )

  if (me && !me.authenticated) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-bg px-4">
        <div className="max-w-md rounded-lg border border-border bg-surface p-8">
          <h1 className="text-xl font-semibold">请先登录</h1>
          <a
            href={loginUrl('/onboarding')}
            className="mt-4 inline-flex h-10 items-center rounded bg-primary px-4 text-sm text-white"
          >
            使用 GitHub 登录
          </a>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-bg px-4 py-10 text-text">
      <div className="mx-auto max-w-3xl">
        <div className="mb-8 flex items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold">开始使用</h1>
            <p className="mt-1 text-sm text-text-muted">
              {me?.user ? `你好，${me.user.login}` : '加载中…'}
            </p>
          </div>
          <Link to="/dashboard" className="text-sm text-primary hover:underline">
            进入控制台
          </Link>
        </div>

        <ol className="mb-6 flex flex-wrap gap-2">
          {steps.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => setStep(item.id)}
                className={`h-9 rounded border px-3 text-sm ${
                  step === item.id
                    ? 'border-primary bg-primary/15 text-text'
                    : 'border-border text-text-muted hover:bg-surface-hover'
                }`}
              >
                {item.label}
              </button>
            </li>
          ))}
        </ol>

        {error ? <p className="mb-4 text-sm text-danger">{error}</p> : null}
        {busy ? <p className="mb-4 text-sm text-text-muted">{busy}</p> : null}

        <div className="rounded-lg border border-border bg-surface p-6">
          {step === 'welcome' ? (
            <div>
              <h2 className="text-lg font-semibold">欢迎</h2>
              <p className="mt-2 text-sm text-text-muted">
                接下来会连接 GitHub App、选择要自动修复的仓库，并预留模型配置。
              </p>
              <button
                type="button"
                className="mt-6 h-10 rounded bg-primary px-4 text-sm text-white"
                onClick={() => setStep('app')}
              >
                继续
              </button>
            </div>
          ) : null}

          {step === 'app' ? (
            <div>
              <h2 className="text-lg font-semibold">连接 GitHub App</h2>
              <p className="mt-2 text-sm text-text-muted">
                OAuth 只负责登录；仓库权限来自 GitHub App 安装。
              </p>
              {me?.github.connected ? (
                <p className="mt-4 text-sm text-success">
                  已连接 {me.github.installations.length} 个 Installation。
                </p>
              ) : me?.github.app_install_url ? (
                <a
                  href={me.github.app_install_url}
                  className="mt-6 inline-flex h-10 items-center rounded bg-primary px-4 text-sm text-white"
                >
                  安装 / 授权 GitHub App
                </a>
              ) : (
                <p className="mt-4 text-sm text-warning">
                  未配置 ISSUE_FIX_BOT_APP_SLUG，无法生成安装链接。可在 GitHub 安装后访问
                  `/api/github/installation/callback?installation_id=…` 登记。
                </p>
              )}
              <div className="mt-6 flex gap-2">
                <button
                  type="button"
                  className="h-9 rounded border border-border px-3 text-sm"
                  onClick={() => void refresh().then(() => setStep('repos'))}
                >
                  已安装，下一步
                </button>
              </div>
            </div>
          ) : null}

          {step === 'repos' ? (
            <div>
              <h2 className="text-lg font-semibold">选择仓库</h2>
              <p className="mt-2 text-sm text-text-muted">从 Installation 可见仓库中绑定到当前租户。</p>
              <ul className="mt-4 space-y-2">
                {available
                  .filter((item) => item.full_name && item.installation_id)
                  .map((item) => (
                    <li
                      key={`${item.installation_id}-${item.full_name}`}
                      className="flex items-center justify-between gap-3 rounded border border-border px-3 py-2 text-sm"
                    >
                      <div>
                        <div className="font-medium">{item.full_name}</div>
                        <div className="text-xs text-text-muted">
                          {item.private ? '私有' : '公开'} · installation {item.installation_id}
                        </div>
                      </div>
                      <button
                        type="button"
                        className="h-9 rounded border border-border px-3 text-xs hover:bg-surface-hover"
                        onClick={() => {
                          setBusy('绑定中…')
                          void bindRepository({
                            full_name: item.full_name!,
                            installation_id: item.installation_id!,
                            private: item.private,
                            default_branch: item.default_branch,
                          })
                            .then(() => refresh())
                            .catch((err) => setError(String(err)))
                            .finally(() => setBusy(null))
                        }}
                      >
                        绑定
                      </button>
                    </li>
                  ))}
              </ul>
              {(me?.repositories.length || 0) > 0 ? (
                <p className="mt-4 text-sm text-success">已绑定 {me?.repositories.length} 个仓库。</p>
              ) : null}
              <button
                type="button"
                className="mt-6 h-10 rounded bg-primary px-4 text-sm text-white"
                onClick={() => setStep('model')}
              >
                下一步
              </button>
            </div>
          ) : null}

          {step === 'model' ? (
            <div>
              <h2 className="text-lg font-semibold">模型配置</h2>
              <p className="mt-2 mb-4 text-sm text-text-muted">
                保存后，新入队任务会把主模型写入 client_payload；也可稍后在「设置」中修改。
              </p>
              <ModelSettingsForm
                submitLabel="保存并进入仪表盘"
                onSaved={() => navigate('/dashboard')}
              />
              <button
                type="button"
                className="mt-4 h-9 text-sm text-text-muted hover:underline"
                onClick={() => navigate('/dashboard')}
              >
                跳过，稍后配置
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  )
}
