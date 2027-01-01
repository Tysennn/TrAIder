'use client'

import { useEffect, useRef } from 'react'
import type { Mt5MarketCategory } from './mt5'

export type SwitchMarketRequest = {
  symbol: string
  description?: string
  category?: Exclude<Mt5MarketCategory, 'All'>
  fromSearch?: boolean
  backtested?: boolean
  open?: boolean
  recommended?: boolean
  warnings: string[]
}

export type MarketSwitchGuards = {
  connected: boolean
  isDemo: boolean
  botRunning: boolean
  botOpenPositions: number
  busy: boolean
}

export function getSwitchDisabledReason(
  guards: MarketSwitchGuards,
  unavailable = false,
): string | null {
  if (!guards.connected) return 'Connect MT5 first'
  if (!guards.isDemo) return 'Demo account only'
  if (guards.botRunning) return 'Stop the bot first'
  if (guards.botOpenPositions > 0) return 'Close open position first'
  if (unavailable) return 'Unavailable from broker'
  if (guards.busy) return 'Switching…'
  return null
}

const buttonBase = 'inline-flex min-h-9 shrink-0 items-center justify-center rounded-lg border border-line bg-[#3c3a37] px-2.5 text-xs font-semibold text-ink hover:border-violet/60 hover:bg-[#494642] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet disabled:cursor-not-allowed disabled:bg-canvas disabled:text-muted'

export function UseMarketButton({
  symbol,
  active,
  guards,
  unavailable = false,
  onRequest,
}: {
  symbol: string
  active: boolean
  guards: MarketSwitchGuards
  unavailable?: boolean
  onRequest: () => void
}) {
  if (active) {
    return <span className="inline-flex min-h-9 shrink-0 items-center rounded-lg border border-mint/25 bg-[#1a2d29] px-2.5 text-xs font-semibold text-mint">In use</span>
  }
  const disabledReason = getSwitchDisabledReason(guards, unavailable)
  return <div className="flex shrink-0 flex-col items-end gap-0.5">
    <button
      type="button"
      className={buttonBase}
      disabled={Boolean(disabledReason)}
      onClick={(event) => {
        event.stopPropagation()
        onRequest()
      }}
      onKeyDown={(event) => event.stopPropagation()}
      aria-label={`Use ${symbol} as the active market`}
    >Use this market</button>
    {disabledReason && <span className="text-[11px] leading-tight text-amber text-right">{disabledReason}</span>}
  </div>
}

export function MarketSwitchConfirmDialog({
  request,
  busy,
  onConfirm,
  onCancel,
}: {
  request: SwitchMarketRequest | null
  busy: boolean
  onConfirm: () => void
  onCancel: () => void
}) {
  const cancelRef = useRef<HTMLButtonElement>(null)
  const dialogRef = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (request && !dialog.open) {
      dialog.showModal()
      cancelRef.current?.focus()
    } else if (!request && dialog.open) {
      dialog.close()
    }
  }, [request])

  if (!request) return null

  const hasWarnings = request.warnings.length > 0 || request.recommended === false || request.backtested === false || request.open === false

  return <dialog
    ref={dialogRef}
    aria-labelledby="switch-market-title"
    onCancel={(event) => {
      event.preventDefault()
      if (!busy) onCancel()
    }}
    className="fixed inset-0 m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-md overflow-auto rounded-2xl border border-line bg-panel p-5 text-ink shadow-xl backdrop:bg-black/60"
  >
    <h2 id="switch-market-title" className="font-display text-lg font-bold">Switch active market to {request.symbol}?</h2>
    <p className="mt-2 text-sm leading-relaxed text-muted">
      The bot stays stopped after switching. Existing risk limits remain enforced by the bridge.
      {request.fromSearch && ' If the switch succeeds, this market will also be added to My markets.'}
    </p>

    {hasWarnings && <div role="alert" className="mt-3 rounded-lg border border-amber/30 bg-[#32281f] p-3 text-xs leading-relaxed text-amber">
      <p className="font-semibold">Not recommended right now:</p>
      <ul className="mt-1 list-disc space-y-0.5 pl-4">
        {request.warnings.length > 0
          ? request.warnings.map((reason, idx) => <li key={idx}>{reason}</li>)
          : <li>This market has not been scanned against the recommendation rules yet.</li>}
      </ul>
    </div>}

    <div className="mt-4 flex flex-wrap justify-end gap-2">
      <button
        ref={cancelRef}
        type="button"
        className="min-h-11 rounded-lg border border-line bg-[#3c3a37] px-4 text-sm font-semibold text-ink hover:bg-[#494642] disabled:opacity-60"
        disabled={busy}
        onClick={onCancel}
      >Cancel</button>
      <button
        type="button"
        className="min-h-11 rounded-lg bg-[#bc9aff] px-4 text-sm font-bold text-[#201137] hover:bg-[#ceb5ff] disabled:opacity-60"
        disabled={busy}
        onClick={onConfirm}
      >{busy ? 'Switching…' : `Use ${request.symbol}`}</button>
    </div>
  </dialog>
}
