const FRIENDLY_MESSAGES: Record<string, string> = {
  title_required: '请填写任务标题',
  description_required: '请补充任务说明',
  invalid_project_id: '没有找到可用工作区，请先在「仓库」页重新连接仓库',
  project_not_found: '没有找到可用工作区，请先在「仓库」页重新连接仓库',
  requirement_project_mismatch: '仓库与工作区不匹配，请重新绑定仓库',
  requirement_not_found: '任务记录已不存在，请刷新后重试',
  repository_required: '请选择要处理的仓库',
  invalid_req_type: '任务类型不受支持',
  invalid_priority: '优先级不受支持',
  invalid_status: '任务状态不受支持',
  invalid_tasks: '任务内容格式不正确',
  plan_not_found: '没有找到任务计划，请重新创建',
  plan_id_required: '缺少任务计划',
  invalid_json: '请求内容格式不正确',
  invalid_payload: '填写内容格式不正确，请检查后重试',
  policy_denied: '该操作被安全策略阻止',
  not_found: '没有找到对应记录',
  artifact_not_found: '暂时没有可查看的运行产物',
  artifact_missing_file: '运行产物文件已被清理',
  instance_not_executable: '智能体当前不可执行',
  instance_not_found: '没有找到执行实例',
  assignment_not_found: '没有找到任务分配记录',
  invalid_mode: '任务类型不受支持',
  budget_exceeded: '已达到费用上限，请到设置中调整后重试',
  daily_cost_limit_exceeded: '今日费用已达上限，请明天再试或调整设置',
  rate_limited: '请求过于频繁，请稍后重试',
}

function extractMessage(error: unknown): string {
  if (error instanceof Error) return error.message
  if (typeof error === 'string') return error
  if (error && typeof error === 'object' && 'message' in error) {
    return String((error as { message?: unknown }).message || '')
  }
  return ''
}

export function friendlyError(error: unknown): string {
  const message = extractMessage(error).trim()
  if (!message) return '操作失败，请稍后再试'

  const direct = FRIENDLY_MESSAGES[message]
  if (direct) return direct

  const withoutPrefix = message.replace(/^.*?error[：:]\s*/i, '').trim()
  if (FRIENDLY_MESSAGES[withoutPrefix]) return FRIENDLY_MESSAGES[withoutPrefix]

  if (/HTTP\s*401|需要登录/.test(message)) return '登录状态已失效，请重新登录'
  if (/HTTP\s*403/.test(message)) return '当前账户没有执行该操作的权限'
  if (/HTTP\s*404/.test(message)) return '没有找到对应记录，请刷新后重试'
  if (/HTTP\s*5\d\d/.test(message)) return '服务暂时不可用，请稍后再试'
  if (/failed to fetch|networkerror|网络/i.test(message)) {
    return '无法连接服务，请检查后端是否正在运行'
  }
  if (/timeout|timed out/i.test(message)) return '请求超时，请稍后重试'
  return message.length > 180 ? `${message.slice(0, 180)}…` : message
}
