import { Link } from 'react-router-dom'
import { Icon } from '../components/common/Icon'
import {
  buttonClass,
  cardClass,
  Notice,
  PageHeading,
} from '../components/common/ui'
import { PageContainer } from '../components/layout/PageContainer'
import { ADVANCED_NAV_GROUPS } from '../lib/navigation'

export function AdvancedPage() {
  return (
    <PageContainer>
      <div className="mx-auto w-full max-w-6xl space-y-7">
        <PageHeading
          eyebrow="高级工具"
          title="专业功能"
          description="这里保留完整的规划、编排、验证、监控和治理能力。日常使用只需要首页、任务、仓库和设置，不必进入这里。"
          actions={
            <Link to="/" className={buttonClass('secondary')}>
              <Icon name="arrow-left" className="h-4 w-4" />
              返回首页
            </Link>
          }
        />

        <Notice tone="info" title="按需使用">
          这些页面面向排查问题或管理复杂任务。普通创建任务时，系统会自动完成需求、计划和调度，
          不需要手动操作下面的流程。
        </Notice>

        <div className="space-y-7">
          {ADVANCED_NAV_GROUPS.map((group) => (
            <section key={group.title}>
              <div className="mb-3 flex items-center gap-2">
                <h2 className="text-sm font-semibold text-text">{group.title}</h2>
                <span className="text-xs text-text-muted">
                  {group.items.length} 项
                </span>
              </div>
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                {group.items.map((item) => (
                  <Link
                    key={item.to}
                    to={item.to}
                    className={`${cardClass} group flex min-h-32 flex-col p-5 transition duration-200 hover:-translate-y-0.5 hover:border-primary/25 hover:shadow-md`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary/[0.08] text-primary">
                        <Icon name={item.icon} className="h-5 w-5" />
                      </div>
                      <Icon
                        name="chevron-right"
                        className="mt-1 h-4 w-4 text-text-muted/50 transition group-hover:translate-x-0.5 group-hover:text-primary"
                      />
                    </div>
                    <h3 className="mt-4 text-sm font-semibold text-text group-hover:text-primary">
                      {item.label}
                    </h3>
                    <p className="mt-1.5 text-xs leading-5 text-text-muted">
                      {item.description}
                    </p>
                  </Link>
                ))}
              </div>
            </section>
          ))}
        </div>
      </div>
    </PageContainer>
  )
}
