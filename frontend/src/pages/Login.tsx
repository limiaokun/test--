import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { fetchMe, fetchSetupStatus, loginUrl, type SetupStatus } from '../lib/platformApi'

export function LoginPage() {
  const navigate = useNavigate()
  const [oauthConfigured, setOauthConfigured] = useState<boolean | null>(null)
  const [setup, setSetup] = useState<SetupStatus | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    void Promise.all([fetchMe(), fetchSetupStatus().catch(() => null)])
      .then(([me, setupStatus]) => {
        setOauthConfigured(me.oauth_configured)
        setSetup(setupStatus)
        if (me.authenticated) {
          navigate(me.onboarding.complete ? '/dashboard' : '/onboarding', { replace: true })
        }
      })
      .catch((err) => setError(String(err)))
  }, [navigate])

  const blocking = setup?.checks.filter((c) => !c.ok && c.level === 'error') ?? []
  const warnings = setup?.checks.filter((c) => !c.ok && c.level === 'warning') ?? []

  return (
    <div className="flex min-h-screen items-center justify-center bg-bg px-4">
      <div className="w-full max-w-md rounded-lg border border-border bg-surface p-8">
        <h1 className="text-2xl font-semibold tracking-tight">登录 issue-fix-bot</h1>
        <p className="mt-2 text-sm text-text-muted">
          使用 GitHub OAuth 登录后，再安装 GitHub App 并绑定仓库。
        </p>
        {setup?.bootstrap_needed ? (
          <p className="mt-4 rounded border border-border bg-background px-3 py-2 text-sm text-text-muted">
            首次启动：下一个成功登录的 GitHub 账号将成为管理员
            {setup.bootstrap_admin_logins.length
              ? `（仅限 ${setup.bootstrap_admin_logins.join(', ')}）`
              : ''}
            。
          </p>
        ) : null}
        {error ? <p className="mt-4 text-sm text-danger">{error}</p> : null}
        {blocking.length > 0 ? (
          <ul className="mt-4 space-y-2 rounded border border-danger/40 bg-danger/10 px-3 py-2 text-sm text-danger">
            {blocking.map((item) => (
              <li key={item.id}>
                {item.message}
                {item.hint ? <span className="block text-xs opacity-80">{item.hint}</span> : null}
              </li>
            ))}
          </ul>
        ) : null}
        {warnings.length > 0 && blocking.length === 0 ? (
          <ul className="mt-4 space-y-1 rounded border border-warning/40 bg-warning/10 px-3 py-2 text-sm text-warning">
            {warnings.slice(0, 3).map((item) => (
              <li key={item.id}>{item.message}</li>
            ))}
          </ul>
        ) : null}
        {oauthConfigured === false || blocking.some((c) => c.id === 'oauth') ? (
          <p className="mt-4 rounded border border-warning/40 bg-warning/10 px-3 py-2 text-sm text-warning">
            未配置 OAuth。请设置 ISSUE_FIX_BOT_OAUTH_CLIENT_ID / SECRET。
          </p>
        ) : (
          <a
            href={loginUrl('/onboarding')}
            className="mt-6 inline-flex h-10 items-center justify-center rounded bg-primary px-4 text-sm font-medium text-white hover:bg-primary/90"
          >
            使用 GitHub 登录
          </a>
        )}
        <div className="mt-6 text-sm text-text-muted">
          <Link to="/dashboard" className="text-primary hover:underline">
            跳过，进入运维仪表盘
          </Link>
        </div>
      </div>
    </div>
  )
}
