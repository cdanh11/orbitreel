import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { StatusDot } from './StatusDot'

const CASES = [
  { status: 'ok', label: 'Ổn', dot: 'bg-pos' },
  { status: 'warn', label: 'Cảnh báo', dot: 'bg-warn' },
  { status: 'fail', label: 'Lỗi', dot: 'bg-neg' },
] as const

describe('StatusDot', () => {
  it.each(CASES)('vẽ chấm $dot cho trạng thái $label', ({ status, label, dot }) => {
    const { container } = render(<StatusDot status={status} />)

    expect(screen.getByText(label)).toBeTruthy()
    expect(container.querySelector('.size-2')?.className).toContain(dot)
  })

  it('giữ nhãn trên một dòng để cột trạng thái thẳng hàng', () => {
    const { container } = render(<StatusDot status="ok" />)

    expect(container.firstElementChild?.className).toContain('whitespace-nowrap')
  })
})
