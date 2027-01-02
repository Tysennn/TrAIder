import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'

const root = process.cwd()

function read(relPath) {
  return fs.readFileSync(path.join(root, relPath), 'utf8')
}

test('single-file bridge exists and exposes version + demo-only guards', () => {
  const src = read('public/mt5-bridge.py')
  assert.match(src, /BRIDGE_VERSION = "\d+\.\d+\.\d+"/)
  assert.match(src, /ACCOUNT_TRADE_MODE_DEMO/)
  assert.match(src, /--allow-demo-trading/)
  assert.match(src, /def start_market_backtest/)
  assert.match(src, /def start_all_markets_backtest/)
})

test('sign-in actions validate email, password length, and OTP format', () => {
  const src = read('src/app/(frontend)/auth-actions.ts')
  assert.match(src, /validEmail/)
  assert.match(src, /password\.length < 10/)
  assert.match(src, /\/\^\\d\{6,8\}\$\//)
  assert.match(src, /signOut/)
})

test('connection module keeps credentials safe and exposes pairing + backtest tools', () => {
  const src = read('src/app/(frontend)/mt5.tsx')
  assert.match(src, /traider\.mt5\.bridgeToken/)
  assert.match(src, /traider\.mt5\.savedAccount/)
  assert.match(src, /start_market_backtest/)
  assert.match(src, /start_all_markets_backtest/)
  assert.match(src, /set_demo_symbol/)
  assert.match(src, /set_demo_strategy/)
  assert.match(src, /try \{/)
})

test('market switching uses shared UseMarketButton and blocks unsafe switches', () => {
  const src = read('src/app/(frontend)/use-market.tsx')
  assert.match(src, /Connect MT5 first/)
  assert.match(src, /Demo account only/)
  assert.match(src, /Stop the bot first/)
  assert.match(src, /Close open position first/)
  assert.match(src, /In use/)
  assert.match(src, /stopPropagation/)
})

test('backtest UI shows only GREAT, GOOD, and FAILED verdicts and labels demo trial clearly', () => {
  const src = read('src/app/(frontend)/markets-browser.tsx')
  assert.match(src, /GREAT/)
  assert.match(src, /GOOD/)
  assert.match(src, /FAILED/)
  assert.doesNotMatch(src, /WEAK/)
  assert.doesNotMatch(src, /FAILING/)
  assert.doesNotMatch(src, /CAN'T JUDGE/)
  assert.match(src, /Try on demo/)
  assert.match(src, /Edge is thin and may be luck/)
  assert.match(src, /Research equity mode/)
})

test('strategy-chat enforces persistent server-side rate limit and size caps', () => {
  const src = read('src/app/(frontend)/api/strategy-chat/route.ts')
  assert.match(src, /RATE_LIMIT_MAX = 20/)
  assert.match(src, /chat-rate-limits/)
  assert.match(src, /status: 429/)
  assert.match(src, /status: 413/)
  assert.match(src, /requireLogin/)
})

test('dashboard no longer imports simulated demoSignals or renders fake confidence scores', () => {
  const src = read('src/app/(frontend)/dashboard.tsx')
  assert.doesNotMatch(src, /demoSignals/)
  assert.doesNotMatch(src, /Model confidence/)
  assert.match(src, /Bot Activity Log/)
  assert.match(src, /aria-label="Workspace status"/)
})
