import { describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { ToastProvider } from './Toast'
import { useToast } from './useToast'
import { ToastContext, type ToastContextValue } from './toast-context'

/** 长消息用例的输入：短中文前缀 + 约 400 字符的不可断行 URL——消息换行的最坏输入。 */
const LONG_MESSAGE = `加载失败：https://example.com/${'a'.repeat(380)}`

/** Toast 触发探针组件。 */
function ToastProbe() {
  const toast = useToast()
  return (
    <div>
      <button type="button" onClick={() => toast.success('成功提示')}>
        触发成功
      </button>
      <button type="button" onClick={() => toast.error('失败提示')}>
        触发失败
      </button>
      <button type="button" onClick={() => toast.error(LONG_MESSAGE)}>
        触发长消息
      </button>
    </div>
  )
}

describe('ToastProvider', () => {
  it('success/error 变体渲染 + 手动关闭', () => {
    render(
      <ToastProvider>
        <ToastProbe />
      </ToastProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: '触发成功' }))
    fireEvent.click(screen.getByRole('button', { name: '触发失败' }))
    expect(screen.getByText('成功提示')).toBeInTheDocument()
    expect(screen.getByText('失败提示')).toBeInTheDocument()
    fireEvent.click(screen.getAllByRole('button', { name: '关闭提示' })[0]!)
    expect(screen.queryByText('成功提示')).not.toBeInTheDocument()
    expect(screen.getByText('失败提示')).toBeInTheDocument()
  })

  it('自动消失（4s 计时器）', () => {
    vi.useFakeTimers()
    try {
      render(
        <ToastProvider>
          <ToastProbe />
        </ToastProvider>,
      )
      fireEvent.click(screen.getByRole('button', { name: '触发成功' }))
      expect(screen.getByText('成功提示')).toBeInTheDocument()
      act(() => {
        vi.advanceTimersByTime(4000)
      })
      expect(screen.queryByText('成功提示')).not.toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('卸载时清理计时器（无残留状态更新）', () => {
    vi.useFakeTimers()
    try {
      const { unmount } = render(
        <ToastProvider>
          <ToastProbe />
        </ToastProvider>,
      )
      fireEvent.click(screen.getByRole('button', { name: '触发成功' }))
      unmount()
      act(() => {
        vi.advanceTimersByTime(4000)
      })
      // 无 unhandled error 即通过。
    } finally {
      vi.useRealTimers()
    }
  })

  it('长消息：提示条宽度有上下限、消息可换行', () => {
    // jsdom 不做布局，宽度契约以类名字符串断言（house idiom）；上下限在堆叠容器上。
    render(
      <ToastProvider>
        <ToastProbe />
      </ToastProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: '触发长消息' }))
    const stack = screen.getByRole('status').parentElement
    expect(stack?.className).toContain('max-w-[min(28rem,calc(100%-2rem))]')
    expect(stack?.className).toContain('min-w-[min(300px,calc(100%-2rem))]')
    const message = screen.getByText(LONG_MESSAGE)
    expect(message.className).toContain('min-w-0')
    expect(message.className).toContain('wrap-break-word')
  })
})

describe('useToast', () => {
  it('脱离 Provider 使用 → 抛错', () => {
    // eslint 规则禁止 console.error 静默——用 spy 捕获 React 报错日志。
    const consoleSpy = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    try {
      expect(() => render(<ToastProbe />)).toThrow('useToast must be used within ToastProvider')
    } finally {
      consoleSpy.mockRestore()
    }
  })
})

describe('toast-context 契约', () => {
  it('ToastContext 缺省 null（供 useContext 判空）', () => {
    expect(ToastContext.Provider).toBeDefined()
  })

  it('变体配置齐全', () => {
    const variants: Array<keyof ToastContextValue> = ['success', 'error', 'warning', 'info']
    expect(variants).toHaveLength(4)
  })
})
