import '@testing-library/jest-dom'
import { vi } from 'vitest'

global.ResizeObserver = vi.fn().mockImplementation(() => ({
	observe: vi.fn(),
	unobserve: vi.fn(),
	disconnect: vi.fn(),
}))

Object.defineProperty(window, 'innerWidth', { value: 1024, writable: true })
Object.defineProperty(window, 'innerHeight', { value: 768, writable: true })

HTMLMediaElement.prototype.play = vi.fn().mockResolvedValue(undefined)
HTMLMediaElement.prototype.pause = vi.fn()

// @ts-ignore
globalThis.IS_REACT_ACT_ENVIRONMENT = true
global.requestAnimationFrame = (cb: FrameRequestCallback) => {
	cb(performance.now())
	return 0
}
global.cancelAnimationFrame = () => {}
