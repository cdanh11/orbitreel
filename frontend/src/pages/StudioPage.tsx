import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { IconInbox, IconRadar, IconRefresh, IconSparkles } from '../components/Icons'
import { PageShell } from '../components/PageShell'
import { SatisfyingReviewCard } from '../components/SatisfyingReviewCard'
import { useToast } from '../components/ToastProvider'
import { ExperimentBuilderPanel } from '../components/studio/ExperimentBuilderPanel'
import { ReviewQueuePanel } from '../components/studio/ReviewQueuePanel'
import { StudioCreateForm } from '../components/studio/StudioCreateForm'
import { StudioProjectDetail } from '../components/studio/StudioProjectDetail'
import { StudioProjectList } from '../components/studio/StudioProjectList'
import {
  ACTIVE_STATUSES,
  type InspectorTab,
  type NotifyFn,
} from '../components/studio/studioHelpers'
import { Badge, Button, Select, TextInput } from '../components/ui'
import {
  approveProject,
  deleteProject,
  fetchWeeklyFormatReport,
  getFlowStatus,
  getProject,
  ingestHunterSignal,
  intakeHunterBrief,
  listChannels,
  listEditorialAudits,
  listProjects,
  produceSatisfyingProject,
  rejectProject,
  scanInboxProjects,
  selectProjectPackage,
  type Channel,
  type EditorialAuditItem,
  type FlowStatus,
  type ProductionProject,
  type WeeklyFormatReport,
} from '../lib/api'

export { SocialPackageTabs } from '../components/studio/SocialPackageCard'

export function StudioPage() {
  const toast = useToast()
  const [searchParams, setSearchParams] = useSearchParams()
  const requestedId = Number(searchParams.get('id') || 0)

  const [channels, setChannels] = useState<Channel[]>([])
  const [projects, setProjects] = useState<ProductionProject[]>([])
  const [audits, setAudits] = useState<EditorialAuditItem[]>([])
  const [selected, setSelected] = useState<ProductionProject | null>(null)
  const [loading, setLoading] = useState(true)
  const [flowStatus, setFlowStatus] = useState<FlowStatus | null>(null)

  const [drawerOpen, setDrawerOpen] = useState(true)
  const [showLegacyTabs, setShowLegacyTabs] = useState(false)
  const [scanningInbox, setScanningInbox] = useState(false)
  const [producingSatisfying, setProducingSatisfying] = useState(false)
  const [loadingReport, setLoadingReport] = useState(false)
  const [weeklyReport, setWeeklyReport] = useState<WeeklyFormatReport | null>(null)
  const [hunterPlatform, setHunterPlatform] = useState('facebook')
  const [hunterUrl, setHunterUrl] = useState('')
  const [hunterNotes, setHunterNotes] = useState('')
  const [huntingAndProducing, setHuntingAndProducing] = useState(false)
  const [tab, setTab] = useState<InspectorTab>('preview')

  const notify: NotifyFn = useCallback(
    (msg, tone) => {
      if (tone === 'error') toast.error(msg)
      else if (tone === 'info') toast.info(msg)
      else toast.success(msg)
    },
    [toast],
  )

  const loadData = useCallback(async () => {
    try {
      const [ch, pr, auRes, flowRes] = await Promise.all([
        listChannels(),
        listProjects(),
        listEditorialAudits({ limit: 50 }).catch(() => [] as EditorialAuditItem[]),
        getFlowStatus().catch(() => null),
      ])
      setChannels(ch)
      setProjects(pr)
      setAudits(auRes)
      setFlowStatus(flowRes)
      const targetId =
        requestedId && pr.some((p) => p.id === requestedId)
          ? requestedId
          : selected?.id && pr.some((p) => p.id === selected.id)
            ? selected.id
            : pr[0]?.id
      if (targetId) {
        const detail = await getProject(targetId)
        setSelected(detail)
        setTab(requestedId ? 'storyboard' : detail.media_url ? 'preview' : 'storyboard')
      }
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setLoading(false)
    }
  }, [requestedId, selected?.id, toast])

  useEffect(() => {
    void loadData()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // Handle ?id= query changes while mounted
  useEffect(() => {
    if (!requestedId || selected?.id === requestedId) return
    getProject(requestedId)
      .then((detail) => {
        setSelected(detail)
        setTab('storyboard')
      })
      .catch(() => {
        // ignore invalid id
      })
  }, [requestedId, selected?.id])

  const hasRunning =
    projects.some((p) => ACTIVE_STATUSES.has(p.status)) ||
    (selected !== null && ACTIVE_STATUSES.has(selected.status))

  useEffect(() => {
    if (!hasRunning) return
    const timer = window.setInterval(async () => {
      try {
        const latest = await listProjects()
        setProjects(latest)
        if (selected) {
          const updated = await getProject(selected.id)
          setSelected(updated)
          if (!ACTIVE_STATUSES.has(updated.status) && updated.media_url) {
            setTab('preview')
          }
        }
      } catch {
        // Retry next tick
      }
    }, 2200)
    return () => window.clearInterval(timer)
  }, [hasRunning, selected])

  const handleSelectProject = async (projectId: number) => {
    try {
      const detail = await getProject(projectId)
      setSelected(detail)
      setSearchParams({ id: String(projectId) }, { replace: true })
      setTab(detail.media_url ? 'preview' : 'storyboard')
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleDelete = async (project: ProductionProject) => {
    if (!window.confirm(`Xoá dự án #${project.id} "${project.title}"?`)) return
    try {
      await deleteProject(project.id)
      const remaining = projects.filter((p) => p.id !== project.id)
      setProjects(remaining)
      toast.info(`Đã xoá dự án #${project.id}`)
      if (selected?.id === project.id) {
        if (remaining.length > 0) {
          const detail = await getProject(remaining[0].id)
          setSelected(detail)
        } else {
          setSelected(null)
        }
      }
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleScanInbox = async (targetChannelId?: number, autoRun = true) => {
    setScanningInbox(true)
    try {
      const activeCh = channels.find((c) => c.active) ?? channels[0]
      const res = await scanInboxProjects({
        channel_id: targetChannelId || activeCh?.id || undefined,
        auto_run: autoRun,
      })
      if (res.projects.length > 0) {
        setProjects((prev) => [...res.projects, ...prev])
        setSelected(res.projects[0])
      }
      toast.success(`Đã quét inbox/: nhập ${res.imported} dự án, bỏ qua ${res.skipped}.`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setScanningInbox(false)
    }
  }

  const handleProjectUpdated = (updated: ProductionProject) => {
    setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
    setSelected((prev) => (prev?.id === updated.id ? updated : prev))
  }

  const activeChannel = channels.find((c) => c.active) ?? channels[0]
  const awaitingReviewProjects = projects.filter((p) => p.status === 'awaiting_review')

  const handleProduceSatisfying = async () => {
    if (!activeChannel) {
      toast.error('Chưa có kênh nào được cấu hình.')
      return
    }
    setProducingSatisfying(true)
    try {
      const created = await produceSatisfyingProject({ channel_id: activeChannel.id })
      setProjects((prev) => [created, ...prev])
      setSelected(created)
      setTab(created.media_url ? 'preview' : 'storyboard')
      toast.success(`Đã tạo video Satisfying #${created.id} (${created.title})`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setProducingSatisfying(false)
    }
  }

  const handleToggleWeeklyReport = async () => {
    if (weeklyReport) {
      setWeeklyReport(null)
      return
    }
    if (!activeChannel) {
      toast.error('Chưa có kênh nào được cấu hình.')
      return
    }
    setLoadingReport(true)
    try {
      const report = await fetchWeeklyFormatReport(activeChannel.id)
      setWeeklyReport(report)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setLoadingReport(false)
    }
  }

  const handleSatisfyingApprove = async (projectId: number, reason: string) => {
    const updated = await approveProject(projectId, reason)
    handleProjectUpdated(updated)
    toast.success(`Đã duyệt #${projectId}`)
  }

  const handleSatisfyingReject = async (projectId: number, reason: string) => {
    const updated = await rejectProject(projectId, reason)
    handleProjectUpdated(updated)
    toast.info(`Đã từ chối #${projectId}`)
  }

  const handleSelectPackage = async (projectId: number, optionIndex: number) => {
    const updated = await selectProjectPackage(projectId, optionIndex)
    handleProjectUpdated(updated)
    toast.success(`Đã chọn gói Title/Thumbnail #${optionIndex + 1} cho #${projectId}`)
  }

  const handleHuntAndProduce = async () => {
    if (!activeChannel) {
      toast.error('Chưa có kênh nào được cấu hình.')
      return
    }
    const cleanUrl = hunterUrl.trim()
    if (!cleanUrl) {
      toast.error('Vui lòng nhập URL tín hiệu.')
      return
    }
    setHuntingAndProducing(true)
    try {
      const ingested = await ingestHunterSignal({
        platform: hunterPlatform,
        url: cleanUrl,
        notes: hunterNotes.trim() || undefined,
        market: activeChannel.market_region || 'US',
      })
      const intakeRes = await intakeHunterBrief({
        channel_id: activeChannel.id,
        brief: ingested.brief as unknown as Record<string, unknown>,
        run_worker: true,
      })
      setHunterUrl('')
      setHunterNotes('')
      await loadData()
      toast.success(
        `Đã săn & dựng #${intakeRes.project_id} (${ingested.brief.target_engine} · ${intakeRes.project_status})`,
      )
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setHuntingAndProducing(false)
    }
  }

  return (
    <PageShell
      title="Xưởng sản xuất & Hàng chờ duyệt"
      badge={<Badge tone="emerald">Cockpit Studio · 10–15p/ngày</Badge>}
      subtitle="Hàng chờ duyệt Admin (Approve/Reject), Research Brain 3-Pillar & Xưởng 2D Physics ASMR / Explainer 3D"
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="primary"
            size="sm"
            onClick={() => void handleProduceSatisfying()}
            disabled={producingSatisfying || !activeChannel}
          >
            <IconSparkles size={14} />
            <span>{producingSatisfying ? 'Đang tạo…' : 'Produce Satisfying'}</span>
          </Button>
          <Button
            variant="subtle"
            size="sm"
            onClick={() => void handleToggleWeeklyReport()}
            disabled={loadingReport || !activeChannel}
          >
            <IconRefresh size={14} />
            <span>{weeklyReport ? 'Ẩn Weekly Report' : loadingReport ? 'Đang tải…' : 'Weekly Format Report'}</span>
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setDrawerOpen((v) => !v)}>
            {drawerOpen ? 'Thu gọn thanh tạo mới' : 'Mở thanh tạo mới'}
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setShowLegacyTabs((v) => !v)}>
            {showLegacyTabs ? 'Ẩn chế độ cũ' : 'Chế độ lưu trữ (Phase 6)'}
          </Button>
          {showLegacyTabs ? (
            <Button
              variant="subtle"
              size="sm"
              onClick={() => void handleScanInbox()}
              disabled={scanningInbox}
            >
              <IconInbox size={14} />
              <span>{scanningInbox ? 'Đang quét…' : 'Quét inbox/'}</span>
            </Button>
          ) : null}
        </div>
      }
    >
      {/* Compact Weekly Format Report */}
      {weeklyReport ? (
        <div className="mb-6 rounded-xl border border-edge bg-panel p-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-edge/70 pb-2.5">
            <div className="flex items-center gap-2">
              <span className="font-semibold text-ink">Weekly Format Report ({weeklyReport.window_days}d)</span>
              <Badge tone={weeklyReport.recommendation === 'keep' ? 'emerald' : weeklyReport.recommendation === 'pause' ? 'red' : 'amber'}>
                {weeklyReport.recommendation}
              </Badge>
              <Badge tone="neutral">{weeklyReport.analytics_status}</Badge>
            </div>
            <span className="font-mono text-ink-mute">
              {weeklyReport.total_videos} videos · {weeklyReport.total_views} views · {(weeklyReport.avg_retention * 100).toFixed(1)}% avg retention
            </span>
          </div>
          {Object.keys(weeklyReport.variants).length > 0 ? (
            <div className="mt-2.5 flex flex-wrap gap-2">
              {Object.entries(weeklyReport.variants).map(([variant, stats]) => (
                <div key={variant} className="rounded-lg border border-edge bg-deep/60 px-2.5 py-1.5">
                  <span className="font-mono text-ink">{variant}</span>
                  <span className="ml-2 text-ink-mute">
                    {stats.video_count}v · {stats.total_views} views · {stats.recommendation}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p className="mt-2 text-ink-mute">Chưa có dữ liệu biến thể trong 7 ngày qua.</p>
          )}
        </div>
      ) : null}

      {/* Hunter Signal Drop (FB / IG / X / URL) */}
      <div
        className="mb-6 rounded-xl border border-edge bg-panel p-4"
        data-testid="hunter-signal-drop-panel"
      >
        <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-ink">
            <IconRadar size={14} className="text-accent" />
            <span>Hunter Signal Drop (FB / IG / X / URL)</span>
          </div>
          <span className="text-[11px] text-ink-mute">
            Ingest signal → 5-axis score → Auto-produce to Review Queue
          </span>
        </div>
        <div className="grid gap-2 sm:grid-cols-12">
          <div className="sm:col-span-2">
            <Select
              aria-label="Hunter platform"
              value={hunterPlatform}
              onChange={(e) => setHunterPlatform(e.target.value)}
            >
              <option value="facebook">Facebook</option>
              <option value="instagram">Instagram</option>
              <option value="x">X (Twitter)</option>
              <option value="url">Direct URL</option>
            </Select>
          </div>
          <div className="sm:col-span-4">
            <TextInput
              aria-label="Hunter URL"
              placeholder="https://..."
              value={hunterUrl}
              onChange={(e) => setHunterUrl(e.target.value)}
            />
          </div>
          <div className="sm:col-span-4">
            <TextInput
              aria-label="Hunter notes"
              placeholder="Ghi chú hook / góc quay / ý tưởng..."
              value={hunterNotes}
              onChange={(e) => setHunterNotes(e.target.value)}
            />
          </div>
          <div className="sm:col-span-2">
            <Button
              variant="primary"
              size="sm"
              className="w-full"
              disabled={huntingAndProducing || !activeChannel || !hunterUrl.trim()}
              onClick={() => void handleHuntAndProduce()}
            >
              <IconRadar size={13} />
              <span>{huntingAndProducing ? 'Đang tạo…' : 'Hunt & Produce'}</span>
            </Button>
          </div>
        </div>
      </div>

      {/* 10-Min Admin Review Cards for awaiting_review projects */}
      {awaitingReviewProjects.length > 0 ? (
        <div className="mb-6 space-y-3">
          {awaitingReviewProjects.map((project) => (
            <SatisfyingReviewCard
              key={project.id}
              project={project}
              onApprove={handleSatisfyingApprove}
              onReject={handleSatisfyingReject}
              onSelectPackage={handleSelectPackage}
              onUpdated={handleProjectUpdated}
            />
          ))}
        </div>
      ) : null}

      {/* 10-15 min/day Admin Review Queue */}
      <ReviewQueuePanel
        projects={projects}
        onSelectProject={(p) => setSelected(p)}
        onUpdated={handleProjectUpdated}
        onNotify={notify}
      />

      {/* 3-Pillar Simulation Experiment Builder */}
      <ExperimentBuilderPanel
        channels={channels}
        onPromoted={(proj) => {
          setProjects((prev) => [proj, ...prev])
          setSelected(proj)
        }}
        onNotify={notify}
      />

      {/* Focused Creation Bar */}
      <StudioCreateForm
        drawerOpen={drawerOpen}
        showLegacyTabs={showLegacyTabs}
        channels={channels}
        flowStatus={flowStatus}
        scanningInbox={scanningInbox}
        onFlowStatusChange={setFlowStatus}
        onProjectCreated={(created, nextTab) => {
          setProjects((prev) => [created, ...prev])
          setSelected(created)
          setTab(nextTab)
        }}
        onProjectsBatchCreated={(createdList, nextTab) => {
          setProjects((prev) => [...createdList, ...prev])
          setSelected(createdList[0])
          setTab(nextTab)
        }}
        onScanInbox={handleScanInbox}
        onNotify={notify}
      />

      {/* 2-Column Project Workspace */}
      <div className="grid gap-6 lg:grid-cols-12">
        <StudioProjectList
          projects={projects}
          selectedId={selected?.id ?? null}
          loading={loading}
          onSelect={(id) => void handleSelectProject(id)}
          onDelete={(p) => void handleDelete(p)}
          onRefresh={() => void loadData()}
        />

        <StudioProjectDetail
          selected={selected}
          audits={audits}
          tab={tab}
          onTabChange={setTab}
          onProjectUpdated={handleProjectUpdated}
          onNotify={notify}
        />
      </div>
    </PageShell>
  )
}
