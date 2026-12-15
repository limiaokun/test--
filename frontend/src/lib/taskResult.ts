export interface ParsedTaskResult {
  text: string | null
  fields: Array<{ label: string; value: string }>
  links: Array<{ label: string; url: string }>
  files: string[]
  isJson: boolean
  raw: string
}

const TEXT_KEYS: Array<[string, string]> = [
  ['summary', '摘要'],
  ['message', '说明'],
  ['submission', '结果'],
  ['final_answer', '结果'],
  ['answer', '结果'],
  ['response', '结果'],
  ['explanation', '说明'],
  ['analysis', '分析'],
  ['result', '结果'],
  ['content', '内容'],
  ['output', '输出'],
  ['details', '详情'],
  ['description', '描述'],
]

const LINK_KEYS: Array<[string, string]> = [
  ['pr_url', '打开 Pull Request'],
  ['pull_request_url', '打开 Pull Request'],
  ['run_url', '打开运行记录'],
  ['url', '打开链接'],
]

const LIST_KEYS = ['changed_files', 'files', 'affected_paths']

function scalarText(value: unknown): string | null {
  if (typeof value === 'string') return value.trim() || null
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  return null
}

export function parseTaskResult(raw: string): ParsedTaskResult {
  const trimmed = (raw || '').trim()
  if (!trimmed) {
    return { text: null, fields: [], links: [], files: [], isJson: false, raw: '' }
  }

  let parsed: unknown
  try {
    parsed = JSON.parse(trimmed)
  } catch {
    return { text: trimmed, fields: [], links: [], files: [], isJson: false, raw: trimmed }
  }

  if (typeof parsed === 'string') {
    return {
      text: parsed.trim() || null,
      fields: [],
      links: [],
      files: [],
      isJson: true,
      raw: trimmed,
    }
  }

  if (Array.isArray(parsed)) {
    const items = parsed.map(scalarText).filter((item): item is string => Boolean(item))
    return {
      text: items.length > 0 ? items.map((item) => `• ${item}`).join('\n') : null,
      fields: [],
      links: [],
      files: [],
      isJson: true,
      raw: trimmed,
    }
  }

  if (!parsed || typeof parsed !== 'object') {
    return { text: null, fields: [], links: [], files: [], isJson: true, raw: trimmed }
  }

  const object = parsed as Record<string, unknown>
  let text: string | null = null
  for (const [key] of TEXT_KEYS) {
    const candidate = scalarText(object[key])
    if (candidate) {
      text = candidate
      break
    }
  }

  const fields: Array<{ label: string; value: string }> = []
  const links: Array<{ label: string; url: string }> = []
  const files: string[] = []

  for (const [key, label] of LINK_KEYS) {
    const candidate = scalarText(object[key])
    if (candidate && /^https?:\/\//i.test(candidate)) {
      links.push({ label, url: candidate })
    }
  }
  for (const key of LIST_KEYS) {
    const value = object[key]
    if (Array.isArray(value)) {
      for (const item of value) {
        const file = scalarText(item)
        if (file) files.push(file)
      }
    }
  }
  const tests = object.tests ?? object.test
  if (tests != null && typeof tests !== 'object') {
    const value = scalarText(tests)
    if (value) fields.push({ label: '测试', value })
  }
  const status = scalarText(object.status)
  if (status && !['success', 'succeeded', 'completed', 'ok'].includes(status.toLowerCase())) {
    fields.push({ label: '状态', value: status })
  }
  const notes = scalarText(object.notes)
  if (notes) fields.push({ label: '备注', value: notes })

  if (!text && fields.length === 0 && links.length === 0 && files.length === 0) {
    for (const [key, value] of Object.entries(object).slice(0, 10)) {
      const item = scalarText(value)
      if (item && !/token|secret|key|password/i.test(key)) {
        fields.push({ label: key, value: item })
      }
    }
  }

  return { text, fields, links, files, isJson: true, raw: trimmed }
}
