import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { EmptyState, PageShell } from './PageShell'

describe('PageShell', () => {
  it('hiển thị tiêu đề, phụ đề và vùng thao tác', () => {
    render(
      <PageShell title="Kho nhạc" subtitle="Nhạc nền trong assets/music" badge={<span>12 bài</span>} actions={<button>Quét</button>}>
        <p>Nội dung trang</p>
      </PageShell>,
    )

    expect(screen.getByRole('heading', { level: 1, name: 'Kho nhạc' })).toBeTruthy()
    expect(screen.getByText('Nhạc nền trong assets/music')).toBeTruthy()
    expect(screen.getByText('12 bài')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Quét' })).toBeTruthy()
    expect(screen.getByText('Nội dung trang')).toBeTruthy()
  })

  it('không render phụ đề và vùng thao tác khi không truyền', () => {
    const { container } = render(<PageShell title="Bảng điều khiển" />)

    expect(container.querySelectorAll('header p')).toHaveLength(0)
    expect(container.querySelectorAll('header > div')).toHaveLength(1)
  })
})

describe('EmptyState', () => {
  it('hiển thị lời dẫn, chi tiết và nhãn khung', () => {
    render(
      <EmptyState lead="Kho nhạc đang trống" detail="Bỏ file mp3 vào assets/music" frameLabel="assets/music/" />,
    )

    expect(screen.getByText('Kho nhạc đang trống')).toBeTruthy()
    expect(screen.getByText('Bỏ file mp3 vào assets/music')).toBeTruthy()
    expect(screen.getByText('assets/music/')).toBeTruthy()
  })

  it('vẽ khung 9:16 với ba vạch vùng an toàn', () => {
    const { container } = render(<EmptyState lead="Chưa có video nào" detail="Chờ xưởng chạy" />)
    const frame = container.querySelector('.aspect-9\\/16')

    expect(frame).toBeTruthy()
    expect(frame?.querySelectorAll('.border-dashed')).toHaveLength(3)
  })
})
