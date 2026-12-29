import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { CommandPalette } from './components/CommandPalette'
import { FrameGlyph } from './components/FrameMark'
import {
  IconCalendar,
  IconCaption,
  IconChart,
  IconEye,
  IconEyeOff,
  IconFilm,
  IconFlame,
  IconFolder,
  IconLayers,
  IconMessage,
  IconMusic,
  IconRadar,
  IconSearch,
  IconSliders,
  IconSparkles,
  IconWrench,
} from './components/Icons'
import { useStealth } from './components/StealthContext'
import { Badge, Kbd, type BadgeTone } from './components/ui'
import { getAdminSummary, getMcnOverview, type AdminSummary, type McnFleetChannel } from './lib/api'
import { AnimationFactoryPage } from './pages/AnimationFactoryPage'
import { AnalyticsPage } from './pages/AnalyticsPage'
import { AutomationPage } from './pages/AutomationPage'
import { CaptionsPage } from './pages/CaptionsPage'
import { ChannelsPage } from './pages/ChannelsPage'
import { ClipsPage } from './pages/ClipsPage'
import { CommentsPage } from './pages/CommentsPage'
import { DashboardPage } from './pages/DashboardPage'
import { FactoryPage } from './pages/FactoryPage'
import { MusicPage } from './pages/MusicPage'
import { OutputsPage } from './pages/OutputsPage'
import { SchedulePage } from './pages/SchedulePage'
import { SettingsPage } from './pages/SettingsPage'
import { StudioPage } from './pages/StudioPage'
import { TrackerPage } from './pages/TrackerPage'
import { TrendsPage } from './pages/TrendsPage'

interface NavItemConfig {
  to: string
  label: string
  icon: ReactNode
  end?: boolean
  badgeKey?: keyof AdminSummary
  badgeTone?: BadgeTone
}

interface NavGroupConfig {
  label: string
  items: NavItemConfig[]
}

interface FleetMiniItem {
  id: number
  name: string
  fleetCode: string
  region: string
  views: number
  subs: number
}

const GROUPS: NavGroupConfig[] = [
  {
    label: 'Xưởng Hoạt Hình · Mục tiêu chính',
    items: [
      { to: '/', label: 'Xưởng Hoạt Hình', icon: <IconSparkles size={16} />, end: true, badgeKey: 'running_count', badgeTone: 'violet' },
      { to: '/automation', label: 'Lịch tự động', icon: <IconCalendar size={16} />, badgeKey: 'active_rules_count', badgeTone: 'emerald' },
      { to: '/outputs', label: 'Thành phẩm & Drive', icon: <IconFilm size={16} /> },
      { to: '/tracker', label: 'Theo dõi Kênh & Views', icon: <IconRadar size={16} /> },
      { to: '/analytics', label: 'Phân tích & YPP', icon: <IconChart size={16} /> },
    ],
  },
  {
    label: 'Kênh & Vận hành',
    items: [
      { to: '/fleet', label: 'Tổng quan Fleet', icon: <IconRadar size={16} />, badgeKey: 'pending_review_count', badgeTone: 'amber' },
      { to: '/comments', label: 'Bình luận AI', icon: <IconMessage size={16} /> },
      { to: '/settings', label: 'Cài đặt & OAuth', icon: <IconSliders size={16} /> },
    ],
  },
]

const ARCHIVE_ITEMS: NavItemConfig[] = [
  { to: '/studio', label: 'Studio Đa Engine - Phụ', icon: <IconSparkles size={15} /> },
  { to: '/channels', label: 'Kênh (Phase 6)', icon: <IconLayers size={15} /> },
  { to: '/trends', label: 'Trends cũ', icon: <IconFlame size={15} /> },
  { to: '/clips', label: 'Clip kho', icon: <IconFolder size={15} /> },
  { to: '/music', label: 'Nhạc nền', icon: <IconMusic size={15} /> },
  { to: '/captions', label: 'Caption cũ', icon: <IconCaption size={15} /> },
  { to: '/factory', label: 'Xưởng thủ công', icon: <IconWrench size={15} /> },
]

function navClass(active: boolean) {
  return [
    'flex h-8.5 items-center justify-between gap-2 rounded-lg px-2.5 text-[13px] transition-colors duration-150',
    active ? 'bg-raised font-medium text-ink' : 'text-ink-dim hover:bg-panel hover:text-ink',
  ].join(' ')
}

function formatCompact(value: number): string {
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`
  if (value >= 1_000) return `${(value / 1_000).toFixed(1)}K`
  return String(value)
}

function marketTone(region: string): BadgeTone {
  if (region === 'US') return 'violet'
  if (region === 'JP') return 'amber'
  if (region === 'VN') return 'emerald'
  return 'neutral'
}

export default function App() {
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [archiveNavOpen, setArchiveNavOpen] = useState(false)
  const [summary, setSummary] = useState<AdminSummary | null>(null)
  const [fleet, setFleet] = useState<FleetMiniItem[]>([])
  const [apiLive, setApiLive] = useState(true)
  const { stealth, toggleStealth, maskChannel } = useStealth()

  useEffect(() => {
    let active = true
    const loadSummary = async () => {
      try {
        const data = await getAdminSummary()
        if (active) {
          setSummary(data)
          setApiLive(true)
        }
      } catch {
        if (active) setApiLive(false)
      }
    }
    void loadSummary()
    const timer = window.setInterval(() => {
      void loadSummary()
    }, 20000)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [])

  useEffect(() => {
    let active = true
    const loadFleet = async () => {
      try {
        const data = await getMcnOverview()
        if (active && Array.isArray(data.fleet)) {
          setFleet(
            data.fleet.map((ch: McnFleetChannel, idx: number) => ({
              id: ch.channel_id ?? ch.id ?? idx + 1,
              name: ch.name,
              fleetCode: ch.fleet_code || '',
              region: (ch.market_region || 'VN').toUpperCase(),
              views: ch.total_views ?? 0,
              subs: ch.subscribers ?? 0,
            })),
          )
        }
      } catch {
        // Silent fallback when MCN overview is not yet available
      }
    }
    void loadFleet()
    const timer = window.setInterval(() => {
      void loadFleet()
    }, 25000)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [])

  return (
    <div className="flex h-full bg-surface text-ink">
      <aside className="flex w-64 shrink-0 flex-col border-r border-edge bg-deep">
        <div className="flex h-14 items-center gap-2.5 px-4">
          <FrameGlyph className="text-accent" />
          <div className="min-w-0">
            <div className="truncate text-[15px] leading-tight font-medium tracking-tight text-ink">OrbitReel</div>
            <div className="truncate font-mono text-[9px] tracking-[0.12em] text-ink-mute uppercase">
              US · JP ASMR ENGINE v5
            </div>
          </div>
        </div>

        <div className="px-3 pb-2">
          <button
            type="button"
            onClick={() => setPaletteOpen(true)}
            className="flex h-9 w-full items-center justify-between rounded-lg border border-edge bg-panel px-2.5 text-xs text-ink-dim transition-colors hover:border-ink-mute hover:text-ink"
          >
            <span className="flex items-center gap-2">
              <IconSearch size={14} className="text-ink-mute" />
              <span>Tìm nhanh...</span>
            </span>
            <Kbd>Ctrl+K</Kbd>
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 pb-3">
          {GROUPS.map((group) => (
            <div key={group.label}>
              <div className="mt-4 mb-1 px-2.5 text-[10px] font-medium tracking-wider text-ink-mute uppercase">
                {group.label}
              </div>
              <div className="space-y-0.5">
                {group.items.map((item) => {
                  const count = item.badgeKey && summary ? summary[item.badgeKey] : 0
                  return (
                    <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => navClass(isActive)}>
                      <span className="flex min-w-0 items-center gap-2.5">
                        <span className="text-ink-mute">{item.icon}</span>
                        <span className="truncate">{item.label}</span>
                      </span>
                      {count > 0 ? (
                        <Badge tone={item.badgeTone ?? 'neutral'} className="px-1.5 py-0 font-mono text-[10px] tabular-nums">
                          {count}
                        </Badge>
                      ) : null}
                    </NavLink>
                  )
                })}
              </div>
            </div>
          ))}

          {fleet.length > 0 ? (
            <div className="mt-5 border-t border-edge/70 pt-3">
              <div className="mb-1.5 flex items-center justify-between px-2.5">
                <span className="text-[10px] font-medium tracking-wider text-ink-mute uppercase">Đội hình Live</span>
                <button
                  type="button"
                  onClick={toggleStealth}
                  title={stealth ? 'Tắt chế độ ẩn danh' : 'Bật chế độ ẩn danh (Stealth)'}
                  className="rounded p-1 text-ink-mute transition-colors hover:bg-panel hover:text-ink"
                >
                  {stealth ? <IconEyeOff size={13} className="text-accent" /> : <IconEye size={13} />}
                </button>
              </div>
              <div className="space-y-1">
                {fleet.map((ch, idx) => (
                  <NavLink
                    key={ch.id}
                    to="/analytics"
                    className="flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-xs transition-colors hover:bg-panel"
                  >
                    <div className="flex min-w-0 items-center gap-1.5">
                      {ch.fleetCode ? (
                        <Badge tone="neutral" className="shrink-0 px-1 py-0 font-mono text-[9px]">
                          {ch.fleetCode}
                        </Badge>
                      ) : null}
                      <Badge tone={marketTone(ch.region)} className="shrink-0 px-1 py-0 font-mono text-[9px]">
                        {ch.region}
                      </Badge>
                      <span className="truncate text-ink-dim">
                        {maskChannel(ch.name, ch.fleetCode || undefined, idx)}
                      </span>
                    </div>
                    <span className="shrink-0 font-mono text-[10px] text-ink-mute tabular-nums">
                      {formatCompact(ch.views)} · {formatCompact(ch.subs)}
                    </span>
                  </NavLink>
                ))}
              </div>
            </div>
          ) : null}

          <div className="mt-4 border-t border-edge/60 pt-2">
            <button
              type="button"
              onClick={() => setArchiveNavOpen((v) => !v)}
              className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-[11px] text-ink-mute transition-colors hover:bg-panel hover:text-ink-dim"
            >
              <span>Công cụ phụ · ASMR / Veo / Cũ</span>
              <span className="font-mono">{archiveNavOpen ? '−' : '+'}</span>
            </button>
            {archiveNavOpen ? (
              <div className="mt-1 space-y-0.5">
                {ARCHIVE_ITEMS.map((item) => (
                  <NavLink key={item.to} to={item.to} className={({ isActive }) => navClass(isActive)}>
                    <span className="flex min-w-0 items-center gap-2">
                      <span className="text-ink-mute">{item.icon}</span>
                      <span className="truncate">{item.label}</span>
                    </span>
                  </NavLink>
                ))}
              </div>
            ) : null}
          </div>
        </nav>

        <div className="flex h-11 items-center justify-between border-t border-edge px-3.5 font-mono text-[10px] text-ink-mute">
          <span>v5.0 · 2-Channel ASMR</span>
          <span className="flex items-center gap-1.5 text-ink-dim">
            <span className={`size-1.5 rounded-full ${apiLive ? 'bg-pos' : 'bg-neg'}`} />
            <span>API Live :8000</span>
          </span>
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto bg-surface">
        <Routes>
          <Route path="/" element={<AnimationFactoryPage />} />
          <Route path="/fleet" element={<DashboardPage />} />
          <Route path="/studio" element={<StudioPage />} />
          <Route path="/comments" element={<CommentsPage />} />
          <Route path="/analytics" element={<AnalyticsPage />} />
          <Route path="/tracker" element={<TrackerPage />} />
          <Route path="/outputs" element={<OutputsPage />} />
          <Route path="/automation" element={<AutomationPage />} />
          <Route path="/trends" element={<TrendsPage />} />
          <Route path="/channels" element={<ChannelsPage />} />
          <Route path="/clips" element={<ClipsPage />} />
          <Route path="/music" element={<MusicPage />} />
          <Route path="/captions" element={<CaptionsPage />} />
          <Route path="/factory" element={<FactoryPage />} />
          <Route path="/schedule" element={<SchedulePage />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Routes>
      </main>

      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
    </div>
  )
}
