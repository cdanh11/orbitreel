export function formatDuration(seconds: number): string {
  const total = Math.round(seconds)
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
}

export function formatDateTime(isoString: string): string {
  const date = new Date(isoString)
  return date.toLocaleString('vi-VN', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function mediaOutUrl(path: string | null | undefined): string | null {
  if (!path) return null
  const normalized = path.replace(/\\/g, '/')
  const marker = '/out/'
  const index = normalized.lastIndexOf(marker)
  const relative = index !== -1
    ? normalized.slice(index + marker.length)
    : normalized.startsWith('out/')
      ? normalized.slice(4)
      : null
  if (!relative) return null
  return encodeURI(`/media/out/${relative}`)
}

export function libraryMediaUrl(path: string | null | undefined, kind: 'video' | 'audio'): string | null {
  if (!path) return null
  const normalized = path.replace(/\\/g, '/')
  const root = kind === 'video' ? 'cache/clips/' : 'assets/music/'
  const index = normalized.lastIndexOf(`/${root}`)
  const relative = index >= 0 ? normalized.slice(index + root.length + 1)
    : normalized.startsWith(root) ? normalized.slice(root.length) : null
  if (!relative || relative.split('/').some((part) => part === '..' || part === '.')) return null
  return `/media/${root}${relative.split('/').map(encodeURIComponent).join('/')}`
}

export function hashtagLabel(tag: string): string {
  return tag.startsWith('#') ? tag : `#${tag}`
}
