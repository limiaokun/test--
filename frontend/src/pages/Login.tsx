import { useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Icon } from '../components/common/Icon'
import {
  buttonClass,
  cardClass,
  Notice,
  Spinner,
} from '../components/common/ui'
import { friendlyError } from '../lib/errors'
import {
  fetchMe,
  fetchSetupStatus,
  loginUrl,
  type SetupStatus,
} from '../lib/platformApi'

const STEPS = [
  {
    icon: 'repo' as const,
    title: '连接仓库',
    description: '授权 AI 读取需要处理的项目代码',
  },
  {
    icon: 'sparkles' as const,
    title: '配置 AI',
    description: '选择你常用的模型服务，只需要配置一次',
  },
  {
    icon: 'check-circle' as const,
    title: '开始使用',
    description: '用日常语言描述问题，剩下的交给系统',
  },
]

export function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const [oauthConfigured, setOauthConfigured] = useState<boolean | null>(null)
  const [setup, setSetup] = useState<SetupStatus | null>(null)
  const [error, setError] = useState<string | null>(null)

  const state = location.state as { from?: unknown } | null
  const rawFrom = state?.from
  const from =
    typeof rawFrom === 'string' &&
    rawFrom.startsWith('/') &&
    !rawFrom.startsWith('//') &&
    rawFrom !== '/login'
      ? rawFrom
      : '/'

  useEffect(() => {
    void Promise.all([fetchMe(), fetchSetupStatus().catch(() => null)])
      .then(([me, setupStatus]) => {
        setOauthConfigured(me.oauth_configured)
        setSetup(setupStatus)
        if (me.authenticated) {
          navigate(me.onboarding.complete ? from : '/onboarding', { replace: true })
        }
      })
      .catch((err: unknown) => setError(friendlyError(err)))
  }, [from, navigate])

  const blocking = setup?.checks.filter((check) => !check.ok && check.level === 'error') ?? []
  const warnings = setup?.checks.filter((check) => !check.ok && check.level === 'warning') ?? []
  const oauthMissing =
    oauthConfigured === false || blocking.some((check) => check.id === 'oauth')
  const checkingLogin = oauthConfigured === null && !error

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-8 sm:px-6 sm:py-12">
      <div className="grid w-full max-w-5xl items-center gap-8 lg:grid-cols-[minmax(0,1fr)_430px] lg:gap-14">
        <section className="order-2 lg:order-1">
          <div className="inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1.5 text-xs font-medium text-text-muted shadow-sm">
            <span className="flex h-6 w-6 items-center justify-center rounded-full bg-primary text-white">
              <Icon name="sparkles" className="h-3.5 w-3.5" />
            </span>
            issue-fix-bot
          </div>
          <h1 className="mt-5 max-w-xl text-3xl font-semibold tracking-tight text-text sm:text-4xl">
            把问题交给 AI，
            <br className="hidden sm:block" />
            专注更重要的事。
          </h1>
          <p className="mt-4 max-w-lg text-sm leading-7 text-text-muted sm:text-base">
            连接 GitHub 仓库后，用一句话描述问题、想了解的代码或需要审查的变更。
            AI 会在后台完成分析、修改和验证。
          </p>

          <div className="mt-8 space-y-4">
            {STEPS.map((item, index) => (
              <div key={item.title} className="flex items-start gap-3">
                <div className="relative flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-border bg-surface text-primary shadow-sm">
                  <Icon name={item.icon} className="h-4 w-4" />
                  <span className="absolute -right-1.5 -top-1.5 flex h-4 w-4 items-center justify-center rounded-full bg-text text-[10px] font-semibold text-white">
                    {index + 1}
                  </span>
                </div>
                <div>
                  <div className="text-sm font-semibold text-text">{item.title}</div>
                  <div className="mt-0.5 text-xs leading-5 text-text-muted">
                    {item.description}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className={`${cardClass} order-1 p-6 sm:p-8 lg:order-2`}>
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-primary text-white shadow-lg shadow-primary/20">
            <Icon name="sparkles" className="h-5 w-5" />
          </div>
          <h2 className="mt-5 text-2xl font-semibold tracking-tight text-text">
            登录工作台
          </h2>
          <p className="mt-2 text-sm leading-6 text-text-muted">
            使用 GitHub 账户登录，继续管理仓库和处理任务。
          </p>

          {setup?.bootstrap_needed ? (
            <div className="mt-5">
              <Notice tone="info" title="首次启动">
                下一个成功登录的 GitHub 账户将成为管理员
                {setup.bootstrap_admin_logins.length
                  ? `（仅限 ${setup.bootstrap_admin_logins.join(', ')}）`
                  : ''}
                。
              </Notice>
            </div>
          ) : null}

          {error ? (
            <div className="mt-5">
              <Notice tone="danger" title="暂时无法读取登录状态">
                {error}
              </Notice>
            </div>
          ) : null}

          {blocking.length > 0 ? (
            <div className="mt-5">
              <Notice tone="danger" title="服务还需要完成配置">
                <ul className="space-y-1.5">
                  {blocking.map((item) => (
                    <li key={item.id}>
                      {item.message}
                      {item.hint ? (
                        <span className="mt-0.5 block text-xs opacity-80">{item.hint}</span>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </Notice>
            </div>
          ) : null}

          {warnings.length > 0 && blocking.length === 0 ? (
            <div className="mt-5">
              <Notice tone="warning" title="登录前请留意">
                <ul className="space-y-1">
                  {warnings.slice(0, 3).map((item) => (
                    <li key={item.id}>{item.message}</li>
                  ))}
                </ul>
              </Notice>
            </div>
          ) : null}

          {oauthMissing ? (
            <div className="mt-5">
              <Notice tone="warning" title="GitHub 登录尚未启用">
                请在服务端配置 GitHub 登录后再试。
              </Notice>
            </div>
          ) : checkingLogin ? (
            <button
              type="button"
              disabled
              className={buttonClass('primary', 'lg', 'mt-6 w-full')}
            >
              <Spinner />
              正在检查登录方式…
            </button>
          ) : (
            <a
              href={loginUrl(from)}
              className={buttonClass('primary', 'lg', 'mt-6 w-full')}
            >
              <Icon name="external" className="h-4 w-4" />
              使用 GitHub 登录
            </a>
          )}

          <p className="mt-4 text-center text-xs leading-5 text-text-muted">
            登录后，你随时可以暂停仓库的自动处理或退出登录。
          </p>
        </section>
      </div>
    </div>
  )
}
