export function LoadingState({ label = '加载中…' }: { label?: string }) {
  return <div className="px-1 py-8 text-sm text-text-muted">{label}</div>
}
