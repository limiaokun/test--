const TONES = [
  'bg-[#e8eefc] text-[#2f5fc4]',
  'bg-[#e9f4ec] text-[#24734a]',
  'bg-[#f6ecdd] text-[#8a5a18]',
  'bg-[#f1e9f8] text-[#6d4399]',
  'bg-[#f8e8e8] text-[#9b3d3d]',
]

function toneFor(name: string): string {
  let hash = 0
  for (let index = 0; index < name.length; index += 1) {
    hash = (hash * 31 + name.charCodeAt(index)) | 0
  }
  return TONES[Math.abs(hash) % TONES.length]
}

export function Avatar({
  name,
  size = 'sm',
  className = '',
}: {
  name: string
  size?: 'xs' | 'sm' | 'md' | 'lg'
  className?: string
}) {
  const initials = name.trim().slice(0, 1).toUpperCase() || '?'
  const sizes = {
    xs: 'h-5 w-5 text-[9px]',
    sm: 'h-6 w-6 text-[10px]',
    md: 'h-8 w-8 text-xs',
    lg: 'h-11 w-11 text-sm',
  }
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-full font-semibold ${toneFor(name)} ${sizes[size]} ${className}`}
      aria-hidden="true"
    >
      {initials}
    </span>
  )
}
