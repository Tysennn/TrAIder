import { useSyncExternalStore } from 'react'

export type Theme = 'light' | 'dark'

const key = 'traider-workspace-theme'
const listeners = new Set<() => void>()
let current: Theme | undefined

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}

function readTheme(): Theme {
  if (current) return current
  try { return window.sessionStorage.getItem(key) === 'dark' ? 'dark' : 'light' }
  catch { return 'light' }
}

function setTheme(theme: Theme) {
  current = theme
  try { window.sessionStorage.setItem(key, theme) }
  catch { /* Keep the choice in memory if storage is unavailable. */ }
  listeners.forEach((listener) => listener())
}

const defaultTheme = (): Theme => 'light'

export function useWorkspaceTheme() {
  return [useSyncExternalStore(subscribe, readTheme, defaultTheme), setTheme] as const
}
