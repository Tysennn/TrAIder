# TrAIder

TrAIder is a **demo-account learning project** for exploring MetaTrader 5 (MT5) market data, disciplined risk sizing, walk-forward backtesting, and automated demo execution on Windows.

> **Important:** TrAIder is strictly for education and testing on **MT5 DEMO accounts**. It makes **no promises of profit or earnings**, and real accounts are permanently blocked from order execution inside the local bridge.

## Architecture

- **Web app (`src/app/(frontend)`)**: Next.js + Payload CMS workspace showing live MT5 charts, account overview, market search & recommendations, Strategy Library (`Knowledge Base → Strategies`), Strategy Chat, Decision Log (real bridge bot activity + MT5 deal history), and the Demo Trading Desk.
- **Local Windows bridge (`public/mt5-bridge.py`)**: Single downloadable Python file bound to `127.0.0.1:8765`. Exposes MCP tools over HTTP after one-time 4-digit browser approval.
  - Enforces demo-only execution (`ACCOUNT_TRADE_MODE_DEMO`), `--allow-demo-trading`, symbol/account matching, risk limits, news blackout windows, and backtest gating.
  - Runs the in-bridge bot loop, 30-day expiring backtest store, persistent all-markets backtest queue, and hourly news calendar fetcher (`%LOCALAPPDATA%/TrAIder/`).
- **Database (`src/payload.config.ts`)**: Uses **Supabase Postgres** whenever `DATABASE_URI` starts with `postgres://` or `postgresql://`, or local SQLite (`file:./payload.db`) for local development.
- **Auth**: Supabase Auth for web sign-in (email/password + OTP PIN) and Payload Admin auth for managing Knowledge Base collections (`MarketStats`, `MarketPatterns`, `TradingStrategies`, `ForexSignals`).

## Environment Variables

Copy `.env.example` to `.env` (never commit real secrets):

| Variable | Purpose |
| --- | --- |
| `PAYLOAD_SECRET` | Long random secret used by Payload CMS |
| `DATABASE_URI` | Supabase Postgres URI (required for persistent storage on Vercel) |
| `NEXT_PUBLIC_SUPABASE_URL` | Supabase project URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase anon/publishable key |
| `OPENAI_API_KEY` | Optional; enables OpenAI replies in Strategy Chat (local fallback if unset) |
| `OPENAI_MODEL` | Optional; defaults to `gpt-4o-mini` |

## Setup

### 1. Web app
```bash
pnpm install
pnpm dev
```

### 2. Local MT5 bridge (Windows)
1. Open the MetaTrader 5 desktop app and sign in to your **Exness DEMO** account.
2. Download `public/mt5-bridge.py` from the **MCP Connector** page in the web app.
3. Install dependencies and start the bridge:
```powershell
py -m pip install MetaTrader5 "mcp>=1.12,<2"
py mt5-bridge.py --origin "https://your-app-origin" --allow-demo-trading
```
Omit `--allow-demo-trading` to run in read-only mode. Run with `--reset` to revoke all paired browsers.

## Backtesting & Bot Rules

- **4 fixed strategies** inside the bridge: Trend Breakout (A), London Range Breakout (B), Range Reversion (C), and Trend Pullback (D). Editing text in the Knowledge Base **never** alters bridge execution.
- **History**: Downloads up to 5 years of M15/H1/H4 candles (plus warm-up) in chunks from MT5, using M1 candles when available to resolve intrabar stop vs target hits (otherwise assumes stop first). Never fabricates or scrapes prices.
- **Verdicts**:
  - `GOOD`: passes 70/30 out-of-sample rules (≥30 trades in newest 30%, positive net, PF ≥ 1.2, DD ≤ 10%, profitable older 70%), profitable in most walk-forward periods, profitable with +50% costs, and 95% confidence range strictly above zero. **Only `GOOD` (non-research) unlocks the bot.**
  - `WEAK`: profitable overall but misses one or more robustness checks.
  - `FAILING`: loses money after costs.
  - `CAN'T JUDGE`: insufficient data or too few trades.
- **Risk limits**: max 1% equity risk per trade (including spread, slippage, and commission), max 0.10 lot, 1 open position, 2 trades/day, 3% daily loss limit, 10% peak drawdown halt, ±30 min high-impact news blackout.

## Known Limits

- Live bot execution requires the Windows PC, MetaTrader 5 terminal, and `mt5-bridge.py` to stay running.
- Historical high-impact news timestamps are not provided by MT5, so backtests do not apply the news blackout filter.
- Testing many markets and strategies increases the chance that some appear `GOOD` purely by luck.
- Strategy Chat is rate-limited to 20 requests per user per hour with a persistent store (`chat-rate-limits`).
- No guaranteed performance, financial advice, or real-account trading support.

## Checks & Tests

```bash
# Python bridge unit tests
py -m unittest discover -s tests -v

# Web contract tests
node --test tests/web-contracts.test.mjs

# TypeScript check
pnpm exec tsc --noEmit
```

GitHub Actions (`.github/workflows/ci.yml`) runs these checks automatically on every push to `main` and every pull request.
