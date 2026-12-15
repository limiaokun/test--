/** 验证中心展示用中文文案（接口仍用英文枚举）。 */

const STATUS_ZH: Record<string, string> = {
  PASSED: '已通过',
  FAILED: '未通过',
  BLOCKED: '被阻塞',
  RUNNING: '进行中',
  QUEUED: '排队中',
  CANCELLED: '已取消',
  TIMEOUT: '已超时',
  SKIPPED: '已跳过',
  NOT_RUN: '未运行',
}

const RUN_TYPE_ZH: Record<string, string> = {
  CASE: '单用例',
  SUITE: '套件',
  E2E: '端到端',
}

const CATEGORY_ZH: Record<string, string> = {
  infrastructure: '基础设施',
  policy: '安全策略',
  sandbox: '沙箱',
  patch: '补丁交付',
  workflow: '工作流',
  orchestration: '编排',
  agent: 'Agent',
  e2e: '端到端',
  general: '通用',
}

const TEST_TYPE_ZH: Record<string, string> = {
  unit: '单元测试',
  integration: '集成测试',
  security: '安全测试',
  e2e: '端到端测试',
}

const EVIDENCE_ZH: Record<string, string> = {
  LOG: '日志',
  PATCH: '补丁',
  GIT_DIFF: '代码差异',
  CONTAINER_INFO: '容器信息',
  TEST_REPORT: '测试报告',
  API_RESPONSE: '接口响应',
  DB_SNAPSHOT: '数据库快照',
  SCREENSHOT: '截图',
  DELIVERY_INFO: '交付信息',
}

const ERROR_ZH: Record<string, string> = {
  unauthorized: '尚未登录，请先登录后再查看',
  login_required: '需要登录后才能使用验证中心',
  suite_not_found: '找不到该测试套件',
  case_not_found: '找不到该测试用例',
  run_not_found: '找不到该次运行记录',
  run_not_cancellable: '当前状态无法取消',
  invalid_run_type: '运行类型不正确',
  case_id_required: '请选择要运行的用例',
  suite_id_required: '请选择要运行的套件',
  environment_not_found: '找不到该测试环境',
  environment_unavailable: '测试环境不可用',
  'Failed to fetch': '网络异常，暂时连不上服务',
}

export function formatValidationStatus(status?: string | null): string {
  if (!status) return '未知'
  const key = String(status).toUpperCase()
  return STATUS_ZH[key] ?? status
}

export function formatRunType(runType?: string | null): string {
  if (!runType) return '—'
  const key = String(runType).toUpperCase()
  return RUN_TYPE_ZH[key] ?? runType
}

export function formatCategory(category?: string | null): string {
  if (!category) return '—'
  return CATEGORY_ZH[category.toLowerCase()] ?? category
}

export function formatTestType(testType?: string | null): string {
  if (!testType) return '—'
  return TEST_TYPE_ZH[testType.toLowerCase()] ?? testType
}

export function formatEvidenceType(evidenceType?: string | null): string {
  if (!evidenceType) return '—'
  return EVIDENCE_ZH[evidenceType.toUpperCase()] ?? evidenceType
}

export function formatPriority(priority?: string | null): string {
  if (!priority) return '—'
  const map: Record<string, string> = {
    P0: '最高优先',
    P1: '高优先',
    P2: '普通',
    P3: '低优先',
  }
  return map[priority.toUpperCase()] ?? priority
}

export function friendlyApiError(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err || '')
  if (!raw) return '出了点问题，请稍后重试'
  if (ERROR_ZH[raw]) return ERROR_ZH[raw]
  for (const [key, zh] of Object.entries(ERROR_ZH)) {
    if (raw.toLowerCase().includes(key.toLowerCase())) return zh
  }
  // 隐藏生硬英文技术码
  if (/^[a-z0-9_]+$/i.test(raw)) return `操作失败（${raw}）`
  return raw
}

export function formatRecentWindow(window?: string | null): string {
  if (!window) return '最近结果'
  if (window === 'last_20_finished_runs') return '按最近 20 次已完成运行统计'
  return window
}

export function formatAssertionName(name?: string | null): string {
  if (!name) return '检查项'
  const map: Record<string, string> = {
    arithmetic_identity: '基础计算正确',
    evidence_file_written: '证据文件已写入',
    validation_tables_present: '验证数据表已就绪',
    intentional_fail: '故意失败断言',
    cancel_demo_completed: '取消演示跑完',
    timeout_demo_completed: '超时演示跑完',
  }
  return map[name] ?? name
}
