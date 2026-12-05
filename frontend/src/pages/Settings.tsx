import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { ModelSettingsForm } from '../components/settings/ModelSettingsForm'

export function SettingsPage() {
  return (
    <>
      <Header title="设置" subtitle="租户级模型与成本偏好" />
      <PageContainer>
        <div className="max-w-xl rounded-lg border border-border bg-surface p-6">
          <h2 className="mb-4 text-base font-semibold">模型配置</h2>
          <ModelSettingsForm />
        </div>
      </PageContainer>
    </>
  )
}
