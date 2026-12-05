declare global {
  interface Window {
    __IFB_BASENAME__?: string
  }
}

/** 控制台挂载前缀，如 `/t/acme`；根挂载为空字符串 */
export function getBasename(): string {
  const raw = window.__IFB_BASENAME__ ?? ''
  return raw.replace(/\/$/, '')
}

/** API 与页面同前缀，保证 controlplane 租户路径下联调正确 */
export function apiUrl(path: string): string {
  const base = getBasename()
  const normalized = path.startsWith('/') ? path : `/${path}`
  return `${base}${normalized}`
}
