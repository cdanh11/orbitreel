import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { PHYSICS_QA_GATES, SatisfyingReviewCard } from '../SatisfyingReviewCard'
import * as api from '../../lib/api'
import type { ProductionProject } from '../../lib/api'

afterEach(() => {
  cleanup()
})

function makeProject(overrides: Partial<ProductionProject> = {}): ProductionProject {
  return {
    id: 101,
    channel_id: 1,
    channel_name: 'Physics ASMR US',
    title: 'Pendulum Wave Chimes #42',
    content_type: 'satisfying_physics',
    source_mode: 'satisfying',
    status: 'awaiting_review',
    progress: 100,
    language: 'en',
    aspect_ratio: '9:16',
    approval_mode: 'manual',
    voice_enabled: false,
    brief_json: {},
    input_assets: [],
    input_asset_urls: [],
    audience_analysis: {},
    script_json: {},
    social_package: {
      title_options: [
        'Hypnotic Pendulum Wave Chimes',
        'Wait For The Final Harmonic Sync',
        '60FPS Pure Physics ASMR Loop',
      ],
      thumbnail_options: [
        '/api/outputs/thumb-0.jpg',
        '/api/outputs/thumb-1.jpg',
        '/api/outputs/thumb-2.jpg',
      ],
      selected_option_index: 0,
    },
    qa_report: {
      passed: true,
      checks: {
        ball_conservation: true,
        no_interpenetration: true,
        no_stuck_bodies: true,
        no_frozen_screen: true,
        audio_lufs_and_peak: true,
        native_resolution_fps: true,
      },
    },
    output_id: 55,
    music_id: null,
    media_url: '/api/outputs/pendulum-101.mp4',
    thumbnail_url: '/api/outputs/thumb-0.jpg',
    error: null,
    created_at: '2026-12-31T00:00:00Z',
    updated_at: '2026-12-31T00:00:00Z',
    scenes: [],
    ...overrides,
  }
}

describe('SatisfyingReviewCard', () => {
  it('disables Approve button before video ended event even when reason is filled', () => {
    const onApprove = vi.fn()
    render(<SatisfyingReviewCard project={makeProject()} onApprove={onApprove} />)

    expect(screen.getByText('Watch full video to unlock Approve')).toBeTruthy()

    const reasonInput = screen.getByLabelText('Approval reason')
    fireEvent.change(reasonInput, { target: { value: 'Looks clean and synced' } })

    const approveBtn = screen.getByRole('button', { name: 'Approve' }) as HTMLButtonElement
    expect(approveBtn.disabled).toBe(true)
    fireEvent.click(approveBtn)
    expect(onApprove).not.toHaveBeenCalled()
  })

  it('enables Approve and invokes onApprove after video ended event and reason entry', async () => {
    const onApprove = vi.fn()
    const { container } = render(<SatisfyingReviewCard project={makeProject()} onApprove={onApprove} />)

    const video = container.querySelector('video')
    expect(video).toBeTruthy()
    fireEvent.ended(video!)

    expect(screen.getByText('Watched to end')).toBeTruthy()

    const approveBtn = screen.getByRole('button', { name: 'Approve' }) as HTMLButtonElement
    // Still disabled without reason
    expect(approveBtn.disabled).toBe(true)

    const reasonInput = screen.getByLabelText('Approval reason')
    fireEvent.change(reasonInput, { target: { value: '  Approved after full watch  ' } })

    expect(approveBtn.disabled).toBe(false)
    fireEvent.click(approveBtn)

    await waitFor(() => {
      expect(onApprove).toHaveBeenCalledTimes(1)
      expect(onApprove).toHaveBeenCalledWith(101, 'Approved after full watch')
    })
  })

  it('invokes onSelectPackage when clicking a title/thumbnail option', async () => {
    const onApprove = vi.fn()
    const onSelectPackage = vi.fn()
    render(
      <SatisfyingReviewCard
        project={makeProject()}
        onApprove={onApprove}
        onSelectPackage={onSelectPackage}
      />,
    )

    const secondOption = screen.getByTestId('package-option-1')
    fireEvent.click(secondOption)

    await waitFor(() => {
      expect(onSelectPackage).toHaveBeenCalledTimes(1)
      expect(onSelectPackage).toHaveBeenCalledWith(101, 1)
    })
  })

  it('renders all 6 physics QA gate badges accurately', () => {
    const project = makeProject({
      qa_report: {
        passed: false,
        checks: {
          ball_conservation: true,
          no_interpenetration: false,
          no_stuck_bodies: true,
          no_frozen_screen: true,
          audio_lufs_and_peak: false,
          native_resolution_fps: true,
        },
      },
    })

    render(<SatisfyingReviewCard project={project} onApprove={vi.fn()} />)

    expect(PHYSICS_QA_GATES).toHaveLength(6)
    expect(screen.getByTestId('qa-gate-ball_conservation').textContent).toContain('PASS')
    expect(screen.getByTestId('qa-gate-no_interpenetration').textContent).toContain('FAIL')
    expect(screen.getByTestId('qa-gate-no_stuck_bodies').textContent).toContain('PASS')
    expect(screen.getByTestId('qa-gate-no_frozen_screen').textContent).toContain('PASS')
    expect(screen.getByTestId('qa-gate-audio_lufs_and_peak').textContent).toContain('FAIL')
    expect(screen.getByTestId('qa-gate-native_resolution_fps').textContent).toContain('PASS')
  })

  it('renders Trend Source & 5-axis Hunter Score badges when present', () => {
    const project = makeProject({
      brief_json: {
        content_brief: {
          brief_id: 'brief_abc123',
          target_engine: 'juicy_asmr',
          template_id: 'shrinking_ring_escape',
          market: 'US',
          hook_concept: 'Glowing sphere escapes shrinking ring',
          escalation_arc: 'Faster bounces + rising melody',
          climax_payoff: 'Glass shatter climax',
          score: {
            outlier_signal: 88,
            visual_hook_2s: 92,
            escalation_climax: 85,
            zero_cost_render_fit: 95,
            brand_safety: 100,
            total: 91.0,
          },
          sources: [
            {
              source: 'curated_social_drop',
              title: 'Viral Neon Ring Bounce',
              url: 'https://www.instagram.com/reel/example',
            },
          ],
        },
      },
      qa_report: {
        passed: true,
        qa_type: 'physics_qa',
        hunter_score: {
          outlier_signal: 88,
          visual_hook_2s: 92,
          escalation_climax: 85,
          zero_cost_render_fit: 95,
          brand_safety: 100,
          total: 91.0,
        },
        hunter_sources: [
          {
            source: 'curated_social_drop',
            title: 'Viral Neon Ring Bounce',
            url: 'https://www.instagram.com/reel/example',
          },
        ],
        checks: {
          ball_conservation: true,
          no_interpenetration: true,
          no_stuck_bodies: true,
          no_frozen_screen: true,
          audio_lufs_and_peak: true,
          native_resolution_fps: true,
        },
      },
    })

    render(<SatisfyingReviewCard project={project} onApprove={vi.fn()} />)

    const panel = screen.getByTestId('hunter-score-panel')
    expect(panel.textContent).toContain('Total 91.0/100')
    expect(panel.textContent).toContain('juicy_asmr · shrinking_ring_escape')
    expect(screen.getByTestId('hunter-source-badge').textContent).toContain('curated_social_drop')
    expect(screen.getByTestId('hunter-source-badge').textContent).toContain('Viral Neon Ring Bounce')
    expect(screen.getByTestId('hunter-axis-outlier_signal').textContent).toContain('88')
    expect(screen.getByTestId('hunter-axis-visual_hook_2s').textContent).toContain('92')
    expect(screen.getByTestId('hunter-axis-escalation_climax').textContent).toContain('85')
    expect(screen.getByTestId('hunter-axis-zero_cost_render_fit').textContent).toContain('95')
    expect(screen.getByTestId('hunter-axis-brand_safety').textContent).toContain('100')
  })

  it('renders curiosity_question and cliche_penalty badges and submits hunter feedback via quick chips', async () => {
    const feedbackSpy = vi.spyOn(api, 'submitHunterFeedback').mockResolvedValue({
      ok: true,
      brief_id: 'brief_5w1h_001',
      decision: 'rejected',
    })
    const onApprove = vi.fn()
    const onReject = vi.fn()

    const project = makeProject({
      brief_json: {
        content_brief: {
          brief_id: 'brief_5w1h_001',
          target_engine: 'explainer_3d',
          template_id: 'kurzgesagt-cosmos',
          market: 'US',
          hook_concept: 'Why mantis shrimp punch boils water',
          escalation_arc: 'Cavitation bubble collapse',
          climax_payoff: '4000K plasma flash',
          curiosity_question: 'Why does a mantis shrimp punch boil water?',
          cliche_penalty: 12.5,
          score: {
            outlier_signal: 84,
            visual_hook_2s: 90,
            escalation_climax: 88,
            zero_cost_render_fit: 92,
            brand_safety: 100,
            total: 78.5,
          },
        },
      },
    })

    render(
      <SatisfyingReviewCard
        project={project}
        onApprove={onApprove}
        onReject={onReject}
      />,
    )

    expect(screen.getByTestId('hunter-curiosity-question').textContent).toContain(
      'Why does a mantis shrimp punch boil water?',
    )
    expect(screen.getByTestId('hunter-cliche-penalty').textContent).toContain('12.5')

    const clicheChip = screen.getByRole('button', { name: 'Quá loãng / Cliché' })
    const hookChip = screen.getByRole('button', { name: 'Hook yếu' })
    expect(screen.getByRole('button', { name: 'Kịch tính tốt' })).toBeTruthy()

    fireEvent.click(clicheChip)
    fireEvent.click(hookChip)

    const rejectBtn = screen.getByRole('button', { name: 'Reject' })
    fireEvent.click(rejectBtn)

    await waitFor(() => {
      expect(onReject).toHaveBeenCalledWith(101, 'Quá loãng / Cliché; Hook yếu')
      expect(feedbackSpy).toHaveBeenCalledTimes(1)
      expect(feedbackSpy).toHaveBeenCalledWith({
        brief_id: 'brief_5w1h_001',
        decision: 'rejected',
        reason: 'Quá loãng / Cliché; Hook yếu',
        tags: ['Quá loãng / Cliché', 'Hook yếu'],
      })
    })

    feedbackSpy.mockRestore()
  })
})
