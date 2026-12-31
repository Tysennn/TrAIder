"""Read-only backtest for the EURUSDm H4 EMA 50/200 + H1 20-bar breakout strategy.

Places NO orders. Uses MT5 historical H1 and H4 bars with strict closed-candle
alignment and next-candle execution (no look-ahead bias).
"""

from __future__ import annotations

import argparse
import math
import runpy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import MetaTrader5 as mt5

_bridge = runpy.run_path(str(Path(__file__).resolve().parents[1] / "public" / "mt5-bridge.py"))
evaluate_trend_breakout_signal = _bridge["evaluate_trend_breakout_signal"]

H1_SECONDS = _bridge["H1_SECONDS"]
H4_SECONDS = _bridge["H4_SECONDS"]

# Fixed strategy parameters shared with public/mt5-bridge.py.
H4_EMA_FAST = _bridge["H4_EMA_FAST"]
H4_EMA_SLOW = _bridge["H4_EMA_SLOW"]
H1_ENTRY_LOOKBACK = _bridge["H1_ENTRY_LOOKBACK"]
H1_EXIT_LOOKBACK = _bridge["H1_EXIT_LOOKBACK"]
H1_ATR_PERIOD = _bridge["ATR_PERIOD"]
SL_ATR_MULT = _bridge["ATR_SL_MULTIPLIER"]
TP_R_MULT = _bridge["SL_TP_RR"]
SESSION_START_HOUR = _bridge["SESSION_START_HOUR"]
SESSION_END_HOUR = _bridge["SESSION_END_HOUR"]
WEEKEND_CLOSE_HOUR = _bridge["WEEKEND_CLOSE_HOUR"]

# Fixed risk rules shared with public/mt5-bridge.py.
RISK_PER_TRADE_PCT = _bridge["MAX_RISK_PER_TRADE_PCT"]
MAX_LOT = _bridge["MAX_LOT_SIZE"]
MAX_OPEN_POSITIONS = _bridge["MAX_OPEN_POSITIONS"]
MAX_TRADES_PER_DAY = _bridge["MAX_TRADES_PER_DAY"]
MAX_SPREAD_POINTS = _bridge["MAX_SPREAD_POINTS"]
MAX_DAILY_LOSS_PCT = _bridge["MAX_DAILY_LOSS_PCT"]
MAX_PEAK_DRAWDOWN_PCT = _bridge["MAX_PEAK_DRAWDOWN_PCT"]


def compute_ema(values: list[float], period: int) -> list[float]:
    """Return EMA values aligned to the input list (NaN before warmup)."""
    out = [math.nan] * len(values)
    if period <= 0 or len(values) < period:
        return out
    k = 2.0 / (period + 1.0)
    ema = sum(values[:period]) / period
    out[period - 1] = ema
    for i in range(period, len(values)):
        ema = (values[i] - ema) * k + ema
        out[i] = ema
    return out


def compute_atr(bars: list[dict[str, Any]], period: int) -> list[float]:
    """Return simple-average ATR aligned to bars (NaN before warmup)."""
    out = [math.nan] * len(bars)
    if len(bars) < period + 1:
        return out
    trs = [math.nan]
    for i in range(1, len(bars)):
        high = bars[i]["high"]
        low = bars[i]["low"]
        prev_close = bars[i - 1]["close"]
        trs.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    window_sum = sum(trs[1 : period + 1])
    out[period] = window_sum / period
    for i in range(period + 1, len(bars)):
        window_sum += trs[i] - trs[i - period]
        out[i] = window_sum / period
    return out


def floor_to_step(value: float, step: float) -> float:
    if step <= 0:
        return 0.0
    steps = math.floor((value + 1e-12) / step)
    return round(steps * step, 8)


def calc_lot_size(
    *,
    equity: float,
    sl_dist: float,
    spread_points: float,
    slippage_points: float,
    commission_per_lot: float,
    point: float,
    tick_value: float,
    tick_size: float,
    volume_min: float,
    volume_max: float,
    volume_step: float,
) -> tuple[float, float]:
    """Return (lot, money_at_risk) where risk includes spread, slippage and commission.

    Returns (0.0, min_lot_risk) if even volume_min risks more than 1% of equity.
    """
    value_per_price_unit_per_lot = tick_value / tick_size
    adverse_cost_price = (spread_points + slippage_points) * point
    loss_per_lot = (sl_dist + adverse_cost_price) * value_per_price_unit_per_lot + commission_per_lot
    if loss_per_lot <= 0 or equity <= 0:
        return 0.0, 0.0

    max_risk_money = equity * RISK_PER_TRADE_PCT
    min_lot_risk = loss_per_lot * volume_min
    if min_lot_risk > max_risk_money:
        return 0.0, min_lot_risk

    raw_lot = max_risk_money / loss_per_lot
    capped = min(raw_lot, MAX_LOT, volume_max)
    lot = floor_to_step(capped, volume_step)
    if lot < volume_min:
        return 0.0, min_lot_risk
    return lot, lot * loss_per_lot


@dataclass
class Trade:
    side: str
    entry_time: int
    exit_time: int
    entry_price: float
    exit_price: float
    lot: float
    pnl: float
    reason: str


@dataclass
class SegmentStats:
    label: str
    start_time: int
    end_time: int
    start_equity: float
    end_equity: float
    peak_equity: float
    max_drawdown_abs: float
    max_drawdown_pct: float
    trades: list[Trade] = field(default_factory=list)
    skipped_risk: int = 0
    skipped_spread: int = 0
    skipped_daily_loss: int = 0
    skipped_daily_trades: int = 0
    skipped_peak_dd: int = 0
    skipped_weekend: int = 0
    halted_by_dd: bool = False

    def summary(self) -> dict[str, Any]:
        count = len(self.trades)
        wins = [t for t in self.trades if t.pnl > 0]
        losses = [t for t in self.trades if t.pnl < 0]
        gross_win = sum(t.pnl for t in wins)
        gross_loss = abs(sum(t.pnl for t in losses))
        net = self.end_equity - self.start_equity
        profit_factor = (gross_win / gross_loss) if gross_loss > 0 else (math.inf if gross_win > 0 else 0.0)
        return {
            "label": self.label,
            "start": datetime.fromtimestamp(self.start_time, tz=timezone.utc).strftime("%Y-%m-%d"),
            "end": datetime.fromtimestamp(self.end_time, tz=timezone.utc).strftime("%Y-%m-%d"),
            "start_equity": self.start_equity,
            "end_equity": self.end_equity,
            "trades": count,
            "wins": len(wins),
            "losses": len(losses),
            "win_rate_pct": (len(wins) / count * 100.0) if count else 0.0,
            "profit_factor": profit_factor,
            "net_abs": net,
            "net_pct": (net / self.start_equity * 100.0) if self.start_equity > 0 else 0.0,
            "max_dd_abs": self.max_drawdown_abs,
            "max_dd_pct": self.max_drawdown_pct * 100.0,
            "skipped_risk": self.skipped_risk,
            "skipped_spread": self.skipped_spread,
            "skipped_daily_loss": self.skipped_daily_loss,
            "skipped_daily_trades": self.skipped_daily_trades,
            "skipped_peak_dd": self.skipped_peak_dd,
            "halted_by_dd": self.halted_by_dd,
        }


def run_segment(
    label: str,
    h1_bars: list[dict[str, Any]],
    start_idx: int,
    end_idx: int,
    h4_bars: list[dict[str, Any]],
    h4_ema_fast: list[float],
    h4_ema_slow: list[float],
    h1_atr: list[float],
    *,
    initial_equity: float,
    point: float,
    tick_value: float,
    tick_size: float,
    volume_min: float,
    volume_max: float,
    volume_step: float,
    slippage_points: float,
    commission_per_lot: float,
) -> SegmentStats:
    stats = SegmentStats(
        label=label,
        start_time=h1_bars[start_idx]["time"],
        end_time=h1_bars[end_idx - 1]["time"],
        start_equity=initial_equity,
        end_equity=initial_equity,
        peak_equity=initial_equity,
        max_drawdown_abs=0.0,
        max_drawdown_pct=0.0,
    )
    value_per_price_unit_per_lot = tick_value / tick_size
    equity = initial_equity
    peak_equity = initial_equity
    open_pos: dict[str, Any] | None = None
    pending_entry: dict[str, Any] | None = None
    pending_exit_reason: str | None = None

    current_day: str | None = None
    day_start_equity = initial_equity
    trades_today = 0

    # Pointer to last strictly closed H4 bar relative to current H1 bar close.
    h4_ptr = -1
    h4_count = len(h4_bars)

    def record_equity(val: float) -> None:
        nonlocal peak_equity
        if val > peak_equity:
            peak_equity = val
        dd_abs = peak_equity - val
        dd_pct = (dd_abs / peak_equity) if peak_equity > 0 else 0.0
        if dd_abs > stats.max_drawdown_abs:
            stats.max_drawdown_abs = dd_abs
        if dd_pct > stats.max_drawdown_pct:
            stats.max_drawdown_pct = dd_pct
        if dd_pct >= MAX_PEAK_DRAWDOWN_PCT:
            stats.halted_by_dd = True

    def close_position(exit_price: float, exit_time: int, reason: str, lot: float) -> None:
        nonlocal equity, open_pos
        assert open_pos is not None
        direction = 1.0 if open_pos["side"] == "Buy" else -1.0
        gross = (exit_price - open_pos["entry_price"]) * direction * value_per_price_unit_per_lot * lot
        pnl = gross - (commission_per_lot * lot)
        equity += pnl
        stats.trades.append(Trade(
            side=open_pos["side"],
            entry_time=open_pos["entry_time"],
            exit_time=exit_time,
            entry_price=open_pos["entry_price"],
            exit_price=exit_price,
            lot=lot,
            pnl=pnl,
            reason=reason,
        ))
        open_pos = None
        record_equity(equity)

    for i in range(start_idx, end_idx):
        bar = h1_bars[i]
        bar_time = bar["time"]
        bar_dt = datetime.fromtimestamp(bar_time, tz=timezone.utc)
        day_str = bar_dt.strftime("%Y-%m-%d")
        if day_str != current_day:
            current_day = day_str
            day_start_equity = equity
            trades_today = 0

        spread_pts = float(bar["spread"])
        half_spread = (spread_pts * point) / 2.0
        slip_price = slippage_points * point

        # 1) Execute pending exit at the OPEN of this candle (no look-ahead).
        if pending_exit_reason is not None and open_pos is not None:
            if open_pos["side"] == "Buy":
                exit_price = bar["open"] - half_spread - slip_price
            else:
                exit_price = bar["open"] + half_spread + slip_price
            close_position(exit_price, bar_time, pending_exit_reason, open_pos["lot"])
            pending_exit_reason = None

        # 2) Execute pending entry at the OPEN of this candle (no look-ahead).
        if pending_entry is not None and open_pos is None:
            side = pending_entry["side"]
            sl_dist = pending_entry["sl_dist"]
            tp_dist = pending_entry["tp_dist"]
            if spread_pts > MAX_SPREAD_POINTS:
                stats.skipped_spread += 1
            elif stats.halted_by_dd:
                stats.skipped_peak_dd += 1
            elif day_start_equity > 0 and (day_start_equity - equity) / day_start_equity >= MAX_DAILY_LOSS_PCT:
                stats.skipped_daily_loss += 1
            elif trades_today >= MAX_TRADES_PER_DAY:
                stats.skipped_daily_trades += 1
            else:
                lot, _risk = calc_lot_size(
                    equity=equity,
                    sl_dist=sl_dist,
                    spread_points=spread_pts,
                    slippage_points=slippage_points,
                    commission_per_lot=commission_per_lot,
                    point=point,
                    tick_value=tick_value,
                    tick_size=tick_size,
                    volume_min=volume_min,
                    volume_max=volume_max,
                    volume_step=volume_step,
                )
                if lot <= 0:
                    stats.skipped_risk += 1
                else:
                    if side == "Buy":
                        entry_price = bar["open"] + half_spread + slip_price
                        sl_price = entry_price - sl_dist
                        tp_price = entry_price + tp_dist
                    else:
                        entry_price = bar["open"] - half_spread - slip_price
                        sl_price = entry_price + sl_dist
                        tp_price = entry_price - tp_dist
                    open_pos = {
                        "side": side,
                        "entry_time": bar_time,
                        "entry_price": entry_price,
                        "sl": sl_price,
                        "tp": tp_price,
                        "lot": lot,
                    }
                    trades_today += 1
            pending_entry = None

        # 3) Check intrabar SL / TP (conservative: stop-loss checked first on ties).
        if open_pos is not None:
            if open_pos["side"] == "Buy":
                low_bid = bar["low"] - half_spread
                high_bid = bar["high"] - half_spread
                if low_bid <= open_pos["sl"]:
                    close_position(open_pos["sl"] - slip_price, bar_time, "SL", open_pos["lot"])
                elif high_bid >= open_pos["tp"]:
                    close_position(open_pos["tp"], bar_time, "TP", open_pos["lot"])
            else:
                high_ask = bar["high"] + half_spread
                low_ask = bar["low"] + half_spread
                if high_ask >= open_pos["sl"]:
                    close_position(open_pos["sl"] + slip_price, bar_time, "SL", open_pos["lot"])
                elif low_ask <= open_pos["tp"]:
                    close_position(open_pos["tp"], bar_time, "TP", open_pos["lot"])

        # Advance closed H4 pointer to bars strictly closed by the close of H1 bar i.
        h1_close_time = bar_time + H1_SECONDS
        while h4_ptr + 1 < h4_count and (h4_bars[h4_ptr + 1]["time"] + H4_SECONDS) <= h1_close_time:
            h4_ptr += 1

        # Evaluate signals at close of bar i (to execute on bar i + 1) using shared bridge rules.
        if i + 1 >= end_idx:
            continue

        prev_10_high = max(h1_bars[j]["high"] for j in range(i - H1_EXIT_LOOKBACK, i))
        prev_10_low = min(h1_bars[j]["low"] for j in range(i - H1_EXIT_LOOKBACK, i))
        prev_20_high = max(h1_bars[j]["high"] for j in range(i - H1_ENTRY_LOOKBACK, i))
        prev_20_low = min(h1_bars[j]["low"] for j in range(i - H1_ENTRY_LOOKBACK, i))
        fast = h4_ema_fast[h4_ptr] if h4_ptr >= H4_EMA_SLOW else math.nan
        slow = h4_ema_slow[h4_ptr] if h4_ptr >= H4_EMA_SLOW else math.nan
        sig = evaluate_trend_breakout_signal(
            h4_fast=fast,
            h4_slow=slow,
            h1_close=bar["close"],
            prev_20_high=prev_20_high,
            prev_20_low=prev_20_low,
            prev_10_high=prev_10_high,
            prev_10_low=prev_10_low,
        )

        # Weekend close rule: Friday >= 20:00 UTC.
        is_weekend_close = (bar_dt.weekday() == 4 and bar_dt.hour >= WEEKEND_CLOSE_HOUR)
        if open_pos is not None:
            if is_weekend_close:
                pending_exit_reason = "Weekend"
                continue
            if open_pos["side"] == "Buy" and sig["exitLong"]:
                pending_exit_reason = "Exit10Low"
            elif open_pos["side"] == "Sell" and sig["exitShort"]:
                pending_exit_reason = "Exit10High"
            continue

        # New entry evaluation (only if flat, in session, not Friday weekend close).
        if is_weekend_close:
            continue
        if not (SESSION_START_HOUR <= bar_dt.hour < SESSION_END_HOUR):
            continue
        atr = h1_atr[i]
        if not (math.isfinite(atr) and atr > 0):
            continue

        if sig["entry"] is not None:
            sl_dist = atr * SL_ATR_MULT
            tp_dist = sl_dist * TP_R_MULT
            pending_entry = {"side": sig["entry"], "sl_dist": sl_dist, "tp_dist": tp_dist}

    # Mark any open position at end of segment at final close so equity is complete.
    if open_pos is not None:
        last_bar = h1_bars[end_idx - 1]
        half_spread = (float(last_bar["spread"]) * point) / 2.0
        exit_price = last_bar["close"] - half_spread if open_pos["side"] == "Buy" else last_bar["close"] + half_spread
        close_position(exit_price, last_bar["time"], "EndOfTest", open_pos["lot"])

    stats.end_equity = equity
    stats.peak_equity = peak_equity
    return stats


def print_report(summary: dict[str, Any]) -> None:
    pf = "inf" if math.isinf(summary["profit_factor"]) else f"{summary['profit_factor']:.2f}"
    print(f"\n=== {summary['label']} ({summary['start']} to {summary['end']}) ===")
    print(f"Equity:         ${summary['start_equity']:.2f} -> ${summary['end_equity']:.2f}")
    print(f"Trades:         {summary['trades']} (wins: {summary['wins']}, losses: {summary['losses']})")
    print(f"Win rate:       {summary['win_rate_pct']:.2f}%")
    print(f"Profit factor:  {pf}")
    print(f"Net result:     ${summary['net_abs']:+.2f} ({summary['net_pct']:+.2f}%)")
    print(f"Max drawdown:   ${summary['max_dd_abs']:.2f} ({summary['max_dd_pct']:.2f}%)" + (" [HALTED 10% DD]" if summary["halted_by_dd"] else ""))
    print(f"Skipped (risk): {summary['skipped_risk']} (min lot > 1% equity)")
    print(f"Skipped (other): spread={summary['skipped_spread']}, daily_loss={summary['skipped_daily_loss']}, daily_trades={summary['skipped_daily_trades']}, peak_dd={summary['skipped_peak_dd']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only EURUSDm H4/H1 trend-breakout backtest")
    parser.add_argument("--symbol", default="EURUSDm")
    parser.add_argument("--years", type=float, default=3.5, help="Years of history to load (default 3.5)")
    parser.add_argument("--equity", type=float, default=None, help="Starting equity (defaults to live MT5 account equity)")
    parser.add_argument("--slippage-points", type=float, default=5.0, help="Slippage in broker points per fill (default 5 = 0.5 pip)")
    parser.add_argument("--commission-per-lot", type=float, default=0.0, help="Round-trip commission USD per 1.00 lot (default 0.0 for Exness Standard)")
    args = parser.parse_args()

    if not mt5.initialize(timeout=10000):
        raise SystemExit(f"Failed to initialize MT5: {mt5.last_error()}")
    try:
        account = mt5.account_info()
        info = mt5.symbol_info(args.symbol)
        if info is None:
            raise SystemExit(f"Symbol {args.symbol} not found in MT5.")
        if not info.visible:
            mt5.symbol_select(args.symbol, True)

        end_dt = datetime.now(timezone.utc)
        start_dt = end_dt - timedelta(days=int(args.years * 365.25))
        h1_raw = mt5.copy_rates_range(args.symbol, mt5.TIMEFRAME_H1, start_dt, end_dt)
        h4_raw = mt5.copy_rates_range(args.symbol, mt5.TIMEFRAME_H4, start_dt - timedelta(days=120), end_dt)
        if h1_raw is None or h4_raw is None or len(h1_raw) < 1000 or len(h4_raw) < H4_EMA_SLOW + 10:
            raise SystemExit("Insufficient MT5 history returned for backtest.")

        h1_bars = [
            {
                "time": int(b["time"]),
                "open": float(b["open"]),
                "high": float(b["high"]),
                "low": float(b["low"]),
                "close": float(b["close"]),
                "spread": int(b["spread"]) if int(b["spread"]) > 0 else int(info.spread),
            }
            for b in h1_raw
        ]
        h4_bars = [
            {
                "time": int(b["time"]),
                "open": float(b["open"]),
                "high": float(b["high"]),
                "low": float(b["low"]),
                "close": float(b["close"]),
            }
            for b in h4_raw
        ]

        h1_bars.sort(key=lambda b: b["time"])
        h4_bars.sort(key=lambda b: b["time"])

        initial_equity = float(args.equity) if args.equity is not None else float(account.equity)
        h4_fast = compute_ema([b["close"] for b in h4_bars], H4_EMA_FAST)
        h4_slow = compute_ema([b["close"] for b in h4_bars], H4_EMA_SLOW)
        h1_atr = compute_atr(h1_bars, H1_ATR_PERIOD)

        # Warmup start index (ensure H1 lookbacks and ATR are ready).
        warmup_start = max(H1_ENTRY_LOOKBACK, H1_EXIT_LOOKBACK, H1_ATR_PERIOD) + 1
        total_eval = len(h1_bars) - warmup_start
        split_idx = warmup_start + int(total_eval * 0.70)

        print(f"Symbol: {args.symbol} | H1 bars: {len(h1_bars)} | H4 bars: {len(h4_bars)}")
        print(f"Broker specs: point={info.point}, tick_value={info.trade_tick_value}, tick_size={info.trade_tick_size}, "
              f"vol_min={info.volume_min}, vol_step={info.volume_step}, vol_max={info.volume_max}")
        print(f"Assumptions: starting_equity=${initial_equity:.2f}, slippage={args.slippage_points} pts/fill, "
              f"commission=${args.commission_per_lot:.2f}/lot round-trip, spread=MT5 historical bar spread")
        print("Note: Historical high-impact EUR/USD news timestamps are unavailable from MT5; news filter NOT applied in backtest.")

        common = dict(
            h4_bars=h4_bars,
            h4_ema_fast=h4_fast,
            h4_ema_slow=h4_slow,
            h1_atr=h1_atr,
            initial_equity=initial_equity,
            point=float(info.point),
            tick_value=float(info.trade_tick_value),
            tick_size=float(info.trade_tick_size),
            volume_min=float(info.volume_min),
            volume_max=float(info.volume_max),
            volume_step=float(info.volume_step),
            slippage_points=float(args.slippage_points),
            commission_per_lot=float(args.commission_per_lot),
        )

        old_stats = run_segment("Older 70% (in-sample)", h1_bars, warmup_start, split_idx, **common)
        new_stats = run_segment("Newest 30% (out-of-sample)", h1_bars, split_idx, len(h1_bars), **common)

        print_report(old_stats.summary())
        print_report(new_stats.summary())
        print("\nBacktest complete. No orders were placed.")
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()
