import { useState } from 'react'
import { IconCheck, IconCopy } from '../Icons'
import { useToast } from '../ToastProvider'
import { Button } from '../ui'
import type { SocialPackage, SocialPlatformKey, SocialPlatformMeta } from '../../lib/api'
import { hashtagLabel } from '../../lib/format'

export const SOCIAL_PLATFORMS: Array<{ key: SocialPlatformKey; label: string; short: string }> = [
  { key: 'tiktok', label: 'TikTok', short: 'TikTok' },
  { key: 'youtube', label: 'YouTube Shorts', short: 'Shorts' },
  { key: 'facebook', label: 'Facebook Reels', short: 'Reels' },
  { key: 'instagram', label: 'Instagram', short: 'IG' },
  { key: 'x', label: 'X', short: 'X' },
]

export function formatSocialPackageText(meta: SocialPlatformMeta): string {
  const tags = (meta.hashtags ?? []).map(hashtagLabel).join(' ')
  return [meta.title, meta.caption, tags, meta.cta].filter(Boolean).join('\n\n')
}

export function getFirstAvailablePlatform(pkg?: SocialPackage | null): SocialPlatformKey {
  if (!pkg) return 'tiktok'
  for (const p of SOCIAL_PLATFORMS) {
    if (pkg[p.key]) return p.key
  }
  return 'tiktok'
}

export function SocialPackageCard({
  socialPackage,
  onCopy,
  activePlatform: controlledPlatform,
  onPlatformChange,
  compact = false,
  shortcutHint,
}: {
  socialPackage?: SocialPackage | null
  onCopy?: (message: string) => void
  activePlatform?: SocialPlatformKey
  onPlatformChange?: (platform: SocialPlatformKey) => void
  compact?: boolean
  shortcutHint?: string
}) {
  const toast = useToast()
  const [internalPlatform, setInternalPlatform] = useState<SocialPlatformKey>(() =>
    getFirstAvailablePlatform(socialPackage),
  )
  const [copiedField, setCopiedField] = useState<string | null>(null)

  const activePlatform = controlledPlatform ?? internalPlatform
  const setActivePlatform = (p: SocialPlatformKey) => {
    setInternalPlatform(p)
    onPlatformChange?.(p)
  }

  const pkg = socialPackage ?? {}
  const meta = pkg[activePlatform]

  const copyText = async (key: string, label: string, text: string) => {
    if (!text.trim()) return
    try {
      await navigator.clipboard.writeText(text)
      setCopiedField(key)
      const msg = `Đã copy ${label}`
      toast.success(msg)
      onCopy?.(msg)
      window.setTimeout(() => {
        setCopiedField((prev) => (prev === key ? null : prev))
      }, 1800)
    } catch {
      const msg = 'Không thể copy vào clipboard'
      toast.error(msg)
      onCopy?.(msg)
    }
  }

  const platformLabel =
    SOCIAL_PLATFORMS.find((p) => p.key === activePlatform)?.label ?? activePlatform.toUpperCase()

  return (
    <div className="rounded-xl border border-edge bg-deep p-3.5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-medium text-ink-dim">Gói Social 5 nền tảng</span>
        <div className="flex flex-wrap gap-1">
          {SOCIAL_PLATFORMS.map((p) => {
            const hasData = Boolean(pkg[p.key])
            const isActive = activePlatform === p.key
            return (
              <button
                key={p.key}
                type="button"
                onClick={() => setActivePlatform(p.key)}
                className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs transition-colors ${
                  isActive
                    ? 'bg-accent font-medium text-deep'
                    : hasData
                      ? 'bg-raised text-ink-dim hover:text-ink'
                      : 'bg-panel text-ink-mute'
                }`}
              >
                <span>{compact ? p.short : p.label}</span>
              </button>
            )
          })}
        </div>
      </div>

      {!meta ? (
        <p className="py-3 text-xs text-ink-mute">
          Chưa có metadata cho {platformLabel}.
        </p>
      ) : (
        <div className="space-y-2.5 text-sm">
          <div className="rounded-lg border border-edge/70 bg-panel/60 px-3 py-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] uppercase tracking-wide text-ink-mute">Tiêu đề</span>
              <button
                type="button"
                onClick={() => void copyText('title', 'Tiêu đề', meta.title || '')}
                className="inline-flex items-center gap-1 text-[11px] text-ink-dim hover:text-accent"
                title="Copy tiêu đề"
              >
                {copiedField === 'title' ? (
                  <IconCheck className="size-3.5 text-pos" />
                ) : (
                  <IconCopy className="size-3.5" />
                )}
                <span>Copy</span>
              </button>
            </div>
            <div className="mt-1 font-medium text-ink">{meta.title || '—'}</div>
          </div>

          <div className="rounded-lg border border-edge/70 bg-panel/60 px-3 py-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] uppercase tracking-wide text-ink-mute">Caption</span>
              <button
                type="button"
                onClick={() => void copyText('caption', 'Caption', meta.caption || '')}
                className="inline-flex items-center gap-1 text-[11px] text-ink-dim hover:text-accent"
                title="Copy caption"
              >
                {copiedField === 'caption' ? (
                  <IconCheck className="size-3.5 text-pos" />
                ) : (
                  <IconCopy className="size-3.5" />
                )}
                <span>Copy</span>
              </button>
            </div>
            <div
              className={`mt-1 whitespace-pre-wrap text-xs leading-relaxed text-ink-dim ${
                compact ? 'max-h-28 overflow-y-auto' : ''
              }`}
            >
              {meta.caption || '—'}
            </div>
          </div>

          {(meta.hashtags ?? []).length > 0 ? (
            <div className="rounded-lg border border-edge/70 bg-panel/60 px-3 py-2">
              <div className="mb-1.5 flex items-center justify-between gap-2">
                <span className="text-[11px] uppercase tracking-wide text-ink-mute">Hashtags</span>
                <button
                  type="button"
                  onClick={() =>
                    void copyText(
                      'hashtags',
                      'Hashtags',
                      (meta.hashtags ?? []).map(hashtagLabel).join(' '),
                    )
                  }
                  className="inline-flex items-center gap-1 text-[11px] text-ink-dim hover:text-accent"
                  title="Copy hashtags"
                >
                  {copiedField === 'hashtags' ? (
                    <IconCheck className="size-3.5 text-pos" />
                  ) : (
                    <IconCopy className="size-3.5" />
                  )}
                  <span>Copy</span>
                </button>
              </div>
              <div className="flex flex-wrap gap-1">
                {(meta.hashtags ?? []).map((tag) => (
                  <span key={tag} className="rounded bg-raised px-2 py-0.5 text-xs text-ink-dim">
                    {hashtagLabel(tag)}
                  </span>
                ))}
              </div>
            </div>
          ) : null}

          {meta.cta ? (
            <div className="rounded-lg border border-edge/70 bg-panel/60 px-3 py-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] uppercase tracking-wide text-ink-mute">CTA</span>
                <button
                  type="button"
                  onClick={() => void copyText('cta', 'CTA', meta.cta)}
                  className="inline-flex items-center gap-1 text-[11px] text-ink-dim hover:text-accent"
                  title="Copy CTA"
                >
                  {copiedField === 'cta' ? (
                    <IconCheck className="size-3.5 text-pos" />
                  ) : (
                    <IconCopy className="size-3.5" />
                  )}
                  <span>Copy</span>
                </button>
              </div>
              <div className="mt-1 text-xs text-ink-dim">{meta.cta}</div>
            </div>
          ) : null}

          {meta.thumbnail_text ? (
            <div className="flex items-center justify-between gap-2 rounded-lg border border-edge/70 bg-panel/60 px-3 py-2 text-xs">
              <div className="min-w-0">
                <span className="text-[11px] uppercase tracking-wide text-ink-mute">
                  Chữ Thumbnail:{' '}
                </span>
                <span className="font-mono text-accent">{meta.thumbnail_text}</span>
              </div>
              <button
                type="button"
                onClick={() => void copyText('thumb', 'Chữ Thumbnail', meta.thumbnail_text)}
                className="shrink-0 text-[11px] text-ink-dim hover:text-accent"
              >
                {copiedField === 'thumb' ? 'Đã copy' : 'Copy'}
              </button>
            </div>
          ) : null}

          <div className="flex justify-end pt-1">
            <Button
              size="sm"
              variant="primary"
              onClick={() =>
                void copyText('full', `trọn bộ ${platformLabel}`, formatSocialPackageText(meta))
              }
              className="inline-flex items-center gap-1.5"
            >
              {copiedField === 'full' ? (
                <IconCheck className="size-3.5" />
              ) : (
                <IconCopy className="size-3.5" />
              )}
              <span>
                {copiedField === 'full'
                  ? 'Đã copy trọn bộ!'
                  : `Copy trọn bộ ${shortcutHint ? `[${shortcutHint}]` : ''}`.trim()}
              </span>
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}

export function SocialPackageTabs(props: {
  socialPackage?: SocialPackage | null
  onCopy?: (message: string) => void
}) {
  return <SocialPackageCard {...props} />
}
