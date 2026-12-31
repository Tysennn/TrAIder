'use client'

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { confirmPin, login, savePassword, sendPin, signOut } from './auth-actions'
import { useWorkspaceTheme } from './workspace-theme'

type Stage = 'login' | 'register' | 'email' | 'recovery' | 'pin' | 'profile' | 'password'
const focus = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-(--workspace-focus)'
const input = `mt-2 block min-h-12 w-full rounded-xl border border-[#91887d] bg-(--workspace-surface) px-3.5 text-base text-(--workspace-ink) placeholder:text-(--workspace-muted) ${focus}`
const primary = `inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl border border-[#cdb6f2] bg-workspace-lavender px-4 text-sm font-bold text-workspace-on-lavender hover:bg-workspace-lavender-hover disabled:cursor-wait disabled:bg-[#e9e0f5] ${focus}`
const link = `inline-flex min-h-11 items-center text-sm font-bold text-(--workspace-accent-text) hover:underline ${focus}`
const panelMotion = 'motion-safe:lg:transition-[--auth-slide-progress] motion-safe:lg:duration-500 motion-safe:lg:ease-[cubic-bezier(0.65,0,0.35,1)]'

function TrendIcon({ size = 23 }: { size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d="m3 17 5-6 4 3 7-9m-5 0h5v5M3 21h18"/></svg>
}

function Artwork() {
  const candles = [29, 26, 35, 33, 37, 48, 45, 42, 49, 51, 62, 59, 70, 74, 68, 81, 87, 84, 94, 102, 97, 111, 107]
  return <aside aria-label="TrAIder forex terminal illustration" className="pointer-events-none relative z-10 hidden min-h-full min-w-0 flex-col justify-between overflow-hidden bg-terminal p-9 text-ink lg:col-start-3 lg:row-start-1 lg:flex lg:transform-[translateX(calc(var(--auth-slide-progress)*-1.2))] xl:p-13">
    <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_74%_31%,#484344_0%,transparent_65%)]"/>
    <div className="relative flex flex-wrap items-center justify-between gap-2 border-b border-terminal-line pb-5 font-mono text-sm tracking-[.08em] text-terminal-muted"><span>TRAIDER / TERMINAL</span><span className="flex items-center gap-2"><span className="size-2 rounded-full bg-workspace-lavender"/> FOREX WORKSPACE</span></div>
    <div className="relative py-12">
      <span className="inline-flex items-center gap-2 rounded-full border border-terminal-line bg-terminal-inset px-3 py-1.5 text-xs font-bold tracking-wide text-workspace-lavender"><TrendIcon size={14}/> FOREX INTELLIGENCE</span>
      <h2 className="mt-5 max-w-xl font-display text-[clamp(2.65rem,4.4vw,5.1rem)] leading-[.98] font-bold tracking-[-.062em]">See the signal.<br/><span className="text-workspace-lavender">Know the reason.</span></h2>
      <p className="mt-5 max-w-sm text-[15px] leading-relaxed text-terminal-muted">A clearer view of your markets, bot decisions, and connected trading performance.</p>
      <div className="mt-9 rounded-[20px] border border-terminal-line bg-terminal-inset p-4 shadow-[0_16px_60px_#14121066] xl:p-6">
        <div className="flex justify-between gap-3"><div><p className="text-sm font-bold">Market perspective</p><p className="mt-1 text-sm text-terminal-muted">Illustrative price action</p></div><span className="self-start rounded-md bg-workspace-lavender px-2 py-1 font-mono text-xs text-workspace-on-lavender">FX / 01</span></div>
        <svg aria-hidden="true" viewBox="0 0 470 173" className="mt-4 block w-full" fill="none">
          {[23, 61, 99, 137, 171].map(y => <path key={y} d={`M0 ${y}h470`} stroke="var(--color-terminal-line)"/>)}
          {[13, 87, 161, 235, 309, 383, 457].map(x => <path key={x} d={`M${x} 0v173`} stroke="var(--color-terminal-line)"/>)}
          <path d="M0 72h470" stroke="var(--color-violet)" strokeDasharray="4 5"/>
          {candles.map((v, i) => {
            const x = 14 + i * 20, y = 154 - v, down = i > 0 && v < candles[i - 1]
            const color = down ? 'var(--color-violet)' : 'var(--color-workspace-lavender)'
            return <g key={i}><path d={`M${x} ${y - 10}v${24 + i % 5}`} stroke={color}/><rect x={x - 4} y={y} width="8" height={8 + i % 8} rx="1" fill={color}/><rect x={x - 4} y={169 - (i * 11 % 12)} width="8" height={4 + i * 11 % 12} fill="var(--color-workspace-violet)" fillOpacity=".45"/></g>
          })}
        </svg>
      </div>
    </div>
    <div className="relative flex flex-wrap justify-between gap-2 border-t border-terminal-line pt-5 text-sm text-terminal-muted"><span>Market trends · Decision history · MT5</span><span>Read-only trading workspace</span></div>
  </aside>
}

function Label({ title, children }: { title: string; children: ReactNode }) {
  return <label className="block text-sm font-semibold text-(--workspace-ink)">{title}{children}</label>
}

export default function AuthScreen({ initialEmail = '', needsProfile = false, onPreviewLogin }: { initialEmail?: string; needsProfile?: boolean; onPreviewLogin?: () => void }) {
  const [theme, setTheme] = useWorkspaceTheme()
  const [stage, setStage] = useState<Stage>(needsProfile ? 'profile' : 'login')
  const [registerFlow, setRegisterFlow] = useState(needsProfile)
  const [outgoingPanel, setOutgoingPanel] = useState<{ onRight: boolean; content: ReactNode } | null>(null)
  const [usePassword, setUsePassword] = useState(false)
  const [email, setEmail] = useState(initialEmail)
  const [intent, setIntent] = useState<'email' | 'recovery'>('email')
  const [names, setNames] = useState({ givenName: '', surname: '', middleName: '' })
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [offerPin, setOfferPin] = useState(false)
  const [busy, setBusy] = useState(false)
  const [cooldown, setCooldown] = useState(0)
  const activePanel = useRef<HTMLElement>(null)
  const first = useRef(true)

  useEffect(() => {
    if (first.current) first.current = false
    else if (!outgoingPanel) {
      window.scrollTo(0, 0)
      activePanel.current?.querySelector('h1')?.focus({ preventScroll: true })
    }
  }, [stage, outgoingPanel])
  useEffect(() => {
    if (cooldown <= 0) return
    const timer = window.setTimeout(() => setCooldown(cooldown - 1), 1000)
    return () => window.clearTimeout(timer)
  }, [cooldown])
  useEffect(() => {
    if (!outgoingPanel) return
    // Clear the outgoing layer even if a viewport change cancels the CSS transition.
    const timer = window.setTimeout(() => setOutgoingPanel(null), 650)
    return () => window.clearTimeout(timer)
  }, [outgoingPanel])

  function go(next: Stage) {
    const nextOnRight = next === 'register' || next === 'profile' || (next !== 'login' && next !== 'email' && next !== 'recovery' && registerFlow)
    if (nextOnRight !== registerFlow) {
      if (window.matchMedia('(min-width: 64rem) and (prefers-reduced-motion: no-preference)').matches) {
        // Keep the old column in place until the illustration has covered it.
        setOutgoingPanel({ onRight: registerFlow, content: panelContent })
      }
      setRegisterFlow(nextOnRight)
    }
    setError(''); setNotice(''); setOfferPin(false); setStage(next)
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const data = new FormData(event.currentTarget)
    setError(''); setNotice('')
    if (stage === 'profile') { go('password'); return }
    if (stage !== 'pin') data.set('intent', stage === 'recovery' ? 'recovery' : 'email')
    else data.set('intent', intent)
    data.set('email', email)
    if (stage === 'password') for (const [key, value] of Object.entries(names)) data.set(key, value)
    setBusy(true)
    try {
      const result = await (stage === 'login' ? login(data) : stage === 'pin' ? confirmPin(data) : stage === 'password' ? savePassword(data) : sendPin(data))
      if (result.error) { setError(result.error); setOfferPin(Boolean(result.offerPin)); return }
      if (result.next === 'dashboard') { window.location.assign('/'); return }
      if (result.next === 'pin') {
        setIntent(stage === 'recovery' ? 'recovery' : 'email')
        setCooldown(60)
      }
      if (result.next) go(result.next)
    } catch {
      setError('We couldn’t reach the sign-in service. Try again shortly.')
    } finally { setBusy(false) }
  }
  async function resend() {
    if (busy || cooldown) return
    const data = new FormData()
    data.set('email', email); data.set('intent', intent)
    setBusy(true); setError(''); setNotice('')
    try {
      const result = await sendPin(data)
      if (result.error) setError(result.error)
      else { setNotice('A PIN was requested. Check your inbox and spam folder.'); setCooldown(60) }
    } catch { setError('We couldn’t request another PIN. Try again shortly.') }
    finally { setBusy(false) }
  }

  const title: Record<Stage, string> = { login: 'Welcome to TrAIder.', register: 'Create an account', email: 'Continue with email', recovery: 'Reset your password', pin: 'Check your email', profile: 'Create an account', password: 'Choose a password' }
  const description: Record<Stage, string> = { login: 'Log in to your forex workspace.', register: 'Verify your email to get started.', email: 'Use an email PIN to sign in. If you’re new, we’ll guide you through creating an account.', recovery: 'Enter your account email to request a recovery PIN.', pin: `Enter the PIN sent to ${email}.`, profile: 'Email verified. Tell us what to call you.', password: 'Use at least 10 characters and enter the same password twice.' }
  const previewLogin = stage === 'login' && onPreviewLogin && !usePassword
  const emailInput = <Label title="Email address"><input className={input} name="email" type="email" autoComplete="email" placeholder="you@example.com" value={email} onChange={(event) => setEmail(event.target.value)} required maxLength={254}/></Label>

  const panelContent = <>
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3"><span className="grid size-11 shrink-0 place-items-center rounded-xl border-2 border-current bg-(--workspace-surface)"><TrendIcon/></span><div><p className="font-display text-[23px] leading-none font-bold tracking-tight">TrAIder<span className="text-workspace-violet">.</span></p><p className="mt-1 text-sm font-medium text-(--workspace-muted)">Forex workspace</p></div></div>
        <div className="ml-auto flex items-center justify-end gap-3">
          {needsProfile || stage === 'profile' || stage === 'password'
            ? <form action={signOut}><button className={link}>Start over</button></form>
            : stage !== 'login' && <button type="button" onClick={() => go('login')} className={link} disabled={busy}>← Back to login</button>}
          <button type="button" aria-label="Dark mode" aria-pressed={theme === 'dark'} title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
            className={`grid size-11 shrink-0 place-items-center rounded-full border border-(--workspace-line) bg-(--workspace-surface) text-(--workspace-accent-text) hover:bg-(--workspace-hover) ${focus}`}>
            <svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
              {theme === 'dark' ? <><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></> : <path d="M20.5 14a8.5 8.5 0 0 1-10.5-10.5A8.5 8.5 0 1 0 20.5 14Z"/>}
            </svg>
          </button>
        </div>
      </header>
      <div className="mx-auto flex w-full max-w-2xl flex-1 flex-col justify-center py-10 sm:py-14">
        <div className="mb-6 text-center">
          <p className="mb-3 flex items-center justify-center gap-2 font-mono text-sm font-semibold tracking-[.08em] text-(--workspace-accent-text)"><span className="h-px w-5 bg-workspace-violet"/> {stage === 'login' ? 'ACCOUNT ACCESS' : stage === 'pin' ? 'EMAIL VERIFICATION' : 'ACCOUNT SETUP'}</p>
          <h1 tabIndex={-1} className="font-display text-[38px] leading-[1.03] font-bold tracking-[-.055em] sm:text-[46px]">{title[stage]}</h1>
          <p className="mt-2 text-[15px] leading-relaxed text-(--workspace-muted) wrap-break-word">{description[stage]}</p>
        </div>
        {previewLogin ? <div className="space-y-3 text-center">
          <p className="rounded-xl border border-(--workspace-line) bg-(--workspace-surface) p-3 text-sm text-(--workspace-muted)">Temporary preview access. No account or email PIN is needed.</p>
          <button type="button" className={primary} onClick={onPreviewLogin}>Log in <span aria-hidden="true">→</span></button>
          <button type="button" className={link} onClick={() => setUsePassword(true)}>Sign in with a password instead</button>
        </div> : <form onSubmit={submit} className="space-y-4" aria-busy={busy} key={stage}>
          {(['login', 'register', 'email', 'recovery'] as Stage[]).includes(stage) && emailInput}
          {(stage === 'login' || stage === 'password') && <Label title="Password"><input className={input} name="password" type="password" required minLength={stage === 'password' ? 10 : undefined} maxLength={stage === 'password' ? 72 : 128} autoComplete={stage === 'login' ? 'current-password' : 'new-password'} placeholder={stage === 'login' ? 'Enter your password' : 'Create a password'}/></Label>}
          {stage === 'login' && <div className="-mt-2 flex justify-end"><button type="button" disabled={busy} className={link} onClick={() => go('recovery')}>Forgot password?</button></div>}
          {stage === 'pin' && <Label title="Email PIN"><input className={`${input} font-mono tracking-[.23em]`} name="pin" required inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6,8}" maxLength={8} placeholder="Enter your PIN"/></Label>}
          {stage === 'profile' && <div className="grid gap-4 sm:grid-cols-2">{([['givenName', 'Given name', 'given-name'], ['surname', 'Surname', 'family-name'], ['middleName', 'Middle name (optional)', 'additional-name']] as const).map(([key, label, complete]) => <Label key={key} title={label}><input className={input} name={key} autoComplete={complete} value={names[key]} maxLength={80} required={key !== 'middleName'} onChange={(event) => setNames({ ...names, [key]: event.target.value })}/></Label>)}</div>}
          {stage === 'password' && <Label title="Confirm password"><input className={input} name="confirmation" type="password" autoComplete="new-password" required minLength={10} maxLength={72} placeholder="Repeat your password"/></Label>}
          {error && <p role="alert" className="rounded-xl border border-(--workspace-danger-line) bg-(--workspace-danger-bg) p-3 text-sm leading-relaxed text-(--workspace-danger)">{error}</p>}
          {notice && <p role="status" className="text-sm text-(--workspace-muted)">{notice}</p>}
          <button type="submit" disabled={busy} className={primary}>{busy ? 'Please wait…' : stage === 'login' ? 'Log in' : stage === 'pin' ? 'Verify PIN' : stage === 'profile' ? 'Continue' : stage === 'password' ? 'Save password' : 'Send email PIN'} <span aria-hidden="true">→</span></button>
        </form>}
        {stage === 'pin' && <div className="mt-2 flex flex-wrap items-center gap-x-3"><button type="button" className={`${link} disabled:text-(--workspace-muted)`} disabled={busy || cooldown > 0} onClick={resend}>{cooldown ? `Resend in ${cooldown}s` : 'Resend PIN'}</button><button className={link} disabled={busy} type="button" onClick={() => go(registerFlow ? 'register' : intent === 'recovery' ? 'recovery' : 'email')}>Change email</button></div>}
        {stage === 'login' && <div className="mt-6 border-t border-(--workspace-line) pt-4">
          <button type="button" className={`${link} w-full justify-center rounded-xl border border-(--workspace-line) hover:bg-(--workspace-hover) ${offerPin ? 'bg-(--workspace-hover)' : ''}`} disabled={busy} onClick={() => go('email')}>Continue with an email PIN</button>
          <div className="mt-2 flex flex-wrap items-center justify-center gap-x-2 text-sm text-(--workspace-muted)">New to TrAIder? <button type="button" className={link} disabled={busy} onClick={() => go('register')}>Create an account</button></div>
        </div>}
      </div>
      <footer className="border-t border-(--workspace-line) pt-4 text-sm text-(--workspace-muted)">TrAIder · Forex AI Terminal</footer>
  </>

  const panels = [
    { onRight: registerFlow, content: panelContent, outgoing: false },
    ...(outgoingPanel ? [{ ...outgoingPanel, outgoing: true }] : []),
  ]

  // The middle track is one fifth of the panel width, so the slide travels 120%.
  // Each form spans six tracks' worth of the 11 fractions: the same distance the artwork travels.
  // One animated value moves the artwork and clips the stationary forms at its edges.
  return <main data-workspace-theme={theme} onTransitionEnd={(event) => {
    if (event.target === event.currentTarget && event.propertyName === '--auth-slide-progress') setOutgoingPanel(null)
  }} className={`min-h-dvh overflow-x-clip border-t-2 border-workspace-violet bg-(--workspace-bg) font-sans text-(--workspace-ink) lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,1fr)_minmax(0,5fr)] ${panelMotion} ${registerFlow ? '[--auth-slide-progress:100%]' : '[--auth-slide-progress:0%]'}`}>
    {panels.map(({ onRight, content, outgoing }) => <section
      key={onRight ? 'right' : 'left'}
      ref={outgoing ? undefined : activePanel}
      inert={Boolean(outgoingPanel) || undefined}
      className={`${outgoing ? 'hidden motion-safe:lg:flex' : 'flex'} min-h-dvh min-w-0 flex-col px-5 py-6 sm:px-8 sm:py-8 lg:row-start-1 lg:px-[9.5%] ${onRight ? 'lg:col-[2/4]' : 'lg:col-[1/3]'} ${outgoingPanel ? (onRight ? 'motion-safe:lg:[clip-path:inset(0_0_0_calc(100%_-_var(--auth-slide-progress)))]' : 'motion-safe:lg:[clip-path:inset(0_var(--auth-slide-progress)_0_0)]') : ''}`}>
      {content}
    </section>)}
    <Artwork/>
  </main>
}
