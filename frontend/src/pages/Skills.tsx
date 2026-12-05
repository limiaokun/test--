import { useCallback, useEffect, useState } from 'react'
import { EmptyState } from '../components/common/EmptyState'
import { ErrorState } from '../components/common/ErrorState'
import { LoadingState } from '../components/common/LoadingState'
import { Header } from '../components/layout/Header'
import { PageContainer } from '../components/layout/PageContainer'
import { useStatus } from '../hooks/StatusContext'
import {
  createSkill,
  fetchAgentTemplates,
  fetchMe,
  fetchSkillDetail,
  fetchSkills,
  fetchTemplateSkills,
  skillAction,
} from '../lib/platformApi'
import type {
  AgentTemplate,
  LoadedSkill,
  PlatformMe,
  Skill,
  SkillGrant,
  SkillVersion,
} from '../types/platform'

const DEFAULT_CONTENT = `---
name: my-skill
description: Short guidance for agents
version: 1
---
# My Skill

- Keep instructions concrete.
- Never request secrets.
`

export function SkillsPage() {
  const { data, stale, refresh } = useStatus()
  const [me, setMe] = useState<PlatformMe | null>(null)
  const [skills, setSkills] = useState<Skill[]>([])
  const [templates, setTemplates] = useState<AgentTemplate[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [versions, setVersions] = useState<SkillVersion[]>([])
  const [grants, setGrants] = useState<SkillGrant[]>([])
  const [loaded, setLoaded] = useState<LoadedSkill[]>([])
  const [templateId, setTemplateId] = useState('')
  const [slug, setSlug] = useState('custom-skill')
  const [name, setName] = useState('Custom Skill')
  const [content, setContent] = useState(DEFAULT_CONTENT)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)

  const selected = skills.find((s) => s.id === selectedId) ?? null

  const openSkill = useCallback(async (skillId: string) => {
    setSelectedId(skillId)
    setBusy('加载 Skill…')
    setError(null)
    try {
      const detail = await fetchSkillDetail(skillId)
      setVersions(detail.versions)
      setGrants(detail.grants)
      setSkills((prev) =>
        prev.map((item) => (item.id === detail.skill.id ? detail.skill : item)),
      )
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }, [])

  const reload = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const profile = await fetchMe()
      setMe(profile)
      if (!profile.authenticated) {
        setSkills([])
        setTemplates([])
        return
      }
      const [skillList, templateList] = await Promise.all([
        fetchSkills(),
        fetchAgentTemplates(true),
      ])
      setSkills(skillList)
      setTemplates(templateList)
      if (!templateId && templateList[0]) setTemplateId(templateList[0].id)
      const nextId =
        selectedId && skillList.some((s) => s.id === selectedId)
          ? selectedId
          : skillList[0]?.id ?? null
      if (nextId) await openSkill(nextId)
      else {
        setSelectedId(null)
        setVersions([])
        setGrants([])
      }
    } catch (err) {
      setError(String(err))
    } finally {
      setLoading(false)
    }
  }, [openSkill, selectedId, templateId])

  useEffect(() => {
    void reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const onCreate = async () => {
    setBusy('创建 Skill…')
    setError(null)
    try {
      const created = await createSkill({
        slug,
        name,
        content,
        publish: true,
      })
      setSkills((prev) => [created.skill, ...prev])
      await openSkill(created.skill.id)
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onToggle = async (enabled: boolean) => {
    if (!selected) return
    setBusy(enabled ? '启用…' : '禁用…')
    setError(null)
    try {
      const result = await skillAction(selected.id, enabled ? 'enable' : 'disable')
      if (result.skill) {
        setSkills((prev) =>
          prev.map((item) => (item.id === result.skill!.id ? result.skill! : item)),
        )
      }
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onGrant = async () => {
    if (!selected || !templateId) return
    setBusy('授权模板…')
    setError(null)
    try {
      await skillAction(selected.id, 'grant', { template_id: templateId })
      await openSkill(selected.id)
      setLoaded(await fetchTemplateSkills(templateId))
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  const onLoadTemplateSkills = async () => {
    if (!templateId) return
    setBusy('解析授权 Skills…')
    setError(null)
    try {
      setLoaded(await fetchTemplateSkills(templateId))
    } catch (err) {
      setError(String(err))
    } finally {
      setBusy(null)
    }
  }

  return (
    <>
      <Header
        title="Skills"
        subtitle="受控 Skill 版本、安全扫描与模板授权加载"
        generatedAt={data?.generated_at}
        operator={data?.operator}
        stale={stale}
        onRefresh={() => {
          void refresh()
          void reload()
        }}
      />
      <PageContainer>
        {error ? (
          <div className="mb-4">
            <ErrorState title="加载失败" detail={error} />
          </div>
        ) : null}
        {busy ? <p className="mb-3 text-sm text-text-muted">{busy}</p> : null}
        {!me?.authenticated ? (
          <EmptyState title="需要登录" detail="登录后可管理 Skills。" />
        ) : loading ? (
          <LoadingState label="加载 Skills…" />
        ) : (
          <div className="grid gap-6 lg:grid-cols-[300px_minmax(0,1fr)]">
            <section className="space-y-4">
              <div className="rounded-lg border border-border bg-surface p-4">
                <div className="mb-2 text-sm font-medium">新建 Skill</div>
                <input
                  className="mb-2 w-full rounded-md border border-border bg-background px-2 py-1.5 text-sm"
                  value={slug}
                  onChange={(e) => setSlug(e.target.value)}
                  placeholder="slug"
                />
                <input
                  className="mb-2 w-full rounded-md border border-border bg-background px-2 py-1.5 text-sm"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="name"
                />
                <textarea
                  className="mb-2 h-40 w-full rounded-md border border-border bg-background px-2 py-1.5 font-mono text-xs"
                  value={content}
                  onChange={(e) => setContent(e.target.value)}
                />
                <button
                  type="button"
                  disabled={!!busy}
                  onClick={() => void onCreate()}
                  className="w-full rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50"
                >
                  创建并发布
                </button>
              </div>
              <div className="rounded-lg border border-border bg-surface p-4">
                <div className="mb-2 text-sm font-medium">Skill 列表</div>
                {skills.length === 0 ? (
                  <p className="text-sm text-text-muted">暂无 Skills。</p>
                ) : (
                  <ul className="divide-y divide-border rounded-md border border-border">
                    {skills.map((s) => (
                      <li key={s.id}>
                        <button
                          type="button"
                          onClick={() => void openSkill(s.id)}
                          className={`block w-full px-3 py-2 text-left text-sm hover:bg-surface-hover ${
                            selectedId === s.id ? 'bg-surface-hover' : ''
                          }`}
                        >
                          <div className="font-medium">
                            {s.name}
                            {!s.enabled ? ' · disabled' : ''}
                            {s.builtin ? ' · builtin' : ''}
                          </div>
                          <div className="mt-0.5 font-mono text-xs text-text-muted">
                            {s.slug}
                          </div>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </section>

            <section className="space-y-4">
              {!selected ? (
                <EmptyState title="选择一个 Skill" detail="查看版本、扫描结果与授权。" />
              ) : (
                <div className="rounded-lg border border-border bg-surface p-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h2 className="text-lg font-semibold">{selected.name}</h2>
                      <p className="mt-1 text-sm text-text-muted">
                        {selected.slug} · {selected.source}
                      </p>
                      <p className="mt-1 text-xs text-text-muted">
                        {selected.description || '—'}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={!!busy}
                        onClick={() => void onToggle(!selected.enabled)}
                        className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                      >
                        {selected.enabled ? '禁用' : '启用'}
                      </button>
                    </div>
                  </div>

                  <div className="mt-4">
                    <div className="mb-2 text-sm font-medium">版本</div>
                    <ul className="divide-y divide-border rounded-md border border-border">
                      {versions.map((v) => (
                        <li key={v.id} className="px-3 py-2 text-sm">
                          <div className="font-medium">
                            v{v.version_no} · {v.status} · scan={v.scan_status}
                          </div>
                          <div className="mt-1 font-mono text-xs text-text-muted">
                            {v.checksum.slice(0, 12)}… · {v.scan_notes || '—'}
                          </div>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div className="mt-4">
                    <div className="mb-2 text-sm font-medium">授权到模板</div>
                    <div className="mb-2 flex flex-wrap gap-2">
                      <select
                        className="rounded-md border border-border bg-background px-2 py-1.5 text-sm"
                        value={templateId}
                        onChange={(e) => setTemplateId(e.target.value)}
                      >
                        <option value="">选择模板…</option>
                        {templates.map((t) => (
                          <option key={t.id} value={t.id}>
                            {t.role} · {t.name}
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        disabled={!!busy || !templateId}
                        onClick={() => void onGrant()}
                        className="rounded-md bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50"
                      >
                        授权
                      </button>
                      <button
                        type="button"
                        disabled={!!busy || !templateId}
                        onClick={() => void onLoadTemplateSkills()}
                        className="rounded-md border border-border px-3 py-1.5 text-sm hover:bg-surface-hover disabled:opacity-50"
                      >
                        查看可加载
                      </button>
                    </div>
                    <ul className="divide-y divide-border rounded-md border border-border">
                      {grants.length === 0 ? (
                        <li className="px-3 py-2 text-sm text-text-muted">暂无授权。</li>
                      ) : (
                        grants.map((g) => (
                          <li key={g.id} className="px-3 py-2 text-sm">
                            template={g.template_id || '(tenant-wide)'}
                          </li>
                        ))
                      )}
                    </ul>
                  </div>

                  {loaded.length > 0 ? (
                    <div className="mt-4">
                      <div className="mb-2 text-sm font-medium">模板可加载 Skills</div>
                      <ul className="divide-y divide-border rounded-md border border-border">
                        {loaded.map((item) => (
                          <li key={item.skill.id} className="px-3 py-2 text-sm">
                            {item.skill.slug} · v{item.version.version_no} ·{' '}
                            {item.version.status}
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </div>
              )}
            </section>
          </div>
        )}
      </PageContainer>
    </>
  )
}
