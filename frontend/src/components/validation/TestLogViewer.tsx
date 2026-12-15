import type { ValidationLogEntry } from '../../types/platform'

const LEVEL_ZH: Record<string, string> = {
  INFO: '信息',
  WARN: '警告',
  ERROR: '错误',
  DEBUG: '调试',
}

function softenMessage(message: string): string {
  return message
    .replace(/\bRun started\b/gi, '开始运行')
    .replace(/\bRun finished status=PASSED\b/gi, '运行结束：已通过')
    .replace(/\bRun finished status=FAILED\b/gi, '运行结束：未通过')
    .replace(/\bRun finished status=CANCELLED\b/gi, '运行结束：已取消')
    .replace(/\bCase started:\b/gi, '开始用例：')
    .replace(/\bCase PASSED:\b/gi, '用例已通过：')
    .replace(/\bCase FAILED:\b/gi, '用例未通过：')
    .replace(/\bCase BLOCKED:\b/gi, '用例被阻塞：')
    .replace(/\bCancel requested\b/gi, '已请求取消')
    .replace(/\bsummary=/gi, '汇总=')
    .replace(/\bTC-SMOKE-001\b/g, '冒烟·基础计算')
    .replace(/\bTC-SMOKE-002\b/g, '冒烟·证据写入')
    .replace(/\bTC-SMOKE-003\b/g, '冒烟·数据表检查')
    .replace(/\bexecutor_not_registered:/gi, '未注册执行器：')
    .replace(/\binvalid_verify_return\b/gi, '校验返回值不合法')
    .replace(/\bCleanup warning:\b/gi, '清理时出现警告：')
}

export function TestLogViewer({ logs }: { logs: ValidationLogEntry[] }) {
  if (!logs.length) {
    return <div className="text-sm text-text-muted">暂时还没有日志</div>
  }
  return (
    <div className="max-h-[420px] overflow-auto rounded-lg border border-border bg-[#0f1115] p-3 text-xs leading-relaxed text-[#d7dde8]">
      {logs.map((log) => (
        <div
          key={log.id}
          className="whitespace-pre-wrap break-words border-b border-white/5 py-1.5 last:border-0"
        >
          <span className="text-text-muted">{log.created_at}</span>{' '}
          <span
            className={
              log.level === 'ERROR'
                ? 'text-danger'
                : log.level === 'WARN'
                  ? 'text-warning'
                  : 'text-success'
            }
          >
            [{LEVEL_ZH[log.level] || log.level}]
          </span>{' '}
          {softenMessage(log.message)}
        </div>
      ))}
    </div>
  )
}
