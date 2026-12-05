import { useSyncExternalStore } from 'react'

// Which wallet the app is showing: null is Geral (everything), a number is a
// goal wallet's id. Like privacy.ts it's a preference of this browser, kept in
// localStorage and outside React so every hook that scopes a query to the
// wallet re-renders the moment it changes.

const KEY = 'investtrack.wallet'
const listeners = new Set<() => void>()

function read(): number | null {
  try {
    const saved = localStorage.getItem(KEY)
    const id = saved === null ? NaN : Number(saved)
    return Number.isInteger(id) ? id : null
  } catch {
    return null // storage blocked (private mode, some embeds): just start in Geral
  }
}

let selected = read()

export function selectWallet(id: number | null): void {
  if (id === selected) return
  selected = id
  try {
    if (id === null) localStorage.removeItem(KEY)
    else localStorage.setItem(KEY, String(id))
  } catch {
    // Not saved: it still works until the page reloads.
  }
  listeners.forEach((notify) => notify())
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useSelectedWallet(): number | null {
  return useSyncExternalStore(subscribe, () => selected)
}
