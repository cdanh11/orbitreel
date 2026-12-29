import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { IconInbox } from '../components/Icons'
import { PageShell } from '../components/PageShell'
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
import { Badge, Button } from '../components/ui'
import {
  deleteProject,
  getFlowStatus,
  getProject,
  listChannels,
  listEditorialAudits,
  listProjects,
  scanInboxProjects,
  type Channel,
  type EditorialAuditItem,
  type FlowStatus,
  type ProductionProject,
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

  return (
    <PageShell
      title="Xưởng sản xuất & Hàng chờ duyệt"
      badge={<Badge tone="emerald">Cockpit Studio · 10–15p/ngày</Badge>}
      subtitle="Hàng chờ duyệt Admin (Approve/Reject), Research Brain 3-Pillar & Xưởng 2D Physics ASMR / Explainer 3D"
      actions={
        <div className="flex items-center gap-2">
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
