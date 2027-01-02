"""Run on the Windows PC where you are signed in to MetaTrader 5."""

import argparse
import asyncio
import hashlib
import json
import math
import os
import re
import secrets
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from threading import Lock
from typing import Any, Callable
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


HOST = "127.0.0.1"
PORT = 8765
MCP_PATH = "/mcp"
PAIR_PATH = "/pair"
BRIDGE_VERSION = "2.10.0"
MAX_UPDATE_BODY_BYTES = 512 * 1024
MAX_PAIR_BODY_BYTES = 256
PAIR_TIMEOUT_SECONDS = 60.0
PAIR_RATE_LIMIT_SECONDS = 5.0
TOKEN_TTL_SECONDS = 30 * 24 * 60 * 60
SCOPE_READ = "read"
SCOPE_DEMO_TRADING = "demo_trading"

BOT_MAGIC = 20261231
DEFAULT_DEMO_SYMBOL = "EURUSDm"
RECOMMENDATION_SYMBOLS = (
    "EURUSDm",
    "GBPUSDm",
    "AUDUSDm",
    "USDCADm",
    "USDJPYm",
    "XAUUSDm",
    "BTCUSDm",
)
SYMBOL_CURRENCIES: dict[str, tuple[str, ...]] = {
    "EURUSDm": ("EUR", "USD"),
    "GBPUSDm": ("GBP", "USD"),
    "AUDUSDm": ("AUD", "USD"),
    "USDCADm": ("USD", "CAD"),
    "USDJPYm": ("USD", "JPY"),
    "XAUUSDm": ("XAU", "USD"),
    "BTCUSDm": ("BTC", "USD"),
}
BACKTEST_YEARS = 5.0
BACKTEST_H4_WARMUP_DAYS = 120
BACKTEST_H1_WARMUP_DAYS = 15
BACKTEST_M15_WARMUP_DAYS = 3
HISTORY_FETCH_TIME_LIMIT_SECONDS = 90.0
HISTORY_RETRY_WAIT_SECONDS = 0.75
HISTORY_CHUNK_MAX_RETRIES = 3
RECOMMENDED_MAX_BARS = 100000
BACKTEST_MIN_SPAN_DAYS = 950
BACKTEST_PASS_TTL_SECONDS = 30 * 24 * 60 * 60
BACKTEST_MIN_NEW_TRADES = 30
BACKTEST_GREAT_MIN_PF = 1.2
BACKTEST_GOOD_MIN_PF = 1.1
BACKTEST_MIN_PROFIT_FACTOR = BACKTEST_GREAT_MIN_PF
BACKTEST_MAX_DD_PCT = 10.0
BACKTEST_MIN_H1_BARS = 1000
BACKTEST_COST_STRESS_MULT = 1.5
BACKTEST_WF_PERIODS = 4
VERDICT_GREAT = "GREAT"
VERDICT_GOOD = "GOOD"
VERDICT_FAILED = "FAILED"
MAX_SPREAD_PCT_OF_STOP = 10.0
MAX_RECOMMENDATION_SYMBOLS = 20
MARKETS_PAGE_SIZE = 50
MARKET_CATEGORIES = ("Forex", "Metals", "Crypto", "Indices", "Stocks", "Other")
DEMO_LOT_SIZE = 0.01  # Fallback display only; actual lot is dynamically calculated from equity.
MAX_LOT_SIZE = 0.10
MAX_OPEN_POSITIONS = 1
MAX_TRADES_PER_DAY = 2
MAX_DAILY_LOSS_PCT = 0.03
MAX_PEAK_DRAWDOWN_PCT = 0.10
MAX_RISK_PER_TRADE_PCT = 0.01
MAX_SPREAD_POINTS = 20
SLIPPAGE_POINTS = 5.0
COMMISSION_PER_LOT = 0.0
ATR_PERIOD = 14
ATR_SL_MULTIPLIER = 1.5
SL_TP_RR = 2.0
H4_EMA_FAST = 50
H4_EMA_SLOW = 200
H1_ENTRY_LOOKBACK = 20
H1_EXIT_LOOKBACK = 10
BOT_H4_CANDLE_COUNT = 260
MIN_H4_CANDLES = 205
BOT_H1_CANDLE_COUNT = 60
MIN_H1_CANDLES = 25
H1_SECONDS = 3600
H4_SECONDS = 4 * 3600
M15_SECONDS = 900
MAX_CANDLE_STALE_SECONDS = 2 * H1_SECONDS
SESSION_START_HOUR = 8
SESSION_END_HOUR = 16
DAY_TRADE_CLOSE_HOUR = 17
WEEKEND_CLOSE_HOUR = 17

STRATEGY_TREND_BREAKOUT = "trend_breakout"
STRATEGY_LONDON_RANGE = "london_range_breakout"
STRATEGY_RANGE_REVERSION = "range_reversion"
STRATEGY_TREND_PULLBACK = "trend_pullback"
VALID_STRATEGIES = (
    STRATEGY_TREND_BREAKOUT,
    STRATEGY_LONDON_RANGE,
    STRATEGY_RANGE_REVERSION,
    STRATEGY_TREND_PULLBACK,
)

# Fixed parameters for intraday strategies B, C, D (never tuned per market).
INTRADAY_ENTRY_START_HOUR = 8
INTRADAY_ENTRY_END_HOUR = 16
INTRADAY_CLOSE_HOUR = 17

LRB_RANGE_START_HOUR = 6
LRB_RANGE_END_HOUR = 8
LRB_ENTRY_END_HOUR = 11
LRB_RR = 1.5

RR_ADX_PERIOD = 14
RR_ADX_MAX = 20.0
RR_BB_PERIOD = 20
RR_BB_STD = 2.0
RR_RSI_PERIOD = 14
RR_RSI_LOW = 30.0
RR_RSI_HIGH = 70.0
RR_SL_ATR_MULT = 1.5

TPB_H1_EMA_FAST = 50
TPB_H1_EMA_SLOW = 200
TPB_M15_EMA = 20
TPB_SL_ATR_MULT = 1.5
TPB_RR = 1.5

BACKTEST_MIN_M15_BARS = 2000

STRATEGY_LIBRARY: tuple[dict[str, Any], ...] = (
    {
        "id": STRATEGY_TREND_BREAKOUT,
        "code": "A",
        "name": "Trend Breakout",
        "timeframe": "1H",
        "direction": "Both",
        "rules": "H4 EMA 50/200 defines trend (buy only above, sell only below). H1 close breaks previous 20-bar high/low. Stop: 1.5 x H1 ATR(14). Target: 2R. Exit on opposite H1 10-bar high/low. Entries: 08:00-16:00 UTC. Close all positions by 17:00 UTC (no overnight/weekend holds).",
        "riskRules": "Max 1% equity risk at stop (incl. costs), max 0.10 lot, 1 open position, 2 trades/day, 3% daily loss limit, 10% peak drawdown halt, news blackout ±30m.",
        "label": "Unproven until tested",
    },
    {
        "id": STRATEGY_LONDON_RANGE,
        "code": "B",
        "name": "London Range Breakout",
        "timeframe": "15M",
        "direction": "Both",
        "rules": "Range = 06:00-08:00 UTC on M15. Enter on the first M15 close outside the range during 08:00-11:00 UTC. Stop: opposite side of the range. Target: 1.5R. Close by 17:00 UTC.",
        "riskRules": "Max 1% equity risk at stop (incl. costs), max 0.10 lot, 1 open position, 2 trades/day, 3% daily loss limit, 10% peak drawdown halt, news blackout ±30m.",
        "label": "Unproven until tested",
    },
    {
        "id": STRATEGY_RANGE_REVERSION,
        "code": "C",
        "name": "Range Reversion",
        "timeframe": "15M",
        "direction": "Both",
        "rules": "M15 only when ADX(14) < 20. Buy on close below Bollinger(20,2) with RSI(14) < 30; sell on close above Bollinger(20,2) with RSI(14) > 70. Stop: 1.5 x M15 ATR(14). Exit at middle band (SMA 20). Entries: 08:00-16:00 UTC, close by 17:00 UTC.",
        "riskRules": "Max 1% equity risk at stop (incl. costs), max 0.10 lot, 1 open position, 2 trades/day, 3% daily loss limit, 10% peak drawdown halt, news blackout ±30m.",
        "label": "Unproven until tested",
    },
    {
        "id": STRATEGY_TREND_PULLBACK,
        "code": "D",
        "name": "Trend Pullback",
        "timeframe": "15M",
        "direction": "Both",
        "rules": "H1 EMA 50/200 sets direction. On M15 enter when price pulls back to EMA 20 and closes back in that direction. Stop: 1.5 x M15 ATR(14). Target: 1.5R. Entries: 08:00-16:00 UTC, close by 17:00 UTC.",
        "riskRules": "Max 1% equity risk at stop (incl. costs), max 0.10 lot, 1 open position, 2 trades/day, 3% daily loss limit, 10% peak drawdown halt, news blackout ±30m.",
        "label": "Unproven until tested",
    },
)
STRATEGY_NAME_BY_ID: dict[str, str] = {s["id"]: s["name"] for s in STRATEGY_LIBRARY}
NEWS_FEED_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
NEWS_FETCH_INTERVAL_SECONDS = 3600.0
MAX_NEWS_BODY_BYTES = 2 * 1024 * 1024
NEWS_WINDOW_SECONDS = 30 * 60
NEWS_CACHE_MAX_AGE_SECONDS = 24 * 3600
BOT_POLL_SECONDS = 30.0
MAX_BOT_LOG_ENTRIES = 100
MAX_REQUEST_IDS = 200
DEVIATION_POINTS = 20

PAIRS = ("EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD")
TIMEFRAMES = {"15M": "M15", "1H": "H1", "4H": "H4", "1D": "D1", "1W": "W1"}

RETCODE_MESSAGES = {
    10004: "Requote from broker.",
    10006: "Request rejected by broker.",
    10007: "Request canceled by trader.",
    10008: "Order placed.",
    10009: "Order executed.",
    10010: "Order only partially filled.",
    10011: "Request processing error.",
    10012: "Request timed out.",
    10013: "Invalid order request.",
    10014: "Invalid volume.",
    10015: "Invalid price.",
    10016: "Invalid stop-loss or take-profit distance.",
    10017: "Trading is disabled for this symbol or account.",
    10018: "Market is closed.",
    10019: "Not enough funds to open this position.",
    10020: "Prices changed.",
    10021: "No quotes available to process request.",
    10022: "Invalid expiration.",
    10023: "Order state changed.",
    10024: "Too many trade requests.",
    10025: "No changes in request.",
    10026: "AutoTrading disabled by broker server.",
    10027: "AutoTrading disabled in the MT5 terminal.",
    10028: "Request locked for processing.",
    10029: "Order or position frozen.",
    10030: "Unsupported order filling mode.",
    10031: "No connection to trade server.",
    10032: "Allowed only for real accounts.",
    10033: "Order count limit reached.",
    10034: "Volume limit reached.",
    10035: "Invalid or prohibited order type.",
    10036: "Position is already closed.",
    10038: "Close volume exceeds current position volume.",
    10039: "A close order already exists for this position.",
    10040: "Maximum number of positions reached.",
    10041: "Order activation request rejected.",
    10042: "Only long positions are allowed.",
    10043: "Only short positions are allowed.",
    10044: "Only closing positions is allowed.",
    10045: "Only FIFO closing is allowed.",
    10046: "Hedged positions are prohibited.",
}

DEAL_REASON_LABELS = {
    0: "desktop",
    1: "phone",
    2: "web",
    3: "bot",
    4: "stop-loss",
    5: "take-profit",
    6: "stop-out",
}


def default_store_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    return base / "TrAIder" / "paired.json"


def default_demo_state_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    return base / "TrAIder" / "demo-state.json"


def default_news_calendar_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    return base / "TrAIder" / "news-calendar.json"


def default_backtest_store_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    return base / "TrAIder" / "backtests.json"


def default_backtest_queue_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    return base / "TrAIder" / "backtest-queue.json"


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix=f"{path.stem}-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def normalized_sha256(data: bytes) -> str:
    """SHA-256 hash normalizing CRLF to LF so Windows/Unix checkouts match."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def bridge_file_hash(script_path: Path | None = None) -> str:
    target = script_path if script_path is not None else Path(__file__).resolve()
    try:
        return normalized_sha256(target.read_bytes())
    except OSError:
        return ""


def _default_fetch_bridge(url: str) -> bytes:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.path != "/mt5-bridge.py":
        raise ValueError("Refused invalid update URL.")
    req = Request(url, headers={"Cache-Control": "no-cache", "User-Agent": f"TrAIder-MT5-Bridge/{BRIDGE_VERSION}"})
    with urlopen(req, timeout=20) as resp:
        data = resp.read(MAX_UPDATE_BODY_BYTES + 1)
        if len(data) > MAX_UPDATE_BODY_BYTES:
            raise ValueError("Downloaded bridge file exceeds size limit.")
        return data


def stage_self_update(
    origin: str,
    script_path: Path | None = None,
    *,
    fetch_fn: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    """Download and validate a bridge update without modifying the file yet."""
    target = script_path if script_path is not None else Path(__file__).resolve()
    clean_origin = origin.rstrip("/")
    parsed = urlsplit(clean_origin)
    if parsed.scheme != "https" or not parsed.hostname or clean_origin != f"https://{parsed.netloc}":
        return {"status": "error", "message": "Self-update requires an exact HTTPS origin."}

    update_url = f"{clean_origin}/mt5-bridge.py"
    fetcher = fetch_fn if fetch_fn is not None else _default_fetch_bridge
    try:
        new_bytes = fetcher(update_url)
    except Exception as exc:
        return {"status": "error", "message": f"Failed to download update: {exc}"}

    if not isinstance(new_bytes, (bytes, bytearray)) or len(new_bytes) == 0:
        return {"status": "error", "message": "Downloaded bridge file is empty."}
    if len(new_bytes) > MAX_UPDATE_BODY_BYTES:
        return {"status": "error", "message": "Downloaded bridge file exceeds size limit."}

    try:
        source_text = new_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return {"status": "error", "message": "Downloaded bridge file is not valid UTF-8."}

    if "def create_bridge(" not in source_text or "BRIDGE_VERSION" not in source_text:
        return {"status": "error", "message": "Downloaded file failed bridge sanity checks."}

    try:
        compile(source_text, str(target), "exec")
    except SyntaxError as exc:
        return {"status": "error", "message": f"Downloaded bridge file has a syntax error: {exc}"}

    old_hash = bridge_file_hash(target)
    new_hash = normalized_sha256(bytes(new_bytes))
    if old_hash and secrets.compare_digest(old_hash, new_hash):
        return {
            "status": "up_to_date",
            "version": BRIDGE_VERSION,
            "oldHash": old_hash,
            "hash": new_hash,
            "message": "mt5-bridge.py is already up to date.",
        }

    return {
        "status": "ready",
        "target": target,
        "newBytes": bytes(new_bytes),
        "oldHash": old_hash,
        "hash": new_hash,
    }


def apply_staged_update(staged: dict[str, Any]) -> dict[str, Any]:
    target: Path = staged["target"]
    new_bytes: bytes = staged["newBytes"]
    old_hash: str = staged["oldHash"]
    new_hash: str = staged["hash"]
    backup_path = target.with_suffix(target.suffix + ".bak")
    try:
        if target.exists():
            backup_path.write_bytes(target.read_bytes())
        fd, tmp_name = tempfile.mkstemp(prefix="mt5-bridge-", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(new_bytes)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, target)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise
    except OSError as exc:
        return {"status": "error", "message": f"Failed to write updated bridge file: {exc}"}

    return {
        "status": "updated",
        "oldHash": old_hash,
        "hash": new_hash,
        "message": "mt5-bridge.py updated. Restarting bridge…",
    }


def perform_self_update(
    origin: str,
    script_path: Path | None = None,
    *,
    fetch_fn: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    staged = stage_self_update(origin, script_path, fetch_fn=fetch_fn)
    if staged.get("status") != "ready":
        return staged
    return apply_staged_update(staged)


def load_paired(store_path: Path) -> list[dict[str, Any]]:
    try:
        raw = json.loads(store_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    entries = []
    for item in raw:
        if (isinstance(item, dict)
                and isinstance(item.get("hash"), str)
                and isinstance(item.get("origin"), str)
                and isinstance(item.get("expiresAt"), (int, float))
                and not isinstance(item.get("expiresAt"), bool)):
            scope = item.get("scope")
            entries.append({
                "hash": item["hash"],
                "origin": item["origin"],
                "expiresAt": float(item["expiresAt"]),
                "scope": scope if scope in (SCOPE_READ, SCOPE_DEMO_TRADING) else SCOPE_READ,
            })
    return entries


def save_paired(store_path: Path, entries: list[dict[str, Any]]) -> None:
    _atomic_write_json(store_path, entries)


def reset_paired(store_path: Path) -> bool:
    try:
        store_path.unlink()
        return True
    except FileNotFoundError:
        return False


def add_paired_token(
    store_path: Path,
    origin: str,
    token: str,
    now: float,
    ttl: float = TOKEN_TTL_SECONDS,
    scope: str = SCOPE_READ,
) -> None:
    entries = [item for item in load_paired(store_path) if item["expiresAt"] > now]
    entries.append({
        "hash": hash_token(token),
        "origin": origin,
        "expiresAt": now + ttl,
        "scope": scope if scope in (SCOPE_READ, SCOPE_DEMO_TRADING) else SCOPE_READ,
    })
    save_paired(store_path, entries)


def is_valid_token(
    store_path: Path,
    origin: str,
    auth_header: str,
    now: float,
    required_scope: str | None = None,
) -> bool:
    if not auth_header.startswith("Bearer "):
        return False
    token = auth_header[7:]
    if not token:
        return False
    presented_hash = hash_token(token)
    matched = False
    for item in load_paired(store_path):
        if item["origin"] == origin and item["expiresAt"] > now:
            if required_scope == SCOPE_DEMO_TRADING and item.get("scope") != SCOPE_DEMO_TRADING:
                continue
            if secrets.compare_digest(item["hash"], presented_hash):
                matched = True
    return matched


def utc_date_str(now: float) -> str:
    return datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%d")


def load_demo_state(state_path: Path) -> dict[str, dict[str, Any]]:
    try:
        raw = json.loads(state_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if isinstance(k, str) and isinstance(v, dict)}


def save_demo_state(state_path: Path, state: dict[str, dict[str, Any]]) -> None:
    _atomic_write_json(state_path, state)


def _account_key(server: str, login: str) -> str:
    return f"{server.strip().casefold()}:{login.strip()}"


def _get_account_state(
    all_state: dict[str, dict[str, Any]],
    key: str,
    today: str,
    equity: float | None,
) -> dict[str, Any]:
    record = all_state.get(key)
    if not isinstance(record, dict):
        record = {
            "blocked": False,
            "date": today,
            "startEquity": equity,
            "peakEquity": equity,
            "haltedByDrawdown": False,
            "tradesToday": 0,
            "requestIds": {},
        }
        all_state[key] = record
    if not isinstance(record.get("blocked"), bool):
        record["blocked"] = False
    if not isinstance(record.get("haltedByDrawdown"), bool):
        record["haltedByDrawdown"] = False
    if not isinstance(record.get("requestIds"), dict):
        record["requestIds"] = {}
    if record.get("date") != today:
        record["date"] = today
        record["startEquity"] = equity
        record["tradesToday"] = 0
    elif record.get("startEquity") is None and equity is not None and math.isfinite(equity) and equity > 0:
        record["startEquity"] = float(equity)
    if equity is not None and math.isfinite(equity) and equity > 0:
        peak = record.get("peakEquity")
        if not isinstance(peak, (int, float)) or float(peak) < float(equity):
            record["peakEquity"] = float(equity)
        else:
            peak_val = float(peak)
            if peak_val > 0 and (peak_val - float(equity)) / peak_val >= MAX_PEAK_DRAWDOWN_PCT:
                record["haltedByDrawdown"] = True
    if not isinstance(record.get("tradesToday"), int) or isinstance(record.get("tradesToday"), bool):
        record["tradesToday"] = 0
    return record


def _record_request_result(record: dict[str, Any], request_id: str, result: dict[str, Any]) -> None:
    req_map = record.setdefault("requestIds", {})
    req_map[request_id] = result
    while len(req_map) > MAX_REQUEST_IDS:
        oldest_key = next(iter(req_map))
        req_map.pop(oldest_key, None)


def _retcode_message(mt5, retcode: int, comment: str = "") -> str:
    label = RETCODE_MESSAGES.get(retcode)
    if label:
        return f"{label} (code {retcode})" if not comment else f"{label} ({comment}, code {retcode})"
    if retcode == getattr(mt5, "TRADE_RETCODE_DONE", 10009):
        return f"Order executed (code {retcode})."
    return f"MT5 returned code {retcode}." if not comment else f"{comment} (code {retcode})"


class _StdinPrompter:
    """Single daemon stdin reader so late keypresses cannot approve later requests."""

    def __init__(self):
        self._lock = Lock()
        self._active: tuple[object, asyncio.AbstractEventLoop, asyncio.Future] | None = None
        self._started = False

    def _ensure_started(self) -> None:
        if self._started:
            return
        self._started = True
        thread = threading.Thread(target=self._reader_loop, name="mt5-bridge-stdin", daemon=True)
        thread.start()

    def _reader_loop(self) -> None:
        while True:
            try:
                line = sys.stdin.readline()
            except Exception:
                return
            if line == "":
                return
            with self._lock:
                active = self._active
                self._active = None
            if active is not None:
                _, loop, future = active
                if not future.done():
                    loop.call_soon_threadsafe(self._resolve, future, line)

    @staticmethod
    def _resolve(future: asyncio.Future, line: str) -> None:
        if not future.done():
            future.set_result(line)

    async def prompt(self, origin: str, number: str, timeout: float, allow_demo_trading: bool = False) -> str | None:
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        token = object()
        with self._lock:
            self._ensure_started()
            self._active = (token, loop, future)
        if allow_demo_trading:
            print(
                f"\nPairing request (DEMO TRADING ENABLED)\n"
                f"WARNING: Approving this browser allows REAL ORDERS on your MT5 DEMO account.\n"
                f"Real and contest accounts are always refused.\n"
                f"Website: {origin}\nNumber:  {number}\nAllow demo trading? [y/N] ",
                end="", flush=True,
            )
        else:
            print(f"\nPairing request\nWebsite: {origin}\nNumber:  {number}\nAllow? [y/N] ", end="", flush=True)
        try:
            return await asyncio.wait_for(future, timeout=timeout)
        except asyncio.TimeoutError:
            with self._lock:
                if self._active is not None and self._active[0] is token:
                    self._active = None
            print("\nPairing request expired.", flush=True)
            return None
        finally:
            with self._lock:
                if self._active is not None and self._active[0] is token:
                    self._active = None


def verify_account(mt5, login: str, server: str, read=None) -> dict[str, Any]:
    if not re.fullmatch(r"[1-9][0-9]{0,18}", login):
        return {"status": "invalid_login"}
    if not re.fullmatch(r"Exness[-A-Za-z0-9. ]{1,63}", server, re.IGNORECASE):
        return {"status": "invalid_server"}
    if not mt5.initialize(timeout=5000):
        return {"status": "terminal_unavailable"}
    try:
        terminal = mt5.terminal_info()
        if terminal is None or not terminal.connected:
            return {"status": "terminal_offline"}
        account = mt5.account_info()
        if account is None:
            return {"status": "account_unverified"}
        if str(account.login) != login or account.server.casefold() != server.casefold():
            return {"status": "account_mismatch"}
        company = account.company.strip()
        if not company.casefold().startswith("exness"):
            return {"status": "company_mismatch"}
        mode = {
            mt5.ACCOUNT_TRADE_MODE_DEMO: "demo",
            mt5.ACCOUNT_TRADE_MODE_REAL: "real",
        }.get(account.trade_mode)
        if mode is None:
            return {"status": "unsupported_mode"}
        result = {"status": "verified", "loginTail": login[-4:], "server": account.server,
                  "company": company[:128], "mode": mode}
        digits = account.currency_digits
        for field in ("equity", "balance"):
            value = getattr(account, field, None)
            if value is not None and math.isfinite(value):
                result[field] = {"value": float(value), "currency": account.currency[:16],
                                 "digits": digits if 0 <= digits <= 8 else 2}
        if read is not None:
            result.update(read(account))
            current = mt5.account_info()
            if current is None or current.login != account.login or current.server != account.server:
                return {"status": "account_mismatch"}
        return result
    finally:
        mt5.shutdown()


def summarize_deals(deals, digits: int) -> dict[str, Any]:
    """Count each fully closed MT5 position ID once, including partial fills."""
    positions = {}
    for deal in deals:
        # MetaQuotes ENUM_DEAL_TYPE: 0 BUY, 1 SELL. Ignore balance operations.
        if deal.type not in (0, 1) or deal.position_id <= 0:
            continue
        positions.setdefault(deal.position_id, []).append(deal)

    closed = []
    precision = Decimal(1).scaleb(-digits)
    for group in positions.values():
        group.sort(key=lambda d: (d.time_msc, d.ticket))
        # ENUM_DEAL_ENTRY: 0 IN, 1 OUT, 2 INOUT (reversal), 3 OUT_BY.
        if group[0].entry != 0 or group[-1].entry not in (1, 3):
            continue
        volume = sum((1 if deal.type == 0 else -1) * Decimal(str(deal.volume)) for deal in group)
        if volume != 0:
            continue
        net = sum(Decimal(str(value)) for deal in group for value in
                  (deal.profit, deal.commission, deal.swap, deal.fee))
        closed.append(net.quantize(precision))

    wins = [net for net in closed if net > 0]
    return {"closed": len(closed), "wins": len(wins),
            "earned": float(sum(closed)), "highest": float(max(wins)) if wins else None}


def read_overview(mt5, account, pair: str, period: str) -> dict[str, Any]:
    end = datetime.now(timezone.utc) + timedelta(minutes=1)
    deals = mt5.history_deals_get(datetime(1970, 1, 1, tzinfo=timezone.utc), end)
    digits = account.currency_digits if 0 <= account.currency_digits <= 8 else 2
    performance = None if deals is None else {
        **summarize_deals(deals, digits), "currency": account.currency, "digits": digits,
    }

    symbol = None
    if "/" in pair:
        base, quote = pair.split("/", 1)
        stem = base + quote
        symbols = mt5.symbols_get(group=f"{stem}*")
        candidates = [item for item in (symbols or ()) if item.currency_base == base
                      and item.currency_profit == quote]
        if candidates:
            symbol = min(candidates, key=lambda item: (item.name != stem, not item.visible, len(item.name), item.name))
    else:
        symbol = _get_symbol_for_trading(mt5, pair)
        if symbol is None:
            symbols = mt5.symbols_get(group=pair)
            if symbols:
                symbol = symbols[0]
    if symbol is None:
        return {"performance": performance, "market": None}
    if not getattr(symbol, "visible", True) and not mt5.symbol_select(symbol.name, True):
        return {"performance": performance, "market": None}
    tick = mt5.symbol_info_tick(symbol.name)
    bid_ask = None
    if (tick is not None and math.isfinite(tick.bid) and math.isfinite(tick.ask)
            and 0 < tick.bid <= tick.ask):
        bid_ask = {"bid": float(tick.bid), "ask": float(tick.ask)}
    rates = mt5.copy_rates_from_pos(symbol.name, getattr(mt5, f"TIMEFRAME_{TIMEFRAMES[period]}"), 0, 53)
    candles = [] if rates is None else [
        {"time": int(bar["time"]), "open": float(bar["open"]), "high": float(bar["high"]),
         "low": float(bar["low"]), "close": float(bar["close"]), "volume": int(bar["tick_volume"])}
        for bar in rates
    ]
    return {"performance": performance, "market": {"symbol": symbol.name, "digits": int(symbol.digits),
            "bidAsk": bid_ask,
            "candles": sorted(candles, key=lambda bar: bar["time"])}}


def classify_symbol_category(symbol_info) -> str:
    """Classify an MT5 symbol into Forex, Metals, Crypto, Indices, Stocks, or Other."""
    path = str(getattr(symbol_info, "path", "") or "").lower()
    name = str(getattr(symbol_info, "name", "") or "").upper()
    desc = str(getattr(symbol_info, "description", "") or "").lower()
    base = str(getattr(symbol_info, "currency_base", "") or "").upper()
    haystack = f"{path} {desc}"

    if any(tok in haystack for tok in ("crypto", "bitcoin", "ethereum", "litecoin", "ripple", "solana", "dogecoin")) or base in ("BTC", "ETH", "LTC", "XRP", "SOL", "DOGE", "BNB", "ADA"):
        return "Crypto"
    if any(tok in haystack for tok in ("metal", "gold", "silver", "platinum", "palladium")) or base in ("XAU", "XAG", "XPT", "XPD") or name.startswith(("XAU", "XAG", "XPT", "XPD")):
        return "Metals"
    if any(tok in haystack for tok in ("index", "indices", "indicies", "nasdaq", "s&p", "dow jones", "ftse", "dax", "nikkei", "hang seng")) or any(name.startswith(p) for p in ("US30", "US500", "USTEC", "UK100", "DE30", "DE40", "JP225", "FR40", "HK50", "DXY")):
        return "Indices"
    if any(tok in haystack for tok in ("stock", "share", "equit")):
        return "Stocks"
    if "forex" in haystack or "fx" in path.split("\\") or (
        len(name) >= 6
        and base in ("EUR", "GBP", "USD", "JPY", "AUD", "NZD", "CAD", "CHF")
        and str(getattr(symbol_info, "currency_profit", "") or "").upper() in ("EUR", "GBP", "USD", "JPY", "AUD", "NZD", "CAD", "CHF")
    ):
        return "Forex"
    return "Other"


def list_mt5_markets_inner(
    mt5,
    *,
    search: str = "",
    category: str = "All",
    page: int = 1,
    page_size: int = MARKETS_PAGE_SIZE,
    now: float | None = None,
) -> dict[str, Any]:
    """Read-only paginated catalog of all MT5 symbols offered by the connected account."""
    ts = float(now if now is not None else time.time())
    all_symbols = mt5.symbols_get() or ()
    needle = search.strip().lower()
    cat_filter = category.strip() if category else "All"

    matched: list[tuple[Any, str]] = []
    for item in all_symbols:
        name = str(getattr(item, "name", "") or "")
        if not name:
            continue
        desc = str(getattr(item, "description", "") or "")
        if needle and needle not in name.lower() and needle not in desc.lower():
            continue
        cat = classify_symbol_category(item)
        if cat_filter and cat_filter != "All" and cat != cat_filter:
            continue
        matched.append((item, cat))

    matched.sort(key=lambda pair: str(getattr(pair[0], "name", "")).upper())
    total = len(matched)
    safe_page_size = max(1, min(int(page_size), 50))
    total_pages = max(1, math.ceil(total / safe_page_size)) if total else 1
    safe_page = max(1, min(int(page), total_pages))
    start = (safe_page - 1) * safe_page_size
    slice_items = matched[start : start + safe_page_size]

    markets: list[dict[str, Any]] = []
    for item, cat in slice_items:
        sym_name = str(item.name)
        if not getattr(item, "visible", True):
            try:
                mt5.symbol_select(sym_name, True)
            except Exception:
                pass
        trade_mode = getattr(item, "trade_mode", 4)
        trade_allowed = trade_mode != 0
        tick = None
        try:
            tick = mt5.symbol_info_tick(sym_name)
        except Exception:
            tick = None
        quote_fresh = False
        if (tick is not None
                and math.isfinite(_safe_float(getattr(tick, "bid", math.nan), math.nan))
                and math.isfinite(_safe_float(getattr(tick, "ask", math.nan), math.nan))
                and 0 < float(tick.bid) <= float(tick.ask)):
            tick_time = getattr(tick, "time", None)
            if isinstance(tick_time, (int, float)) and not isinstance(tick_time, bool) and tick_time > 0:
                quote_fresh = (ts - float(tick_time)) <= 300.0
            else:
                quote_fresh = True
        is_open = bool(trade_allowed and quote_fresh)
        markets.append({
            "symbol": sym_name,
            "description": str(getattr(item, "description", "") or sym_name)[:120],
            "category": cat,
            "tradeAllowed": bool(trade_allowed),
            "open": is_open,
        })

    return {
        "markets": markets,
        "total": total,
        "page": safe_page,
        "pageSize": safe_page_size,
        "totalPages": total_pages,
        "categories": ["All", *MARKET_CATEGORIES],
    }


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        num = float(value)
        return num if math.isfinite(num) else default
    except (TypeError, ValueError):
        return default


def _compute_atr(rates, period: int = ATR_PERIOD) -> float | None:
    if rates is None or len(rates) < period + 1:
        return None
    bars = sorted(rates, key=lambda bar: int(bar["time"]))
    trs = []
    for i in range(1, len(bars)):
        high = float(bars[i]["high"])
        low = float(bars[i]["low"])
        prev_close = float(bars[i - 1]["close"])
        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        if not math.isfinite(tr) or tr < 0:
            return None
        trs.append(tr)
    if len(trs) < period:
        return None
    atr = sum(trs[-period:]) / period
    return atr if math.isfinite(atr) and atr > 0 else None


def _count_bot_entries_today(deals, today_start_ts: float) -> int:
    seen_positions = set()
    for deal in (deals or ()):
        if (deal.type in (0, 1)
                and getattr(deal, "entry", None) == 0
                and getattr(deal, "magic", None) == BOT_MAGIC
                and getattr(deal, "position_id", 0) > 0
                and getattr(deal, "time", 0) >= today_start_ts):
            seen_positions.add(deal.position_id)
    return len(seen_positions)


def _summarize_earnings_and_log(deals, open_positions, digits: int, bot_magic: int = BOT_MAGIC) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    precision = Decimal(1).scaleb(-digits)
    trading_deals = [d for d in (deals or ()) if d.type in (0, 1) and d.position_id > 0]
    bot_position_ids = {d.position_id for d in trading_deals if getattr(d, "magic", None) == bot_magic}

    closed_account = Decimal("0")
    closed_bot = Decimal("0")
    for deal in trading_deals:
        net = sum(
            Decimal(str(_safe_float(val)))
            for val in (deal.profit, deal.commission, deal.swap, deal.fee)
        )
        closed_account += net
        if deal.position_id in bot_position_ids:
            closed_bot += net

    open_total = sum(
        (Decimal(str(_safe_float(getattr(pos, "profit", 0.0))))
         + Decimal(str(_safe_float(getattr(pos, "swap", 0.0))))
         for pos in (open_positions or ())),
        Decimal("0"),
    )

    log_entries: list[dict[str, Any]] = []
    ordered_deals = sorted(trading_deals, key=lambda d: (getattr(d, "time_msc", getattr(d, "time", 0)), d.ticket), reverse=True)
    for deal in ordered_deals[:50]:
        entry_type = getattr(deal, "entry", None)
        side = "Buy" if deal.type == 0 else "Sell"
        managed = deal.position_id in bot_position_ids or getattr(deal, "magic", None) == bot_magic
        deal_time = int(getattr(deal, "time", 0) or (getattr(deal, "time_msc", 0) // 1000))
        net = sum(
            Decimal(str(_safe_float(val)))
            for val in (deal.profit, deal.commission, deal.swap, deal.fee)
        ).quantize(precision)
        if entry_type == 0:
            event = "Bot opened" if managed else "Opened"
            pnl_value = None
        elif entry_type in (1, 3):
            reason = getattr(deal, "reason", None)
            reason_label = DEAL_REASON_LABELS.get(reason)
            event = f"Closed ({reason_label})" if reason_label else "Closed"
            pnl_value = float(net)
        elif entry_type == 2:
            event = "Reversed"
            pnl_value = float(net)
        else:
            event = "Trade"
            pnl_value = float(net)
        log_entries.append({
            "ticket": int(deal.ticket),
            "positionId": int(deal.position_id),
            "time": deal_time,
            "symbol": str(getattr(deal, "symbol", "")),
            "event": event,
            "side": side,
            "volume": float(_safe_float(getattr(deal, "volume", 0.0))),
            "price": float(_safe_float(getattr(deal, "price", 0.0))),
            "profit": pnl_value,
            "managed": managed,
        })

    earnings = {
        "closedAccount": float(closed_account.quantize(precision)),
        "closedBot": float(closed_bot.quantize(precision)),
        "openTotal": float(open_total.quantize(precision)),
    }
    return earnings, log_entries


def _format_positions(positions, bot_magic: int = BOT_MAGIC) -> list[dict[str, Any]]:
    formatted = []
    for pos in (positions or ()):
        pos_type = getattr(pos, "type", 0)
        formatted.append({
            "ticket": int(pos.ticket),
            "symbol": str(pos.symbol),
            "side": "Buy" if pos_type == 0 else "Sell",
            "volume": float(_safe_float(pos.volume)),
            "openPrice": float(_safe_float(getattr(pos, "price_open", 0.0))),
            "currentPrice": float(_safe_float(getattr(pos, "price_current", 0.0))),
            "sl": float(_safe_float(getattr(pos, "sl", 0.0))),
            "tp": float(_safe_float(getattr(pos, "tp", 0.0))),
            "profit": float(_safe_float(getattr(pos, "profit", 0.0))),
            "swap": float(_safe_float(getattr(pos, "swap", 0.0))),
            "time": int(getattr(pos, "time", 0)),
            "magic": int(getattr(pos, "magic", 0)),
            "managed": int(getattr(pos, "magic", 0)) == bot_magic,
        })
    return formatted


def _get_symbol_for_trading(mt5, name: str):
    info = mt5.symbol_info(name)
    if info is None:
        return None
    if not getattr(info, "visible", True) and not mt5.symbol_select(name, True):
        return None
    return info


def _resolve_filling_mode(mt5, info) -> int:
    filling_mode = getattr(info, "filling_mode", 0)
    if filling_mode & 2:
        return getattr(mt5, "ORDER_FILLING_IOC", 1)
    if filling_mode & 1:
        return getattr(mt5, "ORDER_FILLING_FOK", 0)
    return getattr(mt5, "ORDER_FILLING_RETURN", 2)


def _check_and_send(mt5, request: dict[str, Any]) -> dict[str, Any]:
    check = mt5.order_check(request)
    if check is None:
        return {"status": "order_check_failed", "message": "MT5 order_check returned no result."}
    check_code = int(getattr(check, "retcode", -1))
    check_done = getattr(mt5, "TRADE_RETCODE_DONE", 10009)
    if check_code not in (0, check_done):
        return {
            "status": "order_check_failed",
            "retcode": check_code,
            "message": _retcode_message(mt5, check_code, str(getattr(check, "comment", "") or "")),
        }

    result = mt5.order_send(request)
    if result is None:
        return {"status": "order_send_failed", "message": "MT5 order_send returned no result."}
    retcode = int(getattr(result, "retcode", -1))
    done_codes = {
        getattr(mt5, "TRADE_RETCODE_DONE", 10009),
        getattr(mt5, "TRADE_RETCODE_PLACED", 10008),
    }
    if retcode not in done_codes:
        return {
            "status": "order_failed",
            "retcode": retcode,
            "message": _retcode_message(mt5, retcode, str(getattr(result, "comment", "") or "")),
        }
    return {
        "status": "ok",
        "retcode": retcode,
        "order": int(getattr(result, "order", 0) or 0),
        "deal": int(getattr(result, "deal", 0) or 0),
        "price": float(_safe_float(getattr(result, "price", request.get("price", 0.0)))),
        "volume": float(_safe_float(getattr(result, "volume", request.get("volume", DEMO_LOT_SIZE)))),
        "message": _retcode_message(mt5, retcode, str(getattr(result, "comment", "") or "")),
    }


def _compute_ema_series(values: list[float], period: int) -> list[float]:
    if period <= 0 or len(values) < period:
        return []
    k = 2.0 / (period + 1.0)
    ema = sum(values[:period]) / period
    series = [ema]
    for price in values[period:]:
        ema = (price - ema) * k + ema
        series.append(ema)
    return series


def _floor_to_step(value: float, step: float) -> float:
    if step <= 0:
        return 0.0
    steps = math.floor((value + 1e-12) / step)
    return round(steps * step, 8)


def _calculate_order_size(
    *,
    equity: float,
    sl_dist: float,
    spread_points: float,
    point: float,
    tick_value: float,
    tick_size: float,
    volume_min: float,
    volume_max: float,
    volume_step: float,
    slippage_points: float = SLIPPAGE_POINTS,
    commission_per_lot: float = COMMISSION_PER_LOT,
) -> tuple[float, float, str | None]:
    """Return (lot, money_at_risk, skip_reason). Rounds DOWN to broker step and caps at 0.10 lot."""
    if equity <= 0 or tick_value <= 0 or tick_size <= 0 or point <= 0 or sl_dist <= 0:
        return 0.0, 0.0, "Invalid equity or symbol specs for risk sizing."
    value_per_price_unit_per_lot = tick_value / tick_size
    adverse_cost_price = (spread_points + slippage_points) * point
    loss_per_lot = (sl_dist + adverse_cost_price) * value_per_price_unit_per_lot + commission_per_lot
    if loss_per_lot <= 0 or not math.isfinite(loss_per_lot):
        return 0.0, 0.0, "Unable to compute valid loss per lot."

    max_risk_money = equity * MAX_RISK_PER_TRADE_PCT
    min_lot_risk = loss_per_lot * volume_min
    if min_lot_risk > max_risk_money:
        return (
            0.0,
            min_lot_risk,
            f"Minimum lot ({volume_min:.2f}) risks {min_lot_risk:.2f}, above 1% of equity ({max_risk_money:.2f}).",
        )

    raw_lot = max_risk_money / loss_per_lot
    capped = min(raw_lot, MAX_LOT_SIZE, volume_max)
    lot = _floor_to_step(capped, volume_step)
    if lot < volume_min:
        return (
            0.0,
            min_lot_risk,
            f"Rounded lot is below broker minimum ({volume_min:.2f}).",
        )
    return lot, lot * loss_per_lot, None


def _parse_news_timestamp(value: Any) -> int | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value) if math.isfinite(value) else None
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _default_fetch_news_feed(url: str) -> bytes:
    req = Request(url, headers={"Cache-Control": "no-cache", "User-Agent": f"TrAIder-MT5-Bridge/{BRIDGE_VERSION}"})
    with urlopen(req, timeout=15) as resp:
        data = resp.read(MAX_NEWS_BODY_BYTES + 1)
        if len(data) > MAX_NEWS_BODY_BYTES:
            raise ValueError("News calendar response exceeded size limit.")
        return data


def convert_ff_calendar_payload(raw_items: Any, now: float) -> dict[str, Any]:
    if not isinstance(raw_items, list):
        raise ValueError("News calendar feed must be a JSON array.")
    events: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        currency = str(item.get("country") or item.get("currency") or "").strip().upper()
        impact = str(item.get("impact") or "").strip().lower()
        title = str(item.get("title") or "").strip()
        ts = _parse_news_timestamp(item.get("date") if "date" in item else item.get("time"))
        if not currency or ts is None:
            continue
        events.append({
            "currency": currency,
            "impact": impact,
            "time": ts,
            "title": title,
        })
    return {"updatedAt": int(now), "events": events}


def fetch_and_save_news_calendar(
    news_path: Path | None = None,
    now: float | None = None,
    *,
    fetch_fn: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    ts = float(now if now is not None else time.time())
    resolved = news_path if news_path is not None else default_news_calendar_path()
    fetcher = fetch_fn if fetch_fn is not None else _default_fetch_news_feed
    raw_bytes = fetcher(NEWS_FEED_URL)
    raw_items = json.loads(raw_bytes.decode("utf-8"))
    payload = convert_ff_calendar_payload(raw_items, ts)
    _atomic_write_json(resolved, payload)
    return payload


class _NewsCalendarRefresher:
    """Rate-limits news calendar fetches to at most once per hour."""

    def __init__(self, news_path: Path, fetch_fn: Callable[[str], bytes] | None = None):
        self._news_path = news_path
        self._fetch_fn = fetch_fn
        self._lock = Lock()
        self._last_attempt: float | None = None

    def maybe_refresh(self, now: float) -> bool:
        with self._lock:
            if self._last_attempt is not None and (now - self._last_attempt) < NEWS_FETCH_INTERVAL_SECONDS:
                return False
            # Also honor an existing fresh cache on disk so restarts do not hammer the feed.
            try:
                existing = json.loads(self._news_path.read_text(encoding="utf-8"))
                updated_at = existing.get("updatedAt") if isinstance(existing, dict) else None
                if isinstance(updated_at, (int, float)) and not isinstance(updated_at, bool):
                    if 0 <= (now - float(updated_at)) < NEWS_FETCH_INTERVAL_SECONDS:
                        self._last_attempt = float(updated_at)
                        return False
            except (FileNotFoundError, OSError, json.JSONDecodeError, ValueError):
                pass
            self._last_attempt = now
        try:
            fetch_and_save_news_calendar(self._news_path, now, fetch_fn=self._fetch_fn)
            return True
        except Exception:
            return False


def _symbol_currencies(symbol: str) -> tuple[str, ...]:
    if symbol in SYMBOL_CURRENCIES:
        return SYMBOL_CURRENCIES[symbol]
    base = symbol[:3].upper()
    quote = symbol[3:6].upper()
    return tuple(dict.fromkeys(c for c in (base, quote) if len(c) == 3))


def _check_news_window(
    now: float,
    news_provider: Callable[[float], dict[str, Any]] | None = None,
    news_path: Path | None = None,
    currencies: tuple[str, ...] = ("EUR", "USD"),
) -> tuple[bool, str]:
    """Return (allowed, message). Fails closed when high-impact news data is unavailable."""
    currency_set = {c.upper() for c in currencies}
    currency_label = "/".join(sorted(currency_set))
    if news_provider is not None:
        try:
            payload = news_provider(now)
        except Exception:
            return False, f"High-impact {currency_label} news data is unavailable; new entries paused."
    else:
        resolved = news_path if news_path is not None else default_news_calendar_path()
        try:
            payload = json.loads(resolved.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, json.JSONDecodeError, ValueError):
            return False, f"High-impact {currency_label} news calendar is unavailable; new entries paused."

    if not isinstance(payload, dict):
        return False, f"High-impact {currency_label} news data is invalid; new entries paused."
    updated_at = payload.get("updatedAt")
    events = payload.get("events")
    if (not isinstance(updated_at, (int, float))
            or isinstance(updated_at, bool)
            or (now - float(updated_at)) > NEWS_CACHE_MAX_AGE_SECONDS
            or not isinstance(events, list)):
        return False, f"High-impact {currency_label} news data is stale or unavailable; new entries paused."

    for event in events:
        if not isinstance(event, dict):
            continue
        currency = str(event.get("currency", "")).upper()
        impact = str(event.get("impact", "")).lower()
        event_time = event.get("time")
        if currency not in currency_set or impact != "high":
            continue
        if not isinstance(event_time, (int, float)) or isinstance(event_time, bool):
            continue
        if abs(float(event_time) - now) <= NEWS_WINDOW_SECONDS:
            title = str(event.get("title") or f"{currency} high-impact news")
            return False, f"Blocked by news window (±30m): {title}."
    return True, f"{currency_label} news window clear."


def _check_spread_allowed(
    symbol: str,
    spread_price: float,
    point: float,
    sl_dist: float,
) -> tuple[bool, float, float | None, str | None]:
    """Validate spread using one shared rule across recommendations, manual orders, and the bot.

    - DEFAULT_DEMO_SYMBOL (EURUSDm): spread must be <= MAX_SPREAD_POINTS (20 points).
    - All other symbols: spread must be <= MAX_SPREAD_PCT_OF_STOP (10% of stop distance).
    """
    spread_points = (spread_price / point) if point > 0 else 0.0
    spread_pct_of_stop = ((spread_price / sl_dist) * 100.0) if sl_dist > 0 else None

    if symbol == DEFAULT_DEMO_SYMBOL:
        if spread_points > MAX_SPREAD_POINTS:
            return (
                False,
                spread_points,
                spread_pct_of_stop,
                f"Spread ({spread_points:.1f} pts) exceeds limit ({MAX_SPREAD_POINTS} pts).",
            )
        return True, spread_points, spread_pct_of_stop, None

    if spread_pct_of_stop is None:
        return (
            False,
            spread_points,
            None,
            "Cannot compute stop distance (ATR unavailable).",
        )
    if spread_pct_of_stop > MAX_SPREAD_PCT_OF_STOP:
        return (
            False,
            spread_points,
            spread_pct_of_stop,
            f"Spread is {spread_pct_of_stop:.1f}% of stop (max {MAX_SPREAD_PCT_OF_STOP:.0f}%).",
        )
    return True, spread_points, spread_pct_of_stop, None


def _compute_ema_aligned(values: list[float], period: int) -> list[float]:
    """Return EMA values aligned to input list (NaN before warmup)."""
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


def _compute_atr_aligned(bars: list[dict[str, Any]], period: int = ATR_PERIOD) -> list[float]:
    """Return simple-average ATR aligned to bars (NaN before warmup)."""
    out = [math.nan] * len(bars)
    if len(bars) < period + 1:
        return out
    trs = [math.nan]
    for i in range(1, len(bars)):
        high = float(bars[i]["high"])
        low = float(bars[i]["low"])
        prev_close = float(bars[i - 1]["close"])
        trs.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    window_sum = sum(trs[1 : period + 1])
    out[period] = window_sum / period
    for i in range(period + 1, len(bars)):
        window_sum += trs[i] - trs[i - period]
        out[i] = window_sum / period
    return out


def _compute_rsi_aligned(closes: list[float], period: int = RR_RSI_PERIOD) -> list[float]:
    """Wilder-smoothed RSI aligned to closes (NaN before warmup)."""
    out = [math.nan] * len(closes)
    if len(closes) < period + 1:
        return out
    gains = [0.0] * len(closes)
    losses = [0.0] * len(closes)
    for i in range(1, len(closes)):
        delta = closes[i] - closes[i - 1]
        if delta > 0:
            gains[i] = delta
        else:
            losses[i] = -delta
    avg_gain = sum(gains[1 : period + 1]) / period
    avg_loss = sum(losses[1 : period + 1]) / period
    out[period] = 100.0 if avg_loss == 0 else (100.0 - 100.0 / (1.0 + avg_gain / avg_loss))
    for i in range(period + 1, len(closes)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        out[i] = 100.0 if avg_loss == 0 else (100.0 - 100.0 / (1.0 + avg_gain / avg_loss))
    return out


def _compute_bollinger_aligned(
    closes: list[float],
    period: int = RR_BB_PERIOD,
    num_std: float = RR_BB_STD,
) -> tuple[list[float], list[float], list[float]]:
    """Return (middle, upper, lower) Bollinger Bands aligned to closes."""
    n = len(closes)
    mid = [math.nan] * n
    upper = [math.nan] * n
    lower = [math.nan] * n
    if period <= 0 or n < period:
        return mid, upper, lower
    for i in range(period - 1, n):
        window = closes[i - period + 1 : i + 1]
        mean = sum(window) / period
        var = sum((x - mean) ** 2 for x in window) / period
        sd = math.sqrt(var)
        mid[i] = mean
        upper[i] = mean + num_std * sd
        lower[i] = mean - num_std * sd
    return mid, upper, lower


def _compute_adx_aligned(bars: list[dict[str, Any]], period: int = RR_ADX_PERIOD) -> list[float]:
    """Wilder ADX aligned to bars (NaN before warmup)."""
    n = len(bars)
    out = [math.nan] * n
    if n < (2 * period + 1):
        return out
    tr = [0.0] * n
    plus_dm = [0.0] * n
    minus_dm = [0.0] * n
    for i in range(1, n):
        h = float(bars[i]["high"])
        l = float(bars[i]["low"])
        ph = float(bars[i - 1]["high"])
        pl = float(bars[i - 1]["low"])
        pc = float(bars[i - 1]["close"])
        tr[i] = max(h - l, abs(h - pc), abs(l - pc))
        up = h - ph
        down = pl - l
        plus_dm[i] = up if (up > down and up > 0) else 0.0
        minus_dm[i] = down if (down > up and down > 0) else 0.0

    atr_s = sum(tr[1 : period + 1])
    pdm_s = sum(plus_dm[1 : period + 1])
    mdm_s = sum(minus_dm[1 : period + 1])
    dxs: list[tuple[int, float]] = []
    for i in range(period, n):
        if i > period:
            atr_s = atr_s - (atr_s / period) + tr[i]
            pdm_s = pdm_s - (pdm_s / period) + plus_dm[i]
            mdm_s = mdm_s - (mdm_s / period) + minus_dm[i]
        if atr_s <= 0:
            dxs.append((i, 0.0))
            continue
        pdi = 100.0 * (pdm_s / atr_s)
        mdi = 100.0 * (mdm_s / atr_s)
        denom = pdi + mdi
        dxs.append((i, 100.0 * abs(pdi - mdi) / denom if denom > 0 else 0.0))

    if len(dxs) < period:
        return out
    adx = sum(v for _, v in dxs[:period]) / period
    out[dxs[period - 1][0]] = adx
    for idx, val in dxs[period:]:
        adx = (adx * (period - 1) + val) / period
        out[idx] = adx
    return out


def evaluate_london_range_signal(
    *,
    bar_close: float,
    range_high: float | None,
    range_low: float | None,
    hour_utc: int,
    already_traded_today: bool,
) -> str | None:
    """B. London Range Breakout: first M15 close outside 06:00-08:00 range during 08:00-11:00 UTC."""
    if already_traded_today or range_high is None or range_low is None:
        return None
    if not (LRB_RANGE_END_HOUR <= hour_utc < LRB_ENTRY_END_HOUR):
        return None
    if not (range_high > range_low):
        return None
    if bar_close > range_high:
        return "Buy"
    if bar_close < range_low:
        return "Sell"
    return None


def evaluate_range_reversion_signal(
    *,
    bar_close: float,
    adx: float,
    rsi: float,
    bb_mid: float,
    bb_upper: float,
    bb_lower: float,
) -> dict[str, Any]:
    """C. Range Reversion: ADX < 20; buy below lower BB with RSI < 30, sell above upper BB with RSI > 70."""
    entry: str | None = None
    if (
        math.isfinite(adx) and math.isfinite(rsi)
        and math.isfinite(bb_lower) and math.isfinite(bb_upper)
        and adx < RR_ADX_MAX
    ):
        if bar_close < bb_lower and rsi < RR_RSI_LOW:
            entry = "Buy"
        elif bar_close > bb_upper and rsi > RR_RSI_HIGH:
            entry = "Sell"
    exit_long = math.isfinite(bb_mid) and bar_close >= bb_mid
    exit_short = math.isfinite(bb_mid) and bar_close <= bb_mid
    return {"entry": entry, "exitLong": exit_long, "exitShort": exit_short}


def evaluate_trend_pullback_signal(
    *,
    h1_fast: float,
    h1_slow: float,
    m15_low: float,
    m15_high: float,
    m15_close: float,
    m15_ema20: float,
) -> str | None:
    """D. Trend Pullback: H1 EMA 50/200 direction; M15 pullback to EMA 20 closing back in trend."""
    if not (math.isfinite(h1_fast) and math.isfinite(h1_slow) and math.isfinite(m15_ema20)):
        return None
    if h1_fast > h1_slow:
        if m15_low <= m15_ema20 and m15_close > m15_ema20:
            return "Buy"
    elif h1_fast < h1_slow:
        if m15_high >= m15_ema20 and m15_close < m15_ema20:
            return "Sell"
    return None


def _backtest_config_hash(symbol: str, info, strategy_id: str = STRATEGY_TREND_BREAKOUT) -> str:
    """Hash strategy rules, risk limits, and symbol contract/cost specs.

    Any change invalidates previously saved backtest passes automatically.
    """
    payload = {
        "symbol": symbol,
        "strategyId": strategy_id,
        "strategy": {
            "h4EmaFast": H4_EMA_FAST,
            "h4EmaSlow": H4_EMA_SLOW,
            "h1EntryLookback": H1_ENTRY_LOOKBACK,
            "h1ExitLookback": H1_EXIT_LOOKBACK,
            "atrPeriod": ATR_PERIOD,
            "atrSlMultiplier": ATR_SL_MULTIPLIER,
            "slTpRr": SL_TP_RR,
            "sessionStartHour": SESSION_START_HOUR,
            "sessionEndHour": SESSION_END_HOUR,
            "dayTradeCloseHour": DAY_TRADE_CLOSE_HOUR,
            "weekendCloseHour": WEEKEND_CLOSE_HOUR,
            "lrbRangeStart": LRB_RANGE_START_HOUR,
            "lrbRangeEnd": LRB_RANGE_END_HOUR,
            "lrbEntryEnd": LRB_ENTRY_END_HOUR,
            "lrbRr": LRB_RR,
            "rrAdxPeriod": RR_ADX_PERIOD,
            "rrAdxMax": RR_ADX_MAX,
            "rrBbPeriod": RR_BB_PERIOD,
            "rrBbStd": RR_BB_STD,
            "rrRsiPeriod": RR_RSI_PERIOD,
            "rrRsiLow": RR_RSI_LOW,
            "rrRsiHigh": RR_RSI_HIGH,
            "tpbH1Fast": TPB_H1_EMA_FAST,
            "tpbH1Slow": TPB_H1_EMA_SLOW,
            "tpbM15Ema": TPB_M15_EMA,
            "tpbRr": TPB_RR,
            "intradayEntryStart": INTRADAY_ENTRY_START_HOUR,
            "intradayEntryEnd": INTRADAY_ENTRY_END_HOUR,
            "intradayCloseHour": INTRADAY_CLOSE_HOUR,
        },
        "risk": {
            "maxRiskPerTradePct": MAX_RISK_PER_TRADE_PCT,
            "maxLotSize": MAX_LOT_SIZE,
            "maxOpenPositions": MAX_OPEN_POSITIONS,
            "maxTradesPerDay": MAX_TRADES_PER_DAY,
            "maxDailyLossPct": MAX_DAILY_LOSS_PCT,
            "maxPeakDrawdownPct": MAX_PEAK_DRAWDOWN_PCT,
            "maxSpreadPoints": MAX_SPREAD_POINTS if symbol == DEFAULT_DEMO_SYMBOL else None,
            "maxSpreadPctOfStop": None if symbol == DEFAULT_DEMO_SYMBOL else MAX_SPREAD_PCT_OF_STOP,
        },
        "costs": {
            "slippagePoints": SLIPPAGE_POINTS,
            "commissionPerLot": COMMISSION_PER_LOT,
            "contractSize": round(_safe_float(getattr(info, "trade_contract_size", 0.0)), 8) if info is not None else 0.0,
            "volumeMin": round(_safe_float(getattr(info, "volume_min", 0.0)), 8) if info is not None else 0.0,
            "volumeMax": round(_safe_float(getattr(info, "volume_max", 0.0)), 8) if info is not None else 0.0,
            "volumeStep": round(_safe_float(getattr(info, "volume_step", 0.0)), 8) if info is not None else 0.0,
            "point": round(_safe_float(getattr(info, "point", 0.0)), 10) if info is not None else 0.0,
            "tickSize": round(_safe_float(getattr(info, "trade_tick_size", 0.0)), 10) if info is not None else 0.0,
            "tickValue": round(_safe_float(getattr(info, "trade_tick_value", 0.0)), 8) if info is not None else 0.0,
            "swapLong": round(_safe_float(getattr(info, "swap_long", 0.0)), 8) if info is not None else 0.0,
            "swapShort": round(_safe_float(getattr(info, "swap_short", 0.0)), 8) if info is not None else 0.0,
            "swapMode": int(getattr(info, "swap_mode", 0) or 0) if info is not None else 0,
        },
        "backtestRules": {
            "years": BACKTEST_YEARS,
            "minNewTrades": BACKTEST_MIN_NEW_TRADES,
            "minProfitFactor": BACKTEST_MIN_PROFIT_FACTOR,
            "maxDdPct": BACKTEST_MAX_DD_PCT,
        },
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def load_backtest_store(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"accounts": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("accounts"), dict):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"accounts": {}}


def save_backtest_store(path: Path, data: dict[str, Any]) -> None:
    _atomic_write_json(path, data)


def _classify_backtest_verdict(
    older: dict[str, Any] | None,
    newer: dict[str, Any] | None,
) -> tuple[str, list[str], bool]:
    """Classify a strategy into strictly GREAT, GOOD, or FAILED (after costs).

    Returns (verdict, reasons, not_enough_data).
    """
    if not isinstance(older, dict) or not isinstance(newer, dict):
        return VERDICT_FAILED, ["Not enough data to judge."], True

    newer_trades = int(newer.get("trades", 0) or 0)
    if newer_trades < BACKTEST_MIN_NEW_TRADES:
        return (
            VERDICT_FAILED,
            [f"Not enough data to judge: newest 30% has {newer_trades} trades (need at least {BACKTEST_MIN_NEW_TRADES})."],
            True,
        )

    older_net = _safe_float(older.get("netAbs"), 0.0)
    newer_net = _safe_float(newer.get("netAbs"), 0.0)
    newer_dd = _safe_float(newer.get("maxDdPct"), 0.0)
    pf_inf = bool(newer.get("profitFactorInfinite"))
    pf = _safe_float(newer.get("profitFactor"), 0.0)
    pf_great = pf_inf or pf >= BACKTEST_GREAT_MIN_PF
    pf_good = pf_inf or pf >= BACKTEST_GOOD_MIN_PF

    reasons: list[str] = []
    if older_net <= 0:
        reasons.append(f"Older 70% is not profitable ({older_net:+.2f}).")
    if newer_net <= 0:
        reasons.append(f"Newest 30% is not profitable ({newer_net:+.2f}).")
    if not pf_good:
        reasons.append(
            f"Newest 30% profit factor is {pf:.2f} (need at least {BACKTEST_GOOD_MIN_PF:.1f} for GOOD, {BACKTEST_GREAT_MIN_PF:.1f} for GREAT)."
        )
    if newer_dd > BACKTEST_MAX_DD_PCT:
        reasons.append(f"Newest 30% max drawdown is {newer_dd:.2f}% (max {BACKTEST_MAX_DD_PCT:.0f}%).")

    if reasons:
        return VERDICT_FAILED, reasons, False
    if pf_great:
        return VERDICT_GREAT, [], False
    return (
        VERDICT_GOOD,
        ["Edge is thin (profit factor between 1.1 and 1.2) and may be luck."],
        False,
    )


def _recheck_strategy_entry(entry: dict[str, Any], *, now: float) -> dict[str, Any]:
    """Recheck a saved strategy record under the current GREAT / GOOD / FAILED rules."""
    item = dict(entry)
    older = item.get("older")
    newer = item.get("newer")
    if isinstance(older, dict) and isinstance(newer, dict):
        verdict, reasons, not_enough_data = _classify_backtest_verdict(older, newer)
        item["verdict"] = verdict
        item["reasons"] = reasons
        item["notEnoughData"] = not_enough_data
    else:
        raw_v = str(item.get("verdict") or item.get("status") or "").upper()
        if raw_v in (VERDICT_GREAT, "PASSED"):
            verdict = VERDICT_GREAT
        elif raw_v == VERDICT_GOOD:
            verdict = VERDICT_GOOD
        else:
            verdict = VERDICT_FAILED
            if not item.get("reasons"):
                item["reasons"] = ["Not enough data to judge."]
        item["verdict"] = verdict
        item["notEnoughData"] = bool(item.get("notEnoughData")) or raw_v in ("NOT_ENOUGH_DATA", "CAN'T JUDGE")

    tested_at = _safe_float(item.get("testedAt"), 0.0)
    expires_at = _safe_float(item.get("expiresAt"), tested_at + BACKTEST_PASS_TTL_SECONDS)
    expired = now > expires_at
    passed = item["verdict"] in (VERDICT_GREAT, VERDICT_GOOD)
    item["status"] = item["verdict"]
    item["passed"] = passed
    item["expired"] = expired
    item["validPass"] = bool(passed and not expired and not item.get("isResearch"))
    return item


def _evaluate_saved_backtest(
    store: dict[str, Any],
    account_key: str,
    symbol: str,
    *,
    info,
    now: float,
    strategy_id: str = STRATEGY_TREND_BREAKOUT,
) -> tuple[bool, dict[str, Any] | None, str | None]:
    """Return (valid_pass, annotated_entry, invalid_reason) for exact market + strategy.

    Rechecks saved results under GREAT / GOOD / FAILED rules.
    Only non-research GREAT or GOOD results (unexpired, matching configHash) unlock the bot.
    """
    acct = store.get("accounts", {}).get(account_key)
    root = acct.get(symbol) if isinstance(acct, dict) else None
    if not isinstance(root, dict):
        return False, None, f"No backtest has been run for {symbol} ({STRATEGY_NAME_BY_ID.get(strategy_id, strategy_id)})."

    if root.get("isResearch"):
        return False, None, f"Only research-equity backtest exists for {symbol}. Run with live equity to unlock the bot."

    strategies = root.get("strategies")
    if isinstance(strategies, dict):
        entry = strategies.get(strategy_id)
        if not isinstance(entry, dict):
            return False, None, f"No backtest result found for {STRATEGY_NAME_BY_ID.get(strategy_id, strategy_id)} on {symbol}."
    else:
        if strategy_id != STRATEGY_TREND_BREAKOUT:
            return False, None, f"No backtest result found for {STRATEGY_NAME_BY_ID.get(strategy_id, strategy_id)} on {symbol}."
        entry = root

    if entry.get("isResearch"):
        return False, None, "Research-equity results cannot unlock the bot."

    annotated = _recheck_strategy_entry(entry, now=now)
    current_hash = _backtest_config_hash(symbol, info, strategy_id) if info is not None else str(entry.get("configHash", ""))
    hash_mismatch = bool(info is not None and entry.get("configHash") != current_hash)
    annotated["configChanged"] = hash_mismatch

    verdict = annotated["verdict"]
    if verdict not in (VERDICT_GREAT, VERDICT_GOOD):
        reasons = annotated.get("reasons") or []
        detail = "; ".join(str(r) for r in reasons[:2]) if reasons else "FAILED"
        annotated["validPass"] = False
        return False, annotated, f"Backtest verdict is FAILED: {detail}"
    if annotated["expired"]:
        annotated["validPass"] = False
        return False, annotated, "Backtest pass expired (older than 30 days). Run a new backtest."
    if hash_mismatch:
        annotated["validPass"] = False
        return False, annotated, "Strategy, risk rules, or symbol costs changed since the last backtest. Run a new backtest."
    annotated["validPass"] = True
    return True, annotated, None


def _bucket_m1_bars(m1_bars: list[dict[str, Any]] | None, parent_seconds: int) -> dict[int, list[dict[str, Any]]]:
    """Group M1 candles by parent bar open timestamp (floored to parent_seconds)."""
    buckets: dict[int, list[dict[str, Any]]] = {}
    if not m1_bars or parent_seconds <= 0:
        return buckets
    for b in m1_bars:
        ts = int(b["time"])
        key = (ts // parent_seconds) * parent_seconds
        buckets.setdefault(key, []).append(b)
    for key in buckets:
        buckets[key].sort(key=lambda x: int(x["time"]))
    return buckets


def _resolve_intrabar_hit(
    side: str,
    sl: float,
    tp: float | None,
    bar: dict[str, Any],
    half_spread: float,
    slip_price: float,
    m1_slice: list[dict[str, Any]] | None,
) -> tuple[str, float, int] | None:
    """Return ('SL'|'TP', exit_price, exit_time) or None.

    Uses M1 candles when available to determine which level was hit first.
    When M1 is unavailable or both levels hit inside the same bar, assumes SL first.
    """
    candidates = m1_slice if m1_slice else (bar,)
    for sub in candidates:
        sub_time = int(sub["time"])
        sub_low = float(sub["low"])
        sub_high = float(sub["high"])
        if side == "Buy":
            if (sub_low - half_spread) <= sl:
                return ("SL", sl - slip_price, sub_time)
            if tp is not None and (sub_high - half_spread) >= tp:
                return ("TP", tp, sub_time)
        else:
            if (sub_high + half_spread) >= sl:
                return ("SL", sl + slip_price, sub_time)
            if tp is not None and (sub_low + half_spread) <= tp:
                return ("TP", tp, sub_time)
    return None


def _compute_confidence_interval_95(pnls: list[float]) -> dict[str, Any]:
    """95% confidence interval for mean profit per trade (mean +/- 1.96 * SE)."""
    n = len(pnls)
    if n == 0:
        return {"count": 0, "mean": 0.0, "std": 0.0, "low": 0.0, "high": 0.0, "aboveZero": False}
    mean = sum(pnls) / n
    if n < 2:
        return {"count": n, "mean": round(mean, 2), "std": 0.0, "low": round(mean, 2), "high": round(mean, 2), "aboveZero": False}
    var = sum((x - mean) ** 2 for x in pnls) / (n - 1)
    std = math.sqrt(max(0.0, var))
    margin = 1.96 * (std / math.sqrt(n))
    low = mean - margin
    high = mean + margin
    return {
        "count": n,
        "mean": round(mean, 2),
        "std": round(std, 2),
        "low": round(low, 2),
        "high": round(high, 2),
        "aboveZero": low > 0.0,
    }


def _compute_walk_forward(trades: list[dict[str, Any]], num_periods: int = BACKTEST_WF_PERIODS) -> dict[str, Any]:
    """Evaluate profitability across consecutive chronological periods."""
    if not trades:
        return {"periods": [], "profitablePeriods": 0, "activePeriods": 0, "totalPeriods": num_periods, "majorityProfitable": False}
    sorted_trades = sorted(trades, key=lambda t: int(t.get("exitTime", 0)))
    t_start = int(sorted_trades[0].get("exitTime", 0))
    t_end = int(sorted_trades[-1].get("exitTime", 0))
    span = max(1, t_end - t_start)
    period_len = span / num_periods
    buckets: list[list[float]] = [[] for _ in range(num_periods)]
    for tr in sorted_trades:
        ts = int(tr.get("exitTime", 0))
        idx = min(num_periods - 1, max(0, int((ts - t_start) / period_len)))
        buckets[idx].append(float(tr.get("pnl", 0.0)))
    periods = []
    profitable = 0
    active = 0
    for idx, vals in enumerate(buckets):
        net = sum(vals)
        if vals:
            active += 1
            if net > 0:
                profitable += 1
        periods.append({"period": idx + 1, "trades": len(vals), "netAbs": round(net, 2), "profitable": net > 0 if vals else False})
    return {
        "periods": periods,
        "profitablePeriods": profitable,
        "activePeriods": active,
        "totalPeriods": num_periods,
        "majorityProfitable": active > 0 and profitable > (active / 2.0),
    }


def _compute_strategy_verdict(
    *,
    passed_base: bool,
    not_enough_data: bool,
    older: dict[str, Any] | None,
    newer: dict[str, Any] | None,
    walk_forward: dict[str, Any] | None = None,
    stress_net: float | None = None,
    ci95: dict[str, Any] | None = None,
) -> tuple[str, list[str]]:
    """Classify strategy strictly into GREAT, GOOD, or FAILED (after costs)."""
    _ = (passed_base, not_enough_data, walk_forward, stress_net, ci95)
    verdict, reasons, _ = _classify_backtest_verdict(older, newer)
    return verdict, reasons


def _compute_daily_swap(
    *,
    side: str,
    lot: float,
    price: float,
    swap_long: float,
    swap_short: float,
    swap_mode: int,
    point: float,
    value_per_price_unit_per_lot: float,
    contract_size: float,
    days: int,
) -> float:
    """Compute overnight swap in account currency (conservative fallback when mode unsupported)."""
    if days <= 0 or lot <= 0 or swap_mode == 0:
        return 0.0
    rate = swap_long if side == "Buy" else swap_short
    if rate == 0.0:
        return 0.0
    if swap_mode == 1:  # SYMBOL_SWAP_MODE_POINTS
        return rate * point * value_per_price_unit_per_lot * lot * days
    if swap_mode in (2, 3, 4):  # Currency/margin/deposit per lot
        return rate * lot * days
    if swap_mode in (5, 6):  # Annual percentage of notional
        notional = contract_size * price * lot if contract_size > 0 else 0.0
        return notional * (rate / 100.0) / 360.0 * days
    return rate * point * value_per_price_unit_per_lot * lot * days


def _run_backtest_segment(
    label: str,
    h1_bars: list[dict[str, Any]],
    start_idx: int,
    end_idx: int,
    h4_bars: list[dict[str, Any]],
    h4_ema_fast: list[float],
    h4_ema_slow: list[float],
    h1_atr: list[float],
    *,
    symbol: str,
    initial_equity: float,
    point: float,
    tick_value: float,
    tick_size: float,
    contract_size: float,
    volume_min: float,
    volume_max: float,
    volume_step: float,
    swap_long: float,
    swap_short: float,
    swap_mode: int,
    slippage_points: float,
    commission_per_lot: float,
    cost_multiplier: float = 1.0,
    m1_buckets: dict[int, list[dict[str, Any]]] | None = None,
    trade_sink: list[dict[str, Any]] | None = None,
    cancel_event: threading.Event | None = None,
    progress_cb: Callable[[float], None] | None = None,
) -> dict[str, Any] | None:
    """Run one chronological segment with strict next-bar execution and shared bot rules."""
    eff_slippage = slippage_points * cost_multiplier
    eff_commission = commission_per_lot * cost_multiplier
    value_per_price_unit_per_lot = (tick_value / tick_size) if tick_size > 0 else 0.0
    equity = initial_equity
    peak_equity = initial_equity
    max_dd_abs = 0.0
    max_dd_pct = 0.0
    halted_by_dd = False

    trades: list[dict[str, Any]] = []
    skipped_risk = 0
    skipped_spread = 0
    skipped_daily_loss = 0
    skipped_daily_trades = 0
    skipped_peak_dd = 0
    total_swap = 0.0
    total_commission = 0.0

    open_pos: dict[str, Any] | None = None
    pending_entry: dict[str, Any] | None = None
    pending_exit_reason: str | None = None

    current_day: datetime.date | None = None
    day_start_equity = initial_equity
    trades_today = 0

    h4_ptr = -1
    h4_count = len(h4_bars)
    total_steps = max(1, end_idx - start_idx)
    report_every = max(1, total_steps // 25)

    def record_equity(val: float) -> None:
        nonlocal peak_equity, max_dd_abs, max_dd_pct, halted_by_dd
        if val > peak_equity:
            peak_equity = val
        dd_abs = peak_equity - val
        dd_pct = (dd_abs / peak_equity) if peak_equity > 0 else 0.0
        if dd_abs > max_dd_abs:
            max_dd_abs = dd_abs
        if dd_pct > max_dd_pct:
            max_dd_pct = dd_pct
        if dd_pct >= MAX_PEAK_DRAWDOWN_PCT:
            halted_by_dd = True

    def close_position(exit_price: float, exit_time: int, reason: str, lot: float) -> None:
        nonlocal equity, open_pos, total_commission
        assert open_pos is not None
        direction = 1.0 if open_pos["side"] == "Buy" else -1.0
        gross = (exit_price - open_pos["entry_price"]) * direction * value_per_price_unit_per_lot * lot
        comm = eff_commission * lot
        swap_accrued = float(open_pos.get("swap", 0.0))
        pnl = gross - comm + swap_accrued
        total_commission += comm
        equity += gross - comm
        tr_rec = {
            "side": open_pos["side"],
            "entryTime": open_pos["entry_time"],
            "exitTime": exit_time,
            "pnl": pnl,
            "swap": swap_accrued,
            "reason": reason,
        }
        trades.append(tr_rec)
        if trade_sink is not None:
            trade_sink.append(tr_rec)
        open_pos = None
        record_equity(equity)

    for step_idx, i in enumerate(range(start_idx, end_idx)):
        if cancel_event is not None and cancel_event.is_set():
            return None
        if progress_cb is not None and (step_idx % report_every == 0 or step_idx == total_steps - 1):
            progress_cb((step_idx + 1) / total_steps)

        bar = h1_bars[i]
        bar_time = int(bar["time"])
        bar_dt = datetime.fromtimestamp(bar_time, tz=timezone.utc)
        bar_date = bar_dt.date()
        if current_day is None:
            current_day = bar_date
            day_start_equity = equity
            trades_today = 0
        elif bar_date != current_day:
            days_elapsed = max(1, (bar_date - current_day).days)
            if open_pos is not None:
                swap_delta = _compute_daily_swap(
                    side=open_pos["side"],
                    lot=open_pos["lot"],
                    price=float(bar["open"]),
                    swap_long=swap_long,
                    swap_short=swap_short,
                    swap_mode=swap_mode,
                    point=point,
                    value_per_price_unit_per_lot=value_per_price_unit_per_lot,
                    contract_size=contract_size,
                    days=days_elapsed,
                )
                open_pos["swap"] = float(open_pos.get("swap", 0.0)) + swap_delta
                total_swap += swap_delta
                equity += swap_delta
                record_equity(equity)
            current_day = bar_date
            day_start_equity = equity
            trades_today = 0

        spread_pts = float(bar["spread"]) * cost_multiplier
        spread_price = spread_pts * point
        half_spread = spread_price / 2.0
        slip_price = eff_slippage * point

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
            spread_ok, _pts, _pct, _reason = _check_spread_allowed(symbol, spread_price, point, sl_dist)
            if not spread_ok:
                skipped_spread += 1
            elif halted_by_dd:
                skipped_peak_dd += 1
            elif day_start_equity > 0 and (day_start_equity - equity) / day_start_equity >= MAX_DAILY_LOSS_PCT:
                skipped_daily_loss += 1
            elif trades_today >= MAX_TRADES_PER_DAY:
                skipped_daily_trades += 1
            else:
                lot, _risk, _skip = _calculate_order_size(
                    equity=equity,
                    sl_dist=sl_dist,
                    spread_points=spread_pts,
                    point=point,
                    tick_value=tick_value,
                    tick_size=tick_size,
                    volume_min=volume_min,
                    volume_max=volume_max,
                    volume_step=volume_step,
                    slippage_points=eff_slippage,
                    commission_per_lot=eff_commission,
                )
                if lot <= 0:
                    skipped_risk += 1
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
                        "swap": 0.0,
                    }
                    trades_today += 1
            pending_entry = None

        # 3) Check intrabar SL / TP using M1 candles when available (else assume SL first).
        if open_pos is not None:
            m1_slice = m1_buckets.get((bar_time // H1_SECONDS) * H1_SECONDS) if m1_buckets else None
            hit = _resolve_intrabar_hit(
                open_pos["side"], open_pos["sl"], open_pos["tp"],
                bar, half_spread, slip_price, m1_slice,
            )
            if hit is not None:
                hit_reason, hit_price, hit_time = hit
                close_position(hit_price, hit_time, hit_reason, open_pos["lot"])

        # Advance strictly closed H4 bar pointer relative to H1 bar close.
        h1_close_time = bar_time + H1_SECONDS
        while h4_ptr + 1 < h4_count and (h4_bars[h4_ptr + 1]["time"] + H4_SECONDS) <= h1_close_time:
            h4_ptr += 1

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

        is_day_close = bar_dt.hour >= DAY_TRADE_CLOSE_HOUR
        if open_pos is not None:
            if is_day_close:
                pending_exit_reason = "DayClose"
                continue
            if open_pos["side"] == "Buy" and sig["exitLong"]:
                pending_exit_reason = "Exit10Low"
            elif open_pos["side"] == "Sell" and sig["exitShort"]:
                pending_exit_reason = "Exit10High"
            continue

        if is_day_close:
            continue
        if not (SESSION_START_HOUR <= bar_dt.hour < SESSION_END_HOUR):
            continue
        atr = h1_atr[i]
        if not (math.isfinite(atr) and atr > 0):
            continue

        if sig["entry"] is not None:
            sl_dist = atr * SL_ATR_MULT_ALIAS
            tp_dist = sl_dist * SL_TP_RR
            pending_entry = {"side": sig["entry"], "sl_dist": sl_dist, "tp_dist": tp_dist}

    if open_pos is not None:
        last_bar = h1_bars[end_idx - 1]
        half_spread = (float(last_bar["spread"]) * point) / 2.0
        exit_price = last_bar["close"] - half_spread if open_pos["side"] == "Buy" else last_bar["close"] + half_spread
        close_position(exit_price, int(last_bar["time"]), "EndOfTest", open_pos["lot"])

    count = len(trades)
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] < 0]
    gross_win = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    net = equity - initial_equity
    pf: float | None
    if gross_loss > 0:
        pf = round(gross_win / gross_loss, 2)
    elif gross_win > 0:
        pf = None  # Infinite (no losing trades)
    else:
        pf = 0.0
    total_skipped = skipped_risk + skipped_spread + skipped_daily_loss + skipped_daily_trades + skipped_peak_dd
    return {
        "label": label,
        "start": datetime.fromtimestamp(int(h1_bars[start_idx]["time"]), tz=timezone.utc).strftime("%Y-%m-%d"),
        "end": datetime.fromtimestamp(int(h1_bars[end_idx - 1]["time"]), tz=timezone.utc).strftime("%Y-%m-%d"),
        "startEquity": round(initial_equity, 2),
        "endEquity": round(equity, 2),
        "trades": count,
        "wins": len(wins),
        "losses": len(losses),
        "winRatePct": round((len(wins) / count * 100.0) if count else 0.0, 2),
        "profitFactor": pf,
        "profitFactorInfinite": gross_loss == 0 and gross_win > 0,
        "netAbs": round(net, 2),
        "netPct": round((net / initial_equity * 100.0) if initial_equity > 0 else 0.0, 2),
        "maxDdAbs": round(max_dd_abs, 2),
        "maxDdPct": round(max_dd_pct * 100.0, 2),
        "skipped": total_skipped,
        "skippedRisk": skipped_risk,
        "skippedSpread": skipped_spread,
        "skippedDailyLoss": skipped_daily_loss,
        "skippedDailyTrades": skipped_daily_trades,
        "skippedPeakDd": skipped_peak_dd,
        "haltedByDd": halted_by_dd,
        "totalSwap": round(total_swap, 2),
        "totalCommission": round(total_commission, 2),
    }


SL_ATR_MULT_ALIAS = ATR_SL_MULTIPLIER


def run_trend_breakout_backtest(
    *,
    symbol: str,
    h1_bars: list[dict[str, Any]],
    h4_bars: list[dict[str, Any]],
    m1_bars: list[dict[str, Any]] | None = None,
    info,
    initial_equity: float,
    now: float,
    slippage_points: float = SLIPPAGE_POINTS,
    commission_per_lot: float = COMMISSION_PER_LOT,
    cancel_event: threading.Event | None = None,
    progress_cb: Callable[[float, str], None] | None = None,
) -> dict[str, Any] | None:
    """Run full 70/30 out-of-sample backtest + walk-forward, +50% cost stress test, and 95% CI."""
    config_hash = _backtest_config_hash(symbol, info)
    tested_at = int(now)
    expires_at = tested_at + BACKTEST_PASS_TTL_SECONDS

    if len(h1_bars) < BACKTEST_MIN_H1_BARS or len(h4_bars) < H4_EMA_SLOW + 10:
        return {
            "symbol": symbol,
            "status": VERDICT_FAILED,
            "verdict": VERDICT_FAILED,
            "passed": False,
            "notEnoughData": True,
            "reasons": [
                f"Not enough data to judge ({len(h1_bars)} H1 bars, {len(h4_bars)} H4 bars; need at least {BACKTEST_MIN_H1_BARS} H1 and {H4_EMA_SLOW + 10} H4)."
            ],
            "older": None,
            "newer": None,
            "walkForward": None,
            "stressTest": None,
            "confidence95": None,
            "usedM1": bool(m1_bars),
            "equity": round(initial_equity, 2),
            "h1Bars": len(h1_bars),
            "h4Bars": len(h4_bars),
            "testedAt": tested_at,
            "expiresAt": expires_at,
            "configHash": config_hash,
            "note": "Historical high-impact news timestamps are unavailable from MT5; news filter is not applied in backtests.",
        }

    h1_sorted = sorted(h1_bars, key=lambda b: int(b["time"]))
    h4_sorted = sorted(h4_bars, key=lambda b: int(b["time"]))
    m1_buckets = _bucket_m1_bars(m1_bars, H1_SECONDS)

    if progress_cb:
        progress_cb(10.0, "Computing H4 EMAs and H1 ATR")
    h4_fast = _compute_ema_aligned([float(b["close"]) for b in h4_sorted], H4_EMA_FAST)
    h4_slow = _compute_ema_aligned([float(b["close"]) for b in h4_sorted], H4_EMA_SLOW)
    h1_atr = _compute_atr_aligned(h1_sorted, ATR_PERIOD)

    warmup_start = max(H1_ENTRY_LOOKBACK, H1_EXIT_LOOKBACK, ATR_PERIOD) + 1
    total_eval = len(h1_sorted) - warmup_start
    split_idx = warmup_start + int(total_eval * 0.70)

    common = dict(
        symbol=symbol,
        h4_bars=h4_sorted,
        h4_ema_fast=h4_fast,
        h4_ema_slow=h4_slow,
        h1_atr=h1_atr,
        initial_equity=initial_equity,
        point=_safe_float(getattr(info, "point", 0.0)),
        tick_value=_safe_float(getattr(info, "trade_tick_value", 0.0)),
        tick_size=_safe_float(getattr(info, "trade_tick_size", 0.0)),
        contract_size=_safe_float(getattr(info, "trade_contract_size", 0.0)),
        volume_min=_safe_float(getattr(info, "volume_min", 0.01), 0.01),
        volume_max=_safe_float(getattr(info, "volume_max", MAX_LOT_SIZE), MAX_LOT_SIZE),
        volume_step=_safe_float(getattr(info, "volume_step", 0.01), 0.01),
        swap_long=_safe_float(getattr(info, "swap_long", 0.0), 0.0),
        swap_short=_safe_float(getattr(info, "swap_short", 0.0), 0.0),
        swap_mode=int(getattr(info, "swap_mode", 0) or 0),
        slippage_points=slippage_points,
        commission_per_lot=commission_per_lot,
        m1_buckets=m1_buckets,
        cancel_event=cancel_event,
    )

    all_trades: list[dict[str, Any]] = []
    if progress_cb:
        progress_cb(15.0, "Simulating older 70%")
    older = _run_backtest_segment(
        "Older 70%",
        h1_sorted,
        warmup_start,
        split_idx,
        trade_sink=all_trades,
        progress_cb=(lambda frac: progress_cb(15.0 + frac * 55.0, "Simulating older 70%")) if progress_cb else None,
        **common,
    )
    if older is None:
        return None

    if progress_cb:
        progress_cb(70.0, "Simulating newest 30%")
    newer = _run_backtest_segment(
        "Newest 30%",
        h1_sorted,
        split_idx,
        len(h1_sorted),
        trade_sink=all_trades,
        progress_cb=(lambda frac: progress_cb(70.0 + frac * 28.0, "Simulating newest 30%")) if progress_cb else None,
        **common,
    )
    if newer is None:
        return None

    stress_older = _run_backtest_segment("Older 70% (+50% costs)", h1_sorted, warmup_start, split_idx, cost_multiplier=BACKTEST_COST_STRESS_MULT, **common)
    stress_newer = _run_backtest_segment("Newest 30% (+50% costs)", h1_sorted, split_idx, len(h1_sorted), cost_multiplier=BACKTEST_COST_STRESS_MULT, **common)
    if stress_older is None or stress_newer is None:
        return None
    stress_net = round(stress_older["netAbs"] + stress_newer["netAbs"], 2)
    walk_forward = _compute_walk_forward(all_trades)
    ci95 = _compute_confidence_interval_95([float(t["pnl"]) for t in all_trades])

    res = _finalize_strategy_result(
        strategy_id=STRATEGY_TREND_BREAKOUT,
        symbol=symbol,
        older=older,
        newer=newer,
        initial_equity=initial_equity,
        h1_count=len(h1_sorted),
        h4_count=len(h4_sorted),
        m15_count=0,
        tested_at=tested_at,
        expires_at=expires_at,
        config_hash=config_hash,
        walk_forward=walk_forward,
        stress_net=stress_net,
        ci95=ci95,
        used_m1=bool(m1_buckets),
    )
    if progress_cb:
        progress_cb(100.0, "Complete")
    return res


def _finalize_strategy_result(
    *,
    strategy_id: str,
    symbol: str,
    older: dict[str, Any],
    newer: dict[str, Any],
    initial_equity: float,
    h1_count: int,
    h4_count: int,
    m15_count: int,
    tested_at: int,
    expires_at: int,
    config_hash: str,
    walk_forward: dict[str, Any] | None = None,
    stress_net: float | None = None,
    ci95: dict[str, Any] | None = None,
    used_m1: bool = False,
) -> dict[str, Any]:
    verdict, reasons, not_enough_data = _classify_backtest_verdict(older, newer)
    passed = verdict in (VERDICT_GREAT, VERDICT_GOOD)
    status = verdict

    return {
        "strategyId": strategy_id,
        "strategyName": STRATEGY_NAME_BY_ID.get(strategy_id, strategy_id),
        "symbol": symbol,
        "status": status,
        "verdict": verdict,
        "passed": passed,
        "notEnoughData": not_enough_data,
        "reasons": reasons,
        "older": older,
        "newer": newer,
        "walkForward": walk_forward,
        "stressTest": {
            "costMultiplier": BACKTEST_COST_STRESS_MULT,
            "netAbs": stress_net,
            "profitable": stress_net is not None and stress_net > 0,
        } if stress_net is not None else None,
        "confidence95": ci95,
        "usedM1": used_m1,
        "equity": round(initial_equity, 2),
        "h1Bars": h1_count,
        "h4Bars": h4_count,
        "m15Bars": m15_count,
        "testedAt": tested_at,
        "expiresAt": expires_at,
        "configHash": config_hash,
        "note": "Historical high-impact news timestamps are unavailable from MT5; news filter is not applied in backtests.",
    }


def _run_intraday_segment(
    strategy_id: str,
    label: str,
    m15_bars: list[dict[str, Any]],
    start_idx: int,
    end_idx: int,
    *,
    symbol: str,
    initial_equity: float,
    point: float,
    tick_value: float,
    tick_size: float,
    contract_size: float,
    volume_min: float,
    volume_max: float,
    volume_step: float,
    swap_long: float,
    swap_short: float,
    swap_mode: int,
    slippage_points: float,
    commission_per_lot: float,
    m15_atr: list[float],
    m15_adx: list[float],
    m15_rsi: list[float],
    m15_bb_mid: list[float],
    m15_bb_upper: list[float],
    m15_bb_lower: list[float],
    m15_ema20: list[float],
    h1_bars: list[dict[str, Any]],
    h1_ema_fast: list[float],
    h1_ema_slow: list[float],
    cost_multiplier: float = 1.0,
    m1_buckets: dict[int, list[dict[str, Any]]] | None = None,
    trade_sink: list[dict[str, Any]] | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any] | None:
    """Run one chronological M15 segment for strategies B, C, or D (next-bar open, no look-ahead)."""
    eff_slippage = slippage_points * cost_multiplier
    eff_commission = commission_per_lot * cost_multiplier
    value_per_price_unit_per_lot = (tick_value / tick_size) if tick_size > 0 else 0.0
    equity = initial_equity
    peak_equity = initial_equity
    max_dd_abs = 0.0
    max_dd_pct = 0.0
    halted_by_dd = False
    trades: list[dict[str, Any]] = []
    skipped_risk = 0
    skipped_spread = 0
    skipped_daily_loss = 0
    skipped_daily_trades = 0
    skipped_peak_dd = 0
    total_swap = 0.0
    total_commission = 0.0

    open_pos: dict[str, Any] | None = None
    pending_entry: dict[str, Any] | None = None
    pending_exit_reason: str | None = None

    current_day: datetime.date | None = None
    day_start_equity = initial_equity
    trades_today = 0
    lrb_high: float | None = None
    lrb_low: float | None = None
    lrb_traded_today = False
    h1_ptr = -1
    h1_count = len(h1_bars)

    def record_equity(val: float) -> None:
        nonlocal peak_equity, max_dd_abs, max_dd_pct, halted_by_dd
        if val > peak_equity:
            peak_equity = val
        dd_abs = peak_equity - val
        dd_pct = (dd_abs / peak_equity) if peak_equity > 0 else 0.0
        if dd_abs > max_dd_abs:
            max_dd_abs = dd_abs
        if dd_pct > max_dd_pct:
            max_dd_pct = dd_pct
        if dd_pct >= MAX_PEAK_DRAWDOWN_PCT:
            halted_by_dd = True

    def close_position(exit_price: float, exit_time: int, reason: str, lot: float) -> None:
        nonlocal equity, open_pos, total_commission
        assert open_pos is not None
        direction = 1.0 if open_pos["side"] == "Buy" else -1.0
        gross = (exit_price - open_pos["entry_price"]) * direction * value_per_price_unit_per_lot * lot
        comm = eff_commission * lot
        swap_accrued = float(open_pos.get("swap", 0.0))
        pnl = gross - comm + swap_accrued
        total_commission += comm
        equity += gross - comm
        tr_rec = {
            "side": open_pos["side"],
            "entryTime": open_pos["entry_time"],
            "exitTime": exit_time,
            "pnl": pnl,
            "swap": swap_accrued,
            "reason": reason,
        }
        trades.append(tr_rec)
        if trade_sink is not None:
            trade_sink.append(tr_rec)
        open_pos = None
        record_equity(equity)

    for i in range(start_idx, end_idx):
        if cancel_event is not None and cancel_event.is_set():
            return None
        bar = m15_bars[i]
        bar_time = int(bar["time"])
        bar_dt = datetime.fromtimestamp(bar_time, tz=timezone.utc)
        bar_date = bar_dt.date()
        hour = bar_dt.hour
        if current_day is None:
            current_day = bar_date
            day_start_equity = equity
            trades_today = 0
        elif bar_date != current_day:
            days_elapsed = max(1, (bar_date - current_day).days)
            if open_pos is not None:
                swap_delta = _compute_daily_swap(
                    side=open_pos["side"], lot=open_pos["lot"], price=float(bar["open"]),
                    swap_long=swap_long, swap_short=swap_short, swap_mode=swap_mode,
                    point=point, value_per_price_unit_per_lot=value_per_price_unit_per_lot,
                    contract_size=contract_size, days=days_elapsed,
                )
                open_pos["swap"] = float(open_pos.get("swap", 0.0)) + swap_delta
                total_swap += swap_delta
                equity += swap_delta
                record_equity(equity)
            current_day = bar_date
            day_start_equity = equity
            trades_today = 0
            lrb_high = None
            lrb_low = None
            lrb_traded_today = False

        spread_pts = float(bar["spread"]) * cost_multiplier
        spread_price = spread_pts * point
        half_spread = spread_price / 2.0
        slip_price = eff_slippage * point

        # 1) Execute pending exit at OPEN of bar i (no look-ahead).
        if pending_exit_reason is not None and open_pos is not None:
            exit_price = bar["open"] - half_spread - slip_price if open_pos["side"] == "Buy" else bar["open"] + half_spread + slip_price
            close_position(exit_price, bar_time, pending_exit_reason, open_pos["lot"])
            pending_exit_reason = None

        # 2) Execute pending entry at OPEN of bar i (no look-ahead).
        if pending_entry is not None and open_pos is None:
            side = pending_entry["side"]
            sl_dist = pending_entry["sl_dist"]
            tp_dist = pending_entry["tp_dist"]
            spread_ok, _pts, _pct, _reason = _check_spread_allowed(symbol, spread_price, point, sl_dist)
            if not spread_ok:
                skipped_spread += 1
            elif halted_by_dd:
                skipped_peak_dd += 1
            elif day_start_equity > 0 and (day_start_equity - equity) / day_start_equity >= MAX_DAILY_LOSS_PCT:
                skipped_daily_loss += 1
            elif trades_today >= MAX_TRADES_PER_DAY:
                skipped_daily_trades += 1
            else:
                lot, _risk, _skip = _calculate_order_size(
                    equity=equity, sl_dist=sl_dist, spread_points=spread_pts,
                    point=point, tick_value=tick_value, tick_size=tick_size,
                    volume_min=volume_min, volume_max=volume_max, volume_step=volume_step,
                    slippage_points=slippage_points, commission_per_lot=commission_per_lot,
                )
                if lot <= 0:
                    skipped_risk += 1
                else:
                    if side == "Buy":
                        entry_price = bar["open"] + half_spread + slip_price
                        sl_price = entry_price - sl_dist
                        tp_price = (entry_price + tp_dist) if tp_dist is not None else None
                    else:
                        entry_price = bar["open"] - half_spread - slip_price
                        sl_price = entry_price + sl_dist
                        tp_price = (entry_price - tp_dist) if tp_dist is not None else None
                    open_pos = {
                        "side": side, "entry_time": bar_time, "entry_price": entry_price,
                        "sl": sl_price, "tp": tp_price, "lot": lot, "swap": 0.0,
                    }
                    trades_today += 1
                    if strategy_id == STRATEGY_LONDON_RANGE:
                        lrb_traded_today = True
            pending_entry = None

        # 3) Check intrabar SL / TP using M1 candles when available (else assume SL first).
        if open_pos is not None:
            m1_slice = m1_buckets.get((bar_time // M15_SECONDS) * M15_SECONDS) if m1_buckets else None
            hit = _resolve_intrabar_hit(
                open_pos["side"], open_pos["sl"], open_pos["tp"],
                bar, half_spread, slip_price, m1_slice,
            )
            if hit is not None:
                hit_reason, hit_price, hit_time = hit
                close_position(hit_price, hit_time, hit_reason, open_pos["lot"])

        # Track 06:00-08:00 UTC range using closed M15 bars.
        if LRB_RANGE_START_HOUR <= hour < LRB_RANGE_END_HOUR:
            h_val = float(bar["high"])
            l_val = float(bar["low"])
            lrb_high = h_val if lrb_high is None else max(lrb_high, h_val)
            lrb_low = l_val if lrb_low is None else min(lrb_low, l_val)

        # Advance strictly closed H1 pointer relative to close of M15 bar i.
        m15_close_time = bar_time + M15_SECONDS
        while h1_ptr + 1 < h1_count and (int(h1_bars[h1_ptr + 1]["time"]) + H1_SECONDS) <= m15_close_time:
            h1_ptr += 1

        if i + 1 >= end_idx:
            continue

        # Close by 17:00 UTC for B, C, and D (or weekend).
        must_close = (hour >= INTRADAY_CLOSE_HOUR) or (bar_dt.weekday() == 4 and hour >= INTRADAY_CLOSE_HOUR)
        if open_pos is not None:
            if must_close:
                pending_exit_reason = "SessionClose"
                continue
            if strategy_id == STRATEGY_RANGE_REVERSION:
                rr_sig = evaluate_range_reversion_signal(
                    bar_close=float(bar["close"]),
                    adx=m15_adx[i], rsi=m15_rsi[i],
                    bb_mid=m15_bb_mid[i], bb_upper=m15_bb_upper[i], bb_lower=m15_bb_lower[i],
                )
                if open_pos["side"] == "Buy" and rr_sig["exitLong"]:
                    pending_exit_reason = "BBMid"
                elif open_pos["side"] == "Sell" and rr_sig["exitShort"]:
                    pending_exit_reason = "BBMid"
            continue

        if not (INTRADAY_ENTRY_START_HOUR <= hour < INTRADAY_ENTRY_END_HOUR):
            continue

        if strategy_id == STRATEGY_LONDON_RANGE:
            side = evaluate_london_range_signal(
                bar_close=float(bar["close"]),
                range_high=lrb_high, range_low=lrb_low,
                hour_utc=hour, already_traded_today=lrb_traded_today,
            )
            if side is not None and lrb_high is not None and lrb_low is not None:
                sl_dist = lrb_high - lrb_low
                if sl_dist > 0:
                    pending_entry = {"side": side, "sl_dist": sl_dist, "tp_dist": sl_dist * LRB_RR}
        elif strategy_id == STRATEGY_RANGE_REVERSION:
            atr = m15_atr[i]
            if not (math.isfinite(atr) and atr > 0):
                continue
            rr_sig = evaluate_range_reversion_signal(
                bar_close=float(bar["close"]),
                adx=m15_adx[i], rsi=m15_rsi[i],
                bb_mid=m15_bb_mid[i], bb_upper=m15_bb_upper[i], bb_lower=m15_bb_lower[i],
            )
            if rr_sig["entry"] is not None:
                pending_entry = {"side": rr_sig["entry"], "sl_dist": atr * RR_SL_ATR_MULT, "tp_dist": None}
        elif strategy_id == STRATEGY_TREND_PULLBACK:
            atr = m15_atr[i]
            if not (math.isfinite(atr) and atr > 0):
                continue
            h1_fast = h1_ema_fast[h1_ptr] if h1_ptr >= TPB_H1_EMA_SLOW else math.nan
            h1_slow = h1_ema_slow[h1_ptr] if h1_ptr >= TPB_H1_EMA_SLOW else math.nan
            side = evaluate_trend_pullback_signal(
                h1_fast=h1_fast, h1_slow=h1_slow,
                m15_low=float(bar["low"]), m15_high=float(bar["high"]),
                m15_close=float(bar["close"]), m15_ema20=m15_ema20[i],
            )
            if side is not None:
                sl_dist = atr * TPB_SL_ATR_MULT
                pending_entry = {"side": side, "sl_dist": sl_dist, "tp_dist": sl_dist * TPB_RR}

    if open_pos is not None:
        last_bar = m15_bars[end_idx - 1]
        half_spread = (float(last_bar["spread"]) * point) / 2.0
        exit_price = last_bar["close"] - half_spread if open_pos["side"] == "Buy" else last_bar["close"] + half_spread
        close_position(exit_price, int(last_bar["time"]), "EndOfTest", open_pos["lot"])

    count = len(trades)
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] < 0]
    gross_win = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    net = equity - initial_equity
    pf: float | None = round(gross_win / gross_loss, 2) if gross_loss > 0 else (None if gross_win > 0 else 0.0)
    total_skipped = skipped_risk + skipped_spread + skipped_daily_loss + skipped_daily_trades + skipped_peak_dd
    return {
        "label": label,
        "start": datetime.fromtimestamp(int(m15_bars[start_idx]["time"]), tz=timezone.utc).strftime("%Y-%m-%d"),
        "end": datetime.fromtimestamp(int(m15_bars[end_idx - 1]["time"]), tz=timezone.utc).strftime("%Y-%m-%d"),
        "startEquity": round(initial_equity, 2),
        "endEquity": round(equity, 2),
        "trades": count,
        "wins": len(wins),
        "losses": len(losses),
        "winRatePct": round((len(wins) / count * 100.0) if count else 0.0, 2),
        "profitFactor": pf,
        "profitFactorInfinite": gross_loss == 0 and gross_win > 0,
        "netAbs": round(net, 2),
        "netPct": round((net / initial_equity * 100.0) if initial_equity > 0 else 0.0, 2),
        "maxDdAbs": round(max_dd_abs, 2),
        "maxDdPct": round(max_dd_pct * 100.0, 2),
        "skipped": total_skipped,
        "skippedRisk": skipped_risk,
        "skippedSpread": skipped_spread,
        "skippedDailyLoss": skipped_daily_loss,
        "skippedDailyTrades": skipped_daily_trades,
        "skippedPeakDd": skipped_peak_dd,
        "haltedByDd": halted_by_dd,
        "totalSwap": round(total_swap, 2),
        "totalCommission": round(total_commission, 2),
    }


def select_best_strategy_from_older(strategies: dict[str, dict[str, Any]]) -> str | None:
    """Select the single best strategy using ONLY the older 70% segment (never newest 30%)."""
    best_id: str | None = None
    best_net = 0.0
    for sid in VALID_STRATEGIES:
        res = strategies.get(sid)
        if not isinstance(res, dict):
            continue
        older = res.get("older")
        if not isinstance(older, dict):
            continue
        net_abs = _safe_float(older.get("netAbs"), -math.inf)
        trades = int(older.get("trades", 0) or 0)
        if trades > 0 and net_abs > best_net:
            best_net = net_abs
            best_id = sid
    return best_id


def run_all_strategies_backtest(
    *,
    symbol: str,
    h1_bars: list[dict[str, Any]],
    h4_bars: list[dict[str, Any]],
    m15_bars: list[dict[str, Any]],
    m1_bars: list[dict[str, Any]] | None = None,
    info,
    initial_equity: float,
    is_research: bool = False,
    now: float,
    slippage_points: float = SLIPPAGE_POINTS,
    commission_per_lot: float = COMMISSION_PER_LOT,
    cancel_event: threading.Event | None = None,
    progress_cb: Callable[[float, str], None] | None = None,
) -> dict[str, Any] | None:
    """Run all 4 strategies with M1 intrabar resolution, walk-forward, +50% cost stress, and 95% CI."""
    tested_at = int(now)
    expires_at = tested_at + BACKTEST_PASS_TTL_SECONDS
    strategies: dict[str, dict[str, Any]] = {}

    if progress_cb:
        progress_cb(5.0, "Running A: Trend Breakout")
    res_a = run_trend_breakout_backtest(
        symbol=symbol,
        h1_bars=h1_bars,
        h4_bars=h4_bars,
        m1_bars=m1_bars,
        info=info,
        initial_equity=initial_equity,
        now=now,
        slippage_points=slippage_points,
        commission_per_lot=commission_per_lot,
        cancel_event=cancel_event,
    )
    if res_a is None:
        return None
    res_a["strategyId"] = STRATEGY_TREND_BREAKOUT
    res_a["strategyName"] = STRATEGY_NAME_BY_ID[STRATEGY_TREND_BREAKOUT]
    res_a["m15Bars"] = len(m15_bars)
    res_a["isResearch"] = bool(is_research)
    strategies[STRATEGY_TREND_BREAKOUT] = res_a

    m15_sorted = sorted(m15_bars, key=lambda b: int(b["time"]))
    h1_sorted = sorted(h1_bars, key=lambda b: int(b["time"]))
    m1_m15_buckets = _bucket_m1_bars(m1_bars, M15_SECONDS)
    intraday_ids = (STRATEGY_LONDON_RANGE, STRATEGY_RANGE_REVERSION, STRATEGY_TREND_PULLBACK)

    if len(m15_sorted) < BACKTEST_MIN_M15_BARS:
        for sid in intraday_ids:
            strategies[sid] = {
                "strategyId": sid,
                "strategyName": STRATEGY_NAME_BY_ID[sid],
                "symbol": symbol,
                "status": VERDICT_FAILED,
                "verdict": VERDICT_FAILED,
                "passed": False,
                "notEnoughData": True,
                "isResearch": bool(is_research),
                "reasons": [f"Not enough data to judge ({len(m15_sorted)} M15 bars; need at least {BACKTEST_MIN_M15_BARS})."],
                "older": None,
                "newer": None,
                "walkForward": None,
                "stressTest": None,
                "confidence95": None,
                "usedM1": bool(m1_m15_buckets),
                "equity": round(initial_equity, 2),
                "h1Bars": len(h1_sorted),
                "h4Bars": len(h4_bars),
                "m15Bars": len(m15_sorted),
                "testedAt": tested_at,
                "expiresAt": expires_at,
                "configHash": _backtest_config_hash(symbol, info, sid),
                "note": "Historical high-impact news timestamps are unavailable from MT5; news filter is not applied in backtests.",
            }
    else:
        closes = [float(b["close"]) for b in m15_sorted]
        m15_atr = _compute_atr_aligned(m15_sorted, ATR_PERIOD)
        m15_adx = _compute_adx_aligned(m15_sorted, RR_ADX_PERIOD)
        m15_rsi = _compute_rsi_aligned(closes, RR_RSI_PERIOD)
        m15_bb_mid, m15_bb_upper, m15_bb_lower = _compute_bollinger_aligned(closes, RR_BB_PERIOD, RR_BB_STD)
        m15_ema20 = _compute_ema_aligned(closes, TPB_M15_EMA)
        h1_fast = _compute_ema_aligned([float(b["close"]) for b in h1_sorted], TPB_H1_EMA_FAST)
        h1_slow = _compute_ema_aligned([float(b["close"]) for b in h1_sorted], TPB_H1_EMA_SLOW)

        warmup_start = max(RR_BB_PERIOD, 2 * RR_ADX_PERIOD + 1, TPB_M15_EMA, ATR_PERIOD) + 1
        split_idx = warmup_start + int((len(m15_sorted) - warmup_start) * 0.70)

        common = dict(
            symbol=symbol,
            initial_equity=initial_equity,
            point=_safe_float(getattr(info, "point", 0.0)),
            tick_value=_safe_float(getattr(info, "trade_tick_value", 0.0)),
            tick_size=_safe_float(getattr(info, "trade_tick_size", 0.0)),
            contract_size=_safe_float(getattr(info, "trade_contract_size", 0.0)),
            volume_min=_safe_float(getattr(info, "volume_min", 0.01), 0.01),
            volume_max=_safe_float(getattr(info, "volume_max", MAX_LOT_SIZE), MAX_LOT_SIZE),
            volume_step=_safe_float(getattr(info, "volume_step", 0.01), 0.01),
            swap_long=_safe_float(getattr(info, "swap_long", 0.0), 0.0),
            swap_short=_safe_float(getattr(info, "swap_short", 0.0), 0.0),
            swap_mode=int(getattr(info, "swap_mode", 0) or 0),
            slippage_points=slippage_points,
            commission_per_lot=commission_per_lot,
            m15_atr=m15_atr,
            m15_adx=m15_adx,
            m15_rsi=m15_rsi,
            m15_bb_mid=m15_bb_mid,
            m15_bb_upper=m15_bb_upper,
            m15_bb_lower=m15_bb_lower,
            m15_ema20=m15_ema20,
            h1_bars=h1_sorted,
            h1_ema_fast=h1_fast,
            h1_ema_slow=h1_slow,
            m1_buckets=m1_m15_buckets,
            cancel_event=cancel_event,
        )

        progress_marks = {
            STRATEGY_LONDON_RANGE: (30.0, "Running B: London Range Breakout"),
            STRATEGY_RANGE_REVERSION: (55.0, "Running C: Range Reversion"),
            STRATEGY_TREND_PULLBACK: (80.0, "Running D: Trend Pullback"),
        }
        for sid in intraday_ids:
            pct, stage = progress_marks[sid]
            if progress_cb:
                progress_cb(pct, stage)
            all_trades: list[dict[str, Any]] = []
            older = _run_intraday_segment(sid, "Older 70%", m15_sorted, warmup_start, split_idx, trade_sink=all_trades, **common)
            if older is None:
                return None
            newer = _run_intraday_segment(sid, "Newest 30%", m15_sorted, split_idx, len(m15_sorted), trade_sink=all_trades, **common)
            if newer is None:
                return None
            s_old = _run_intraday_segment(sid, "Older 70% (+50% costs)", m15_sorted, warmup_start, split_idx, cost_multiplier=BACKTEST_COST_STRESS_MULT, **common)
            s_new = _run_intraday_segment(sid, "Newest 30% (+50% costs)", m15_sorted, split_idx, len(m15_sorted), cost_multiplier=BACKTEST_COST_STRESS_MULT, **common)
            if s_old is None or s_new is None:
                return None
            stress_net = round(s_old["netAbs"] + s_new["netAbs"], 2)
            wf = _compute_walk_forward(all_trades)
            ci95 = _compute_confidence_interval_95([float(t["pnl"]) for t in all_trades])
            entry = _finalize_strategy_result(
                strategy_id=sid,
                symbol=symbol,
                older=older,
                newer=newer,
                initial_equity=initial_equity,
                h1_count=len(h1_sorted),
                h4_count=len(h4_bars),
                m15_count=len(m15_sorted),
                tested_at=tested_at,
                expires_at=expires_at,
                config_hash=_backtest_config_hash(symbol, info, sid),
                walk_forward=wf,
                stress_net=stress_net,
                ci95=ci95,
                used_m1=bool(m1_m15_buckets),
            )
            entry["isResearch"] = bool(is_research)
            strategies[sid] = entry

    # Choose strictly from older 70%; recommend GREAT before GOOD.
    older_candidates = sorted(
        (
            (sid, _safe_float(strategies[sid]["older"].get("netAbs"), -math.inf))
            for sid in VALID_STRATEGIES
            if isinstance(strategies.get(sid), dict)
            and isinstance(strategies[sid].get("older"), dict)
            and int(strategies[sid]["older"].get("trades", 0) or 0) > 0
            and _safe_float(strategies[sid]["older"].get("netAbs"), 0.0) > 0
        ),
        key=lambda item: item[1],
        reverse=True,
    )
    great_older = [sid for sid, _ in older_candidates if strategies[sid].get("verdict") == VERDICT_GREAT]
    good_older = [sid for sid, _ in older_candidates if strategies[sid].get("verdict") == VERDICT_GOOD]
    selected_id = older_candidates[0][0] if older_candidates else None
    recommended_id: str | None = None
    if not is_research:
        if great_older:
            recommended_id = great_older[0]
            selected_id = recommended_id
        elif good_older:
            recommended_id = good_older[0]
            selected_id = recommended_id

    if is_research:
        summary = "Research-equity run (cannot unlock the bot)."
        top_verdict = strategies[selected_id].get("verdict", VERDICT_FAILED) if selected_id is not None else VERDICT_FAILED
        top_status = top_verdict
        top_passed = False
        top_reasons = ["Research-equity backtests are for study only and never unlock the bot."]
    elif recommended_id is not None:
        rec_v = strategies[recommended_id]["verdict"]
        summary = (
            f"Recommended (GREAT): {STRATEGY_NAME_BY_ID[recommended_id]}"
            if rec_v == VERDICT_GREAT
            else f"Demo trial (GOOD): {STRATEGY_NAME_BY_ID[recommended_id]} — edge is thin and may be luck."
        )
        top_verdict = rec_v
        top_status = rec_v
        top_passed = True
        top_reasons = list(strategies[recommended_id].get("reasons", []))
    elif all(s.get("older") is None for s in strategies.values()):
        summary = "Not enough data to judge — nothing was tested."
        top_verdict = VERDICT_FAILED
        top_status = VERDICT_FAILED
        top_passed = False
        top_reasons = ["Not enough data to judge: required MT5 history was unavailable."]
    else:
        summary = "No recommended strategy. Do not run the bot on this market."
        top_verdict = VERDICT_FAILED
        top_status = VERDICT_FAILED
        top_passed = False
        top_reasons = (
            [f"Best on older 70% ({STRATEGY_NAME_BY_ID[selected_id]}) is FAILED."] + list(strategies[selected_id]["reasons"])
            if selected_id is not None
            else ["No strategy was profitable on the older 70% segment."]
        )

    if progress_cb:
        progress_cb(100.0, "Complete")
    chosen_ref = strategies.get(selected_id or STRATEGY_TREND_BREAKOUT, res_a)
    return {
        "symbol": symbol,
        "status": top_status,
        "verdict": top_verdict,
        "passed": top_passed,
        "notEnoughData": all(bool(s.get("notEnoughData")) for s in strategies.values()),
        "isResearch": bool(is_research),
        "researchEquity": round(initial_equity, 2) if is_research else None,
        "reasons": top_reasons,
        "selectedFromOlderId": selected_id,
        "recommendedStrategyId": recommended_id,
        "summary": summary,
        "strategies": strategies,
        # Mirror chosen strategy's segments at top level for compact card display.
        "older": chosen_ref.get("older"),
        "newer": chosen_ref.get("newer"),
        "equity": round(initial_equity, 2),
        "h1Bars": len(h1_sorted),
        "h4Bars": len(h4_bars),
        "m15Bars": len(m15_sorted),
        "testedAt": tested_at,
        "expiresAt": expires_at,
        "configHash": chosen_ref.get("configHash", ""),
        "note": "Historical high-impact news timestamps are unavailable from MT5; news filter is not applied in backtests.",
    }


def _diagnose_history_issue(
    *,
    timeframe: str,
    bar_count: int,
    min_required: int,
    span_days: int,
    terminal_connected: bool,
    max_bars: int | None,
    last_error: Any = None,
    read_failed: bool = False,
) -> tuple[str | None, str | None]:
    """Return (issue, fix) when history is missing or shorter than ~3 years. Never modifies MT5."""
    if not terminal_connected:
        return (
            "MT5 terminal is disconnected.",
            "Open MetaTrader 5, check your internet connection, and sign in to your Exness account.",
        )
    if bar_count == 0 and (read_failed or last_error is not None):
        err_text = f" (MT5 last_error: {last_error})" if last_error is not None else ""
        return (
            f"{timeframe} data could not be read from MT5{err_text}.",
            "Keep MetaTrader 5 open and signed in, make sure the symbol is visible in Market Watch, and retry the backtest.",
        )
    if max_bars is not None and max_bars > 0:
        target = RECOMMENDED_MAX_BARS if timeframe == "M15" else max(min_required, 30000 if timeframe == "H1" else 8000)
        if max_bars < target and (bar_count < min_required or span_days < BACKTEST_MIN_SPAN_DAYS):
            return (
                f"MT5 'Max bars in chart' is too low ({max_bars:,}; recommend {target:,}+ for 3 years of {timeframe}).",
                "In MT5, open Tools → Options → Charts, set 'Max bars in chart' to Unlimited (or at least 100,000), then restart MT5.",
            )
    if bar_count < min_required:
        return (
            f"Broker history too short for {timeframe} ({bar_count:,} bars; need at least {min_required:,}).",
            "Wait a few minutes for MT5 to finish syncing history, or test another market with deeper broker history.",
        )
    if span_days < BACKTEST_MIN_SPAN_DAYS:
        return (
            f"Broker history spans {span_days} days on {timeframe} (less than 3 years).",
            "Results use only the available broker history without filling gaps. Test a symbol with 3+ years of history if needed.",
        )
    return None, None


def _build_timeframe_coverage(
    *,
    timeframe: str,
    bars: list[dict[str, Any]],
    min_required: int,
    terminal_connected: bool,
    max_bars: int | None,
    last_error: Any = None,
    read_failed: bool = False,
) -> dict[str, Any]:
    count = len(bars)
    if count > 0:
        times = [int(b["time"]) for b in bars]
        first_ts = min(times)
        last_ts = max(times)
        first_date = datetime.fromtimestamp(first_ts, tz=timezone.utc).strftime("%Y-%m-%d")
        last_date = datetime.fromtimestamp(last_ts, tz=timezone.utc).strftime("%Y-%m-%d")
        span_days = max(0, (last_ts - first_ts) // 86400)
    else:
        first_date = None
        last_date = None
        span_days = 0
    issue, fix = _diagnose_history_issue(
        timeframe=timeframe,
        bar_count=count,
        min_required=min_required,
        span_days=span_days,
        terminal_connected=terminal_connected,
        max_bars=max_bars,
        last_error=last_error,
        read_failed=read_failed,
    )
    return {
        "timeframe": timeframe,
        "barCount": count,
        "minRequired": min_required,
        "firstDate": first_date,
        "lastDate": last_date,
        "spanDays": span_days,
        "sufficient": count >= min_required,
        "issue": issue,
        "fix": fix,
        "lastError": str(last_error) if last_error is not None else None,
    }


def _fetch_timeframe_history(
    mt5,
    terminal_lock: Lock,
    *,
    symbol: str,
    timeframe: int,
    start_dt: datetime,
    end_dt: datetime,
    chunk_days: int,
    default_spread: int,
    include_spread: bool,
    cancel_event: threading.Event,
    deadline: float,
    login: str | None = None,
    server: str | None = None,
    retry_wait: float = HISTORY_RETRY_WAIT_SECONDS,
    max_retries: int = HISTORY_CHUNK_MAX_RETRIES,
    progress_cb: Callable[[float], None] | None = None,
    return_meta: bool = False,
):
    """Fetch history in newest-first chunks with retries.

    When login and server are provided, each chunk/retry initializes MT5, verifies
    the same account and server, fetches, and shuts down inside terminal_lock.
    Retry waits always happen outside terminal_lock.
    """
    bars_by_time: dict[int, dict[str, Any]] = {}
    windows: list[tuple[datetime, datetime]] = []
    cursor_end = end_dt
    while cursor_end > start_dt:
        cursor_start = max(start_dt, cursor_end - timedelta(days=chunk_days))
        windows.append((cursor_start, cursor_end))
        cursor_end = cursor_start

    last_error: Any = None
    saw_none = False
    account_error: str | None = None
    total_chunks = max(1, len(windows))
    for idx, (win_start, win_end) in enumerate(windows):
        if cancel_event.is_set() or time.monotonic() >= deadline or account_error is not None:
            break
        prev_count = -1
        best_chunk: list[dict[str, Any]] = []
        for attempt in range(max_retries):
            if cancel_event.is_set() or time.monotonic() >= deadline:
                break
            chunk_error: Any = None
            raw = None
            with terminal_lock:
                if login is not None and server is not None:
                    def read_chunk(_account):
                        info = mt5.symbol_info(symbol)
                        if info is not None and not getattr(info, "visible", True):
                            mt5.symbol_select(symbol, True)
                        data = mt5.copy_rates_range(symbol, timeframe, win_start, win_end)
                        err = mt5.last_error() if data is None and hasattr(mt5, "last_error") else None
                        return {"raw": data, "lastError": err}

                    res = verify_account(mt5, login, server, read_chunk)
                    if not isinstance(res, dict) or "raw" not in res:
                        status = res.get("status") if isinstance(res, dict) else "account_unverified"
                        msg = res.get("message") if isinstance(res, dict) else None
                        if status == "account_mismatch":
                            account_error = "MT5 account or server changed during history download. Backtest stopped."
                        else:
                            account_error = msg or f"MT5 verification failed during history download ({status})."
                        break
                    raw = res["raw"]
                    chunk_error = res["lastError"]
                else:
                    raw = mt5.copy_rates_range(symbol, timeframe, win_start, win_end)
                    if raw is None and hasattr(mt5, "last_error"):
                        chunk_error = mt5.last_error()

            if raw is None:
                saw_none = True
                if chunk_error is not None:
                    last_error = chunk_error
            chunk_len = 0 if raw is None else len(raw)
            if chunk_len > len(best_chunk):
                if include_spread:
                    best_chunk = [
                        {
                            "time": int(b["time"]),
                            "open": float(b["open"]),
                            "high": float(b["high"]),
                            "low": float(b["low"]),
                            "close": float(b["close"]),
                            "spread": int(b["spread"]) if int(b["spread"]) > 0 else default_spread,
                        }
                        for b in raw
                    ]
                else:
                    best_chunk = [
                        {
                            "time": int(b["time"]),
                            "open": float(b["open"]),
                            "high": float(b["high"]),
                            "low": float(b["low"]),
                            "close": float(b["close"]),
                        }
                        for b in raw
                    ]
            # Stop retrying this chunk once MT5 returns bars and count stops increasing.
            if chunk_len > 0 and chunk_len == prev_count:
                break
            prev_count = chunk_len
            if attempt + 1 < max_retries and time.monotonic() < deadline:
                cancel_event.wait(retry_wait)

        for bar in best_chunk:
            bars_by_time[bar["time"]] = bar
        if progress_cb is not None:
            progress_cb((idx + 1) / total_chunks)

    bars = [bars_by_time[t] for t in sorted(bars_by_time)]
    if return_meta:
        return bars, {"readFailed": saw_none, "lastError": last_error, "accountError": account_error}
    return bars


class _BacktestManager:
    """Runs background read-only backtests (single or all-markets queue) with pause, cancel, and resume."""

    def __init__(
        self,
        mt5,
        *,
        terminal_lock: Lock,
        store_path: Path,
        store_lock: Lock,
        now_fn: Callable[[], float],
        queue_path: Path | None = None,
        history_retry_wait: float = HISTORY_RETRY_WAIT_SECONDS,
        history_time_limit: float = HISTORY_FETCH_TIME_LIMIT_SECONDS,
        history_max_retries: int = HISTORY_CHUNK_MAX_RETRIES,
    ):
        self._mt5 = mt5
        self._terminal_lock = terminal_lock
        self._store_path = store_path
        self._store_lock = store_lock
        self._queue_path = queue_path if queue_path is not None else store_path.with_name("backtest-queue.json")
        self._now_fn = now_fn
        self._history_retry_wait = history_retry_wait
        self._history_time_limit = history_time_limit
        self._history_max_retries = history_max_retries
        self._lock = Lock()
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()
        self._pause_requested = threading.Event()
        self._job: dict[str, Any] = {"status": "idle", "progress": 0.0, "stage": "", "symbol": None}
        self._queue: dict[str, Any] = self._load_queue()

    def _load_queue(self) -> dict[str, Any]:
        default_q: dict[str, Any] = {
            "status": "idle", "accountKey": None, "total": 0, "completed": [],
            "pending": [], "errors": {}, "researchEquity": None, "updatedAt": 0,
        }
        if not self._queue_path.exists():
            return default_q
        try:
            data = json.loads(self._queue_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("pending"), list):
                # Never auto-resume on restart; mark running queues as paused so user can resume.
                if data.get("status") == "running":
                    data["status"] = "paused"
                return {**default_q, **data}
        except (OSError, json.JSONDecodeError):
            pass
        return default_q

    def _save_queue(self) -> None:
        self._queue["updatedAt"] = int(self._now_fn())
        try:
            _atomic_write_json(self._queue_path, self._queue)
        except OSError:
            pass

    def _normalize_research_equity(self, value: Any) -> float | None:
        if value is None or isinstance(value, bool):
            return None
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
        return num if math.isfinite(num) and num > 0 else None

    def start(self, login: str, server: str, symbol: str, *, research_equity: float | None = None) -> dict[str, Any]:
        eq_override = self._normalize_research_equity(research_equity)
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return {
                    "status": "already_running",
                    "symbol": self._job.get("symbol"),
                    "message": f"Backtest for {self._job.get('symbol')} is already running.",
                    "job": self._public_job(),
                }
            self._cancel = threading.Event()
            self._pause_requested = threading.Event()
            cancel_event = self._cancel
            job_id = secrets.token_hex(6)
            started_at = int(self._now_fn())
            self._job = {
                "jobId": job_id,
                "symbol": symbol,
                "accountKey": _account_key(server, login),
                "status": "running",
                "progress": 2.0,
                "stage": "Loading up to 5 years of MT5 history",
                "startedAt": started_at,
                "finishedAt": None,
                "error": None,
                "result": None,
                "isResearch": eq_override is not None,
                "researchEquity": eq_override,
            }
            thread = threading.Thread(
                target=self._run,
                args=(login, server, symbol, cancel_event, job_id, eq_override),
                name=f"traider-backtest-{symbol}",
                daemon=True,
            )
            self._thread = thread
            thread.start()
            return {"status": "started", "jobId": job_id, "symbol": symbol, "job": self._public_job()}

    def start_all(self, login: str, server: str, symbols: list[str], *, research_equity: float | None = None) -> dict[str, Any]:
        clean = list(dict.fromkeys(s.strip() for s in symbols if isinstance(s, str) and s.strip()))
        if not clean:
            return {"status": "no_symbols", "message": "No MT5 symbols were returned to backtest."}
        eq_override = self._normalize_research_equity(research_equity)
        key = _account_key(server, login)
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return {"status": "already_running", "symbol": self._job.get("symbol"), "message": "A backtest is already running."}
            self._queue = {
                "status": "running",
                "accountKey": key,
                "total": len(clean),
                "completed": [],
                "pending": clean,
                "errors": {},
                "researchEquity": eq_override,
                "updatedAt": int(self._now_fn()),
            }
            self._save_queue()
            self._cancel = threading.Event()
            self._pause_requested = threading.Event()
            cancel_event = self._cancel
            pause_event = self._pause_requested
            thread = threading.Thread(
                target=self._run_queue,
                args=(login, server, cancel_event, pause_event),
                name="traider-backtest-queue",
                daemon=True,
            )
            self._thread = thread
            thread.start()
            return {"status": "started", "total": len(clean), "queue": self._public_queue()}

    def pause(self) -> dict[str, Any]:
        with self._lock:
            if self._queue.get("status") != "running":
                return {"status": self._queue.get("status", "idle"), "message": "No active queue to pause."}
            self._pause_requested.set()
            self._queue["status"] = "paused"
            self._save_queue()
            return {"status": "paused", "queue": self._public_queue()}

    def resume(self, login: str, server: str) -> dict[str, Any]:
        key = _account_key(server, login)
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return {"status": "already_running", "message": "A backtest is already running."}
            if not self._queue.get("pending"):
                return {"status": "idle", "message": "No paused queue items left to resume."}
            if self._queue.get("accountKey") not in (None, key):
                return {"status": "account_mismatch", "message": "Saved queue belongs to a different MT5 account."}
            self._queue["accountKey"] = key
            self._queue["status"] = "running"
            self._save_queue()
            self._cancel = threading.Event()
            self._pause_requested = threading.Event()
            cancel_event = self._cancel
            pause_event = self._pause_requested
            thread = threading.Thread(
                target=self._run_queue,
                args=(login, server, cancel_event, pause_event),
                name="traider-backtest-queue",
                daemon=True,
            )
            self._thread = thread
            thread.start()
            return {"status": "resumed", "queue": self._public_queue()}

    def cancel(self) -> dict[str, Any]:
        with self._lock:
            has_queue = bool(self._queue.get("pending")) or self._queue.get("status") in ("running", "paused")
            if self._thread is None or not self._thread.is_alive():
                if has_queue:
                    self._queue.update({"status": "canceled", "pending": []})
                    self._save_queue()
                    return {"status": "canceled", "message": "Backtest queue canceled."}
                return {"status": "idle", "message": "No backtest is currently running."}
            self._cancel.set()
            self._pause_requested.clear()
            self._job["stage"] = "Canceling…"
            if has_queue:
                self._queue.update({"status": "canceled", "pending": []})
                self._save_queue()
            return {"status": "canceling", "symbol": self._job.get("symbol")}

    def _public_job(self) -> dict[str, Any]:
        return {k: v for k, v in self._job.items() if k != "accountKey"}

    def _public_queue(self) -> dict[str, Any]:
        q = self._queue
        return {
            "status": q.get("status", "idle"),
            "total": int(q.get("total", 0)),
            "completedCount": len(q.get("completed", [])),
            "pendingCount": len(q.get("pending", [])),
            "errorCount": len(q.get("errors", {})),
            "errors": dict(q.get("errors", {})),
            "researchEquity": q.get("researchEquity"),
            "updatedAt": q.get("updatedAt", 0),
        }

    def _run_queue(self, login: str, server: str, cancel_event: threading.Event, pause_event: threading.Event) -> None:
        while not cancel_event.is_set() and not pause_event.is_set():
            with self._lock:
                pending = self._queue.get("pending", [])
                if not pending:
                    self._queue["status"] = "completed"
                    self._save_queue()
                    return
                sym = pending[0]
                eq_override = self._queue.get("researchEquity")
                job_id = secrets.token_hex(6)
                self._job = {
                    "jobId": job_id,
                    "symbol": sym,
                    "accountKey": _account_key(server, login),
                    "status": "running",
                    "progress": 2.0,
                    "stage": f"Queue: {sym}",
                    "startedAt": int(self._now_fn()),
                    "finishedAt": None,
                    "error": None,
                    "result": None,
                    "isResearch": eq_override is not None,
                    "researchEquity": eq_override,
                }

            self._run(login, server, sym, cancel_event, job_id, eq_override)

            with self._lock:
                if cancel_event.is_set():
                    self._queue["status"] = "canceled"
                    self._queue["pending"] = []
                    self._save_queue()
                    return
                if self._queue.get("pending") and self._queue["pending"][0] == sym:
                    self._queue["pending"].pop(0)
                if self._job.get("status") == "completed":
                    if sym not in self._queue["completed"]:
                        self._queue["completed"].append(sym)
                elif self._job.get("status") == "failed":
                    # Record symbol error and keep moving through the queue.
                    self._queue["errors"][sym] = str(self._job.get("error") or "Failed")
                if pause_event.is_set():
                    self._queue["status"] = "paused"
                    self._save_queue()
                    return
                self._save_queue()

    def snapshot(self, account_key: str) -> dict[str, Any]:
        now = self._now_fn()
        with self._lock:
            job = self._public_job() if self._job.get("accountKey") in (None, account_key) else {
                "status": "idle", "progress": 0.0, "stage": "", "symbol": None,
            }
            queue = self._public_queue() if self._queue.get("accountKey") in (None, account_key) else {
                "status": "idle", "total": 0, "completedCount": 0, "pendingCount": 0, "errorCount": 0, "errors": {}, "researchEquity": None, "updatedAt": 0,
            }
        with self._store_lock:
            store = load_backtest_store(self._store_path)

        def _annotate(raw_map: Any, *, research: bool) -> dict[str, Any]:
            out: dict[str, Any] = {}
            if not isinstance(raw_map, dict):
                return out
            for sym, entry in raw_map.items():
                if not isinstance(entry, dict):
                    continue
                item = dict(entry)
                item["isResearch"] = bool(research or entry.get("isResearch"))
                if isinstance(entry.get("strategies"), dict):
                    rechecked_strats = {
                        sid: _recheck_strategy_entry({**s, "isResearch": item["isResearch"]}, now=now)
                        for sid, s in entry["strategies"].items()
                        if isinstance(s, dict)
                    }
                    item["strategies"] = rechecked_strats
                    great_ids = [sid for sid, s in rechecked_strats.items() if s["verdict"] == VERDICT_GREAT]
                    good_ids = [sid for sid, s in rechecked_strats.items() if s["verdict"] == VERDICT_GOOD]
                    if great_ids:
                        top_v = VERDICT_GREAT
                        rec_id = None if item["isResearch"] else great_ids[0]
                    elif good_ids:
                        top_v = VERDICT_GOOD
                        rec_id = None if item["isResearch"] else good_ids[0]
                    else:
                        top_v = VERDICT_FAILED
                        rec_id = None
                    item["verdict"] = top_v
                    item["status"] = top_v
                    item["passed"] = top_v in (VERDICT_GREAT, VERDICT_GOOD)
                    item["notEnoughData"] = all(bool(s.get("notEnoughData")) for s in rechecked_strats.values())
                    item["recommendedStrategyId"] = rec_id
                    tested_at = _safe_float(entry.get("testedAt"), 0.0)
                    expires_at = _safe_float(entry.get("expiresAt"), tested_at + BACKTEST_PASS_TTL_SECONDS)
                    item["expired"] = now > expires_at
                    item["validPass"] = bool(item["passed"] and not item["expired"] and not item["isResearch"])
                else:
                    item = _recheck_strategy_entry(item, now=now)
                out[sym] = item
            return out

        results = _annotate(store.get("accounts", {}).get(account_key, {}), research=False)
        research_results = _annotate(store.get("researchAccounts", {}).get(account_key, {}), research=True)
        tested_strategies = sum(
            len(r["strategies"]) if isinstance(r.get("strategies"), dict) else 1
            for r in results.values()
        )
        great_count = sum(
            sum(1 for s in r["strategies"].values() if isinstance(s, dict) and s.get("verdict") == VERDICT_GREAT)
            if isinstance(r.get("strategies"), dict)
            else (1 if r.get("verdict") == VERDICT_GREAT else 0)
            for r in results.values()
        )
        good_count = sum(
            sum(1 for s in r["strategies"].values() if isinstance(s, dict) and s.get("verdict") == VERDICT_GOOD)
            if isinstance(r.get("strategies"), dict)
            else (1 if r.get("verdict") == VERDICT_GOOD else 0)
            for r in results.values()
        )
        return {
            "job": job,
            "queue": queue,
            "results": results,
            "researchResults": research_results,
            "summary": {
                "marketsTested": len(results),
                "strategiesTested": tested_strategies,
                "greatStrategies": great_count,
                "goodStrategies": good_count,
                "warning": "Testing many markets and strategies increases the chance that some look good purely by luck.",
            },
            "strategyLibrary": list(STRATEGY_LIBRARY),
        }

    def _update_progress(self, job_id: str, progress: float, stage: str) -> None:
        with self._lock:
            if self._job.get("jobId") == job_id and self._job.get("status") == "running":
                self._job["progress"] = round(max(0.0, min(100.0, progress)), 1)
                self._job["stage"] = stage

    def _run(self, login: str, server: str, symbol: str, cancel_event: threading.Event, job_id: str, research_equity: float | None = None) -> None:
        key = _account_key(server, login)
        try:
            # Brief lock: verify account, select symbol in Market Watch, and read terminal info.
            with self._terminal_lock:
                def prepare(account):
                    term = self._mt5.terminal_info()
                    term_connected = True if term is None else bool(getattr(term, "connected", True))
                    raw_max_bars = getattr(term, "maxbars", None) if term is not None else None
                    max_bars = int(raw_max_bars) if isinstance(raw_max_bars, (int, float)) and not isinstance(raw_max_bars, bool) else None
                    if not term_connected:
                        return {
                            "error": "MT5 terminal is disconnected. Open MetaTrader 5, check your internet connection, and sign in to your Exness account.",
                        }
                    info = self._mt5.symbol_info(symbol)
                    if info is None:
                        return {
                            "error": f"Symbol {symbol} is unavailable in MT5. Add it in Market Watch and confirm your broker offers it.",
                        }
                    if not self._mt5.symbol_select(symbol, True):
                        return {
                            "error": f"Could not select {symbol} in MT5 Market Watch. Check your MT5 connection and symbol visibility.",
                        }
                    equity = _safe_float(getattr(account, "equity", 0.0), 0.0)
                    default_spread = int(getattr(info, "spread", 0) or 0)
                    info_snap = argparse.Namespace(
                        point=_safe_float(getattr(info, "point", 0.0)),
                        trade_tick_value=_safe_float(getattr(info, "trade_tick_value", 0.0)),
                        trade_tick_size=_safe_float(getattr(info, "trade_tick_size", 0.0)),
                        trade_contract_size=_safe_float(getattr(info, "trade_contract_size", 0.0)),
                        volume_min=_safe_float(getattr(info, "volume_min", 0.01), 0.01),
                        volume_max=_safe_float(getattr(info, "volume_max", MAX_LOT_SIZE), MAX_LOT_SIZE),
                        volume_step=_safe_float(getattr(info, "volume_step", 0.01), 0.01),
                        swap_long=_safe_float(getattr(info, "swap_long", 0.0), 0.0),
                        swap_short=_safe_float(getattr(info, "swap_short", 0.0), 0.0),
                        swap_mode=int(getattr(info, "swap_mode", 0) or 0),
                    )
                    return {
                        "info": info_snap,
                        "equity": equity,
                        "defaultSpread": default_spread,
                        "terminalConnected": term_connected,
                        "maxBars": max_bars,
                    }

                meta = verify_account(self._mt5, login, server, prepare)

            if cancel_event.is_set():
                with self._lock:
                    if self._job.get("jobId") == job_id:
                        self._job.update({"status": "canceled", "stage": "Canceled", "finishedAt": int(self._now_fn())})
                return

            if not isinstance(meta, dict) or "info" not in meta:
                err_msg = meta.get("error") or meta.get("message") or meta.get("status") or "Failed to read MT5 symbol."
                with self._lock:
                    if self._job.get("jobId") == job_id:
                        self._job.update({"status": "failed", "error": str(err_msg), "stage": "Failed", "finishedAt": int(self._now_fn())})
                return

            # Chunked download outside terminal_lock between retries so live quotes never freeze.
            end_dt = datetime.fromtimestamp(self._now_fn(), tz=timezone.utc)
            base_start = end_dt - timedelta(days=int(BACKTEST_YEARS * 365.25))
            deadline = time.monotonic() + self._history_time_limit
            default_spread = meta["defaultSpread"]
            common_fetch = dict(
                symbol=symbol,
                end_dt=end_dt,
                default_spread=default_spread,
                cancel_event=cancel_event,
                deadline=deadline,
                login=login,
                server=server,
                retry_wait=self._history_retry_wait,
                max_retries=self._history_max_retries,
                return_meta=True,
            )

            self._update_progress(job_id, 4.0, "Downloading H4 history")
            h4_bars, h4_meta = _fetch_timeframe_history(
                self._mt5, self._terminal_lock,
                timeframe=getattr(self._mt5, "TIMEFRAME_H4", 16388),
                start_dt=base_start - timedelta(days=BACKTEST_H4_WARMUP_DAYS),
                chunk_days=365, include_spread=False,
                progress_cb=lambda f: self._update_progress(job_id, 4.0 + f * 10.0, "Downloading H4 history"),
                **common_fetch,
            )
            if h4_meta["accountError"]:
                with self._lock:
                    if self._job.get("jobId") == job_id:
                        self._job.update({"status": "failed", "error": h4_meta["accountError"], "stage": "Failed", "finishedAt": int(self._now_fn())})
                return

            self._update_progress(job_id, 14.0, "Downloading H1 history")
            h1_bars, h1_meta = _fetch_timeframe_history(
                self._mt5, self._terminal_lock,
                timeframe=getattr(self._mt5, "TIMEFRAME_H1", 16385),
                start_dt=base_start - timedelta(days=BACKTEST_H1_WARMUP_DAYS),
                chunk_days=180, include_spread=True,
                progress_cb=lambda f: self._update_progress(job_id, 14.0 + f * 14.0, "Downloading H1 history"),
                **common_fetch,
            )
            if h1_meta["accountError"]:
                with self._lock:
                    if self._job.get("jobId") == job_id:
                        self._job.update({"status": "failed", "error": h1_meta["accountError"], "stage": "Failed", "finishedAt": int(self._now_fn())})
                return

            self._update_progress(job_id, 28.0, "Downloading M15 history")
            m15_bars, m15_meta = _fetch_timeframe_history(
                self._mt5, self._terminal_lock,
                timeframe=getattr(self._mt5, "TIMEFRAME_M15", 15),
                start_dt=base_start - timedelta(days=BACKTEST_M15_WARMUP_DAYS),
                chunk_days=90, include_spread=True,
                progress_cb=lambda f: self._update_progress(job_id, 28.0 + f * 17.0, "Downloading M15 history"),
                **common_fetch,
            )
            if m15_meta["accountError"]:
                with self._lock:
                    if self._job.get("jobId") == job_id:
                        self._job.update({"status": "failed", "error": m15_meta["accountError"], "stage": "Failed", "finishedAt": int(self._now_fn())})
                return

            if cancel_event.is_set():
                with self._lock:
                    if self._job.get("jobId") == job_id:
                        self._job.update({"status": "canceled", "stage": "Canceled", "finishedAt": int(self._now_fn())})
                return

            coverage = {
                "M15": _build_timeframe_coverage(
                    timeframe="M15", bars=m15_bars, min_required=BACKTEST_MIN_M15_BARS,
                    terminal_connected=meta["terminalConnected"], max_bars=meta["maxBars"],
                    last_error=m15_meta["lastError"], read_failed=m15_meta["readFailed"],
                ),
                "H1": _build_timeframe_coverage(
                    timeframe="H1", bars=h1_bars, min_required=BACKTEST_MIN_H1_BARS,
                    terminal_connected=meta["terminalConnected"], max_bars=meta["maxBars"],
                    last_error=h1_meta["lastError"], read_failed=h1_meta["readFailed"],
                ),
                "H4": _build_timeframe_coverage(
                    timeframe="H4", bars=h4_bars, min_required=H4_EMA_SLOW + 10,
                    terminal_connected=meta["terminalConnected"], max_bars=meta["maxBars"],
                    last_error=h4_meta["lastError"], read_failed=h4_meta["readFailed"],
                ),
            }
            if not h1_bars and not h4_bars and not m15_bars:
                last_errs = [
                    f"{tf}: {cov['lastError']}"
                    for tf, cov in coverage.items()
                    if cov.get("lastError")
                ]
                detail = f" ({'; '.join(last_errs)})" if last_errs else ""
                with self._lock:
                    if self._job.get("jobId") == job_id:
                        self._job.update({
                            "status": "failed",
                            "error": f"MT5 history data could not be read for {symbol}{detail}. Nothing was tested.",
                            "stage": "Failed",
                            "finishedAt": int(self._now_fn()),
                        })
                return
            fetched = {
                "info": meta["info"],
                "equity": meta["equity"],
                "h1": h1_bars,
                "h4": h4_bars,
                "m15": m15_bars,
                "coverage": coverage,
                "maxBars": meta["maxBars"],
            }

            result = run_all_strategies_backtest(
                symbol=symbol,
                h1_bars=fetched["h1"],
                h4_bars=fetched["h4"],
                m15_bars=fetched["m15"],
                info=fetched["info"],
                initial_equity=research_equity if research_equity is not None else fetched["equity"],
                is_research=research_equity is not None,
                now=self._now_fn(),
                cancel_event=cancel_event,
                progress_cb=lambda pct, stage: self._update_progress(job_id, 45.0 + pct * 0.55, stage),
            )
            if result is None or cancel_event.is_set():
                with self._lock:
                    if self._job.get("jobId") == job_id:
                        self._job.update({"status": "canceled", "stage": "Canceled", "finishedAt": int(self._now_fn())})
                return

            result["dataCoverage"] = fetched["coverage"]
            result["terminalMaxBars"] = fetched["maxBars"]
            if any(c.get("issue") for c in fetched["coverage"].values()):
                issues = [f"{tf}: {c['issue']}" for tf, c in fetched["coverage"].items() if c.get("issue")]
                result["dataIssues"] = issues

            with self._store_lock:
                store = load_backtest_store(self._store_path)
                bucket = "researchAccounts" if research_equity is not None else "accounts"
                store.setdefault(bucket, {}).setdefault(key, {})[symbol] = result
                save_backtest_store(self._store_path, store)

            with self._lock:
                if self._job.get("jobId") == job_id:
                    self._job.update({
                        "status": "completed",
                        "progress": 100.0,
                        "stage": result["status"],
                        "result": result,
                        "finishedAt": int(self._now_fn()),
                    })
        except Exception as exc:
            with self._lock:
                if self._job.get("jobId") == job_id:
                    self._job.update({
                        "status": "failed",
                        "error": str(exc),
                        "stage": "Failed",
                        "finishedAt": int(self._now_fn()),
                    })


def evaluate_market_recommendations(
    mt5,
    account,
    *,
    now: float,
    active_symbol: str = DEFAULT_DEMO_SYMBOL,
    symbols: list[str] | tuple[str, ...] | None = None,
    account_key: str = "",
    backtest_store: dict[str, Any] | None = None,
    news_provider: Callable[[float], dict[str, Any]] | None = None,
    news_path: Path | None = None,
) -> dict[str, Any]:
    """Read-only scanner across selected MT5 symbols (up to 20) ranked by lowest spread % of stop."""
    equity = _safe_float(getattr(account, "equity", 0.0), 0.0)
    max_risk_money = equity * MAX_RISK_PER_TRADE_PCT
    markets: list[dict[str, Any]] = []
    skipped_unoffered: list[str] = []

    raw_symbols = list(symbols) if symbols is not None else list(RECOMMENDATION_SYMBOLS)
    scan_symbols = list(dict.fromkeys(s.strip() for s in raw_symbols if isinstance(s, str) and s.strip()))[:MAX_RECOMMENDATION_SYMBOLS]

    for sym in scan_symbols:
        info = _get_symbol_for_trading(mt5, sym)
        if info is None:
            skipped_unoffered.append(sym)
            continue

        reasons: list[str] = []
        trade_mode = getattr(info, "trade_mode", 4)
        # MetaQuotes SYMBOL_TRADE_MODE_DISABLED == 0
        market_open = trade_mode != 0
        if not market_open:
            reasons.append("Market trading is disabled/closed.")

        tick = mt5.symbol_info_tick(sym)
        quote_ok = (
            tick is not None
            and math.isfinite(_safe_float(getattr(tick, "bid", math.nan), math.nan))
            and math.isfinite(_safe_float(getattr(tick, "ask", math.nan), math.nan))
            and 0 < float(tick.bid) <= float(tick.ask)
        )
        tick_time = getattr(tick, "time", None) if tick is not None else None
        if quote_ok and isinstance(tick_time, (int, float)) and not isinstance(tick_time, bool) and tick_time > 0:
            if (now - float(tick_time)) > 300.0:
                quote_ok = False
                reasons.append("Quote is stale (>5 min old).")
        elif not quote_ok:
            reasons.append("No valid live bid/ask quote.")

        h1_rates = mt5.copy_rates_from_pos(sym, getattr(mt5, "TIMEFRAME_H1", 16385), 1, MIN_H1_CANDLES)
        h4_rates = mt5.copy_rates_from_pos(sym, getattr(mt5, "TIMEFRAME_H4", 16388), 1, MIN_H4_CANDLES)
        h1_fresh = False
        h4_fresh = False
        if h1_rates is not None and len(h1_rates) >= ATR_PERIOD + 2:
            last_h1_time = max(int(b["time"]) for b in h1_rates)
            h1_fresh = (now - (last_h1_time + H1_SECONDS)) <= MAX_CANDLE_STALE_SECONDS
            if not h1_fresh:
                reasons.append("H1 candles are stale.")
        else:
            reasons.append("Insufficient H1 candles.")

        if h4_rates is not None and len(h4_rates) >= MIN_H4_CANDLES:
            last_h4_time = max(int(b["time"]) for b in h4_rates)
            h4_fresh = (now - (last_h4_time + H4_SECONDS)) <= (2 * H4_SECONDS)
            if not h4_fresh:
                reasons.append("H4 candles are stale.")
        else:
            reasons.append("Insufficient H4 candles.")

        point = _safe_float(getattr(info, "point", 0.0))
        stops_level = max(int(getattr(info, "trade_stops_level", 0) or 0), int(getattr(info, "trade_freeze_level", 0) or 0))
        min_stop_dist = stops_level * point
        atr = _compute_atr(h1_rates, ATR_PERIOD)
        spread_price = (float(tick.ask) - float(tick.bid)) if quote_ok else 0.0
        spread_points = (spread_price / point) if (quote_ok and point > 0) else 0.0

        sl_dist = max(atr * ATR_SL_MULTIPLIER, min_stop_dist) if (atr is not None and atr > 0) else 0.0
        spread_ok = False
        spread_pct_of_stop: float | None = None
        if quote_ok:
            spread_ok, spread_points, spread_pct_of_stop, spread_reason = _check_spread_allowed(
                sym, spread_price, point, sl_dist,
            )
            if not spread_ok and spread_reason:
                reasons.append(spread_reason)

        volume_min = _safe_float(getattr(info, "volume_min", 0.01), 0.01)
        tick_value = _safe_float(getattr(info, "trade_tick_value", 0.0))
        tick_size = _safe_float(getattr(info, "trade_tick_size", point))
        min_lot_risk: float | None = None
        within_risk = False
        if sl_dist > 0 and point > 0 and tick_value > 0 and tick_size > 0 and equity > 0:
            value_per_price_unit = tick_value / tick_size
            adverse_cost_price = (spread_points + SLIPPAGE_POINTS) * point
            loss_per_lot = (sl_dist + adverse_cost_price) * value_per_price_unit + COMMISSION_PER_LOT
            min_lot_risk = loss_per_lot * volume_min
            within_risk = min_lot_risk <= max_risk_money
            if not within_risk:
                reasons.append(f"Min lot ({volume_min:.2f}) risks {min_lot_risk:.2f} (>1% equity {max_risk_money:.2f}).")
        else:
            reasons.append("Missing contract/tick values or equity for risk check.")

        currencies = _symbol_currencies(sym)
        news_ok, news_msg = _check_news_window(
            now, news_provider=news_provider, news_path=news_path, currencies=currencies,
        )
        if not news_ok:
            reasons.append(news_msg)

        qualifies = (
            market_open
            and quote_ok
            and h1_fresh
            and h4_fresh
            and spread_ok
            and within_risk
            and news_ok
        )
        bt_ok, bt_entry, bt_reason = (
            _evaluate_saved_backtest(backtest_store, account_key, sym, info=info, now=now)
            if backtest_store is not None and account_key
            else (False, None, "No backtest has been run for this market yet.")
        )
        markets.append({
            "symbol": sym,
            "active": sym == active_symbol,
            "backtested": bt_ok,
            "backtestStatus": bt_entry.get("status") if bt_entry else "NOT_RUN",
            "backtestReason": bt_reason,
            "qualifies": qualifies,
            "open": market_open,
            "quoteFresh": quote_ok,
            "h1Fresh": h1_fresh,
            "h4Fresh": h4_fresh,
            "spreadPoints": round(spread_points, 1) if quote_ok else None,
            "spreadPctOfStop": round(spread_pct_of_stop, 2) if spread_pct_of_stop is not None else None,
            "minLot": volume_min,
            "minLotRisk": round(min_lot_risk, 2) if min_lot_risk is not None else None,
            "maxRisk": round(max_risk_money, 2),
            "withinRisk": within_risk,
            "newsAllowed": news_ok,
            "newsStatus": news_msg,
            "currencies": list(currencies),
            "reasons": reasons,
        })

    recommended = sorted(
        [m for m in markets if m["qualifies"]],
        key=lambda m: m["spreadPctOfStop"] if m["spreadPctOfStop"] is not None else math.inf,
    )
    rejected = [m for m in markets if not m["qualifies"]]
    return {
        "activeSymbol": active_symbol,
        "recommended": recommended,
        "rejected": rejected,
        "markets": recommended + rejected,
        "skippedUnoffered": skipped_unoffered,
        "summary": (
            f"Recommended: {recommended[0]['symbol']} ({recommended[0]['spreadPctOfStop']:.2f}% of stop)"
            if recommended
            else "Do not trade now"
        ),
        "equity": round(equity, 2),
        "maxRiskMoney": round(max_risk_money, 2),
        "checkedAt": int(now),
    }


def evaluate_trend_breakout_signal(
    *,
    h4_fast: float,
    h4_slow: float,
    h1_close: float,
    prev_20_high: float,
    prev_20_low: float,
    prev_10_high: float,
    prev_10_low: float,
) -> dict[str, Any]:
    """Shared pure rule function used by BOTH the live bot and backtest."""
    if any(not math.isfinite(x) for x in (h4_fast, h4_slow, h1_close, prev_20_high, prev_20_low, prev_10_high, prev_10_low)):
        return {"entry": None, "exitLong": False, "exitShort": False, "reason": "Indicators not ready."}

    exit_long = h1_close < prev_10_low
    exit_short = h1_close > prev_10_high

    entry: str | None = None
    if h4_fast > h4_slow and h1_close > prev_20_high:
        entry = "Buy"
        reason = "H4 EMA 50 > 200 and H1 close broke previous 20-candle high."
    elif h4_fast < h4_slow and h1_close < prev_20_low:
        entry = "Sell"
        reason = "H4 EMA 50 < 200 and H1 close broke previous 20-candle low."
    else:
        trend = "bullish" if h4_fast > h4_slow else "bearish" if h4_fast < h4_slow else "flat"
        reason = f"No H1 20-candle breakout (H4 trend {trend})."

    return {
        "entry": entry,
        "exitLong": exit_long,
        "exitShort": exit_short,
        "reason": reason,
    }


def evaluate_h4_h1_trend_breakout(h4_rates, h1_rates) -> dict[str, Any]:
    """Evaluate closed H4 EMA 50/200 trend + closed H1 20-bar entry / 10-bar exit (no ADX)."""
    if h4_rates is None or len(h4_rates) < MIN_H4_CANDLES:
        return {"entry": None, "exitLong": False, "exitShort": False, "reason": f"Insufficient closed H4 candles (need {MIN_H4_CANDLES})."}
    if h1_rates is None or len(h1_rates) < MIN_H1_CANDLES:
        return {"entry": None, "exitLong": False, "exitShort": False, "reason": f"Insufficient closed H1 candles (need {MIN_H1_CANDLES})."}

    h4_bars = sorted(h4_rates, key=lambda bar: int(bar["time"]))
    h1_bars = sorted(h1_rates, key=lambda bar: int(bar["time"]))

    h4_closes = [_safe_float(bar["close"], math.nan) for bar in h4_bars]
    h1_closes = [_safe_float(bar["close"], math.nan) for bar in h1_bars]
    if any(not math.isfinite(c) or c <= 0 for c in h4_closes) or any(not math.isfinite(c) or c <= 0 for c in h1_closes):
        return {"entry": None, "exitLong": False, "exitShort": False, "reason": "Invalid H4/H1 candle prices."}

    fast_series = _compute_ema_series(h4_closes, H4_EMA_FAST)
    slow_series = _compute_ema_series(h4_closes, H4_EMA_SLOW)
    if not fast_series or not slow_series:
        return {"entry": None, "exitLong": False, "exitShort": False, "reason": "H4 EMAs not ready."}

    latest_h1_close = float(h1_bars[-1]["close"])
    prev_20_high = max(float(b["high"]) for b in h1_bars[-1 - H1_ENTRY_LOOKBACK : -1])
    prev_20_low = min(float(b["low"]) for b in h1_bars[-1 - H1_ENTRY_LOOKBACK : -1])
    prev_10_high = max(float(b["high"]) for b in h1_bars[-1 - H1_EXIT_LOOKBACK : -1])
    prev_10_low = min(float(b["low"]) for b in h1_bars[-1 - H1_EXIT_LOOKBACK : -1])

    return evaluate_trend_breakout_signal(
        h4_fast=fast_series[-1],
        h4_slow=slow_series[-1],
        h1_close=latest_h1_close,
        prev_20_high=prev_20_high,
        prev_20_low=prev_20_low,
        prev_10_high=prev_10_high,
        prev_10_low=prev_10_low,
    )


def _execute_demo_order(
    mt5,
    account,
    *,
    clean_login: str,
    clean_server: str,
    side: str,
    clean_req: str,
    resolved_demo_state: Path,
    demo_state_lock: Lock,
    demo_symbol: str,
    now: float,
    news_provider: Callable[[float], dict[str, Any]] | None = None,
    news_path: Path | None = None,
) -> dict[str, Any]:
    # Hard refusal for real and contest accounts with no override.
    if account.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
        return {"status": "demo_only", "message": "Orders are strictly allowed on MT5 DEMO accounts only."}

    terminal = mt5.terminal_info()
    if terminal is not None and getattr(terminal, "trade_allowed", True) is False:
        return {"status": "algo_trading_off", "message": "Algo Trading is turned off in MetaTrader 5. Enable the Algo Trading button in MT5."}

    equity = _safe_float(getattr(account, "equity", 0.0), 0.0)
    if equity <= 0:
        return {"status": "invalid_equity", "message": "MT5 did not report a positive account equity."}

    dt_now = datetime.fromtimestamp(now, tz=timezone.utc)
    if dt_now.weekday() == 4 and dt_now.hour >= WEEKEND_CLOSE_HOUR:
        return {"status": "weekend_window", "message": "New entries are paused before the weekend."}
    if not (SESSION_START_HOUR <= dt_now.hour < SESSION_END_HOUR):
        return {"status": "outside_session", "message": f"New entries allowed only {SESSION_START_HOUR:02d}:00-{SESSION_END_HOUR:02d}:00 UTC."}

    news_ok, news_msg = _check_news_window(
        now, news_provider=news_provider, news_path=news_path, currencies=_symbol_currencies(demo_symbol),
    )
    if not news_ok:
        return {"status": "news_blocked", "message": news_msg}

    today = utc_date_str(now)
    key = _account_key(clean_server, clean_login)
    with demo_state_lock:
        all_state = load_demo_state(resolved_demo_state)
        record = _get_account_state(all_state, key, today, equity)
        save_demo_state(resolved_demo_state, all_state)
        if clean_req in record.get("requestIds", {}):
            return {"status": "duplicate_request", "message": "Repeated request_id ignored."}
        if record.get("haltedByDrawdown"):
            return {"status": "peak_drawdown_halt", "message": "10% peak drawdown limit reached. Reset manually to resume trading."}
        if record.get("blocked"):
            return {"status": "orders_blocked", "message": "New orders are blocked in the bridge."}

        start_equity = record.get("startEquity")
        if isinstance(start_equity, (int, float)) and start_equity > 0:
            loss_pct = (float(start_equity) - equity) / float(start_equity)
            if loss_pct >= MAX_DAILY_LOSS_PCT:
                return {"status": "daily_loss_limit", "message": "Daily 3% equity loss limit reached."}

        open_positions = mt5.positions_get() or ()
        bot_open = [p for p in open_positions if int(getattr(p, "magic", 0)) == BOT_MAGIC]
        if len(bot_open) >= MAX_OPEN_POSITIONS:
            return {"status": "position_limit", "message": "Maximum of 1 open bot position reached."}

        today_dt = dt_now.replace(hour=0, minute=0, second=0, microsecond=0)
        end_dt = dt_now + timedelta(minutes=1)
        deals = mt5.history_deals_get(today_dt, end_dt) or ()
        trades_today = max(int(record.get("tradesToday", 0)), _count_bot_entries_today(deals, today_dt.timestamp()))
        if trades_today >= MAX_TRADES_PER_DAY:
            return {"status": "daily_trade_limit", "message": f"Daily limit of {MAX_TRADES_PER_DAY} trades reached."}

        info = _get_symbol_for_trading(mt5, demo_symbol)
        if info is None:
            return {"status": "symbol_unavailable", "message": f"Symbol {demo_symbol} is unavailable in MT5."}
        tick = mt5.symbol_info_tick(demo_symbol)
        if tick is None or not (math.isfinite(tick.bid) and math.isfinite(tick.ask) and 0 < tick.bid <= tick.ask):
            return {"status": "quote_unavailable", "message": f"No valid bid/ask quote for {demo_symbol}."}

        point = _safe_float(getattr(info, "point", 0.0))
        digits = int(getattr(info, "digits", 5))
        if point <= 0:
            return {"status": "invalid_symbol", "message": f"Invalid point size for {demo_symbol}."}
        spread_price = float(tick.ask - tick.bid)
        rates = mt5.copy_rates_from_pos(demo_symbol, getattr(mt5, "TIMEFRAME_H1", 16385), 1, ATR_PERIOD + 2)
        atr = _compute_atr(rates, ATR_PERIOD)
        if atr is None:
            return {"status": "volatility_unavailable", "message": "Not enough closed H1 candles to compute ATR stop-loss."}

        stops_level = max(int(getattr(info, "trade_stops_level", 0) or 0), int(getattr(info, "trade_freeze_level", 0) or 0))
        min_stop_dist = stops_level * point
        sl_dist = max(atr * ATR_SL_MULTIPLIER, min_stop_dist)
        tp_dist = max(sl_dist * SL_TP_RR, min_stop_dist)

        spread_ok, spread_points, _spread_pct, spread_reason = _check_spread_allowed(
            demo_symbol, spread_price, point, sl_dist,
        )
        if not spread_ok:
            return {"status": "spread_too_wide", "message": spread_reason or "Spread exceeds limit."}

        volume_min = _safe_float(getattr(info, "volume_min", 0.01), 0.01)
        volume_max = _safe_float(getattr(info, "volume_max", MAX_LOT_SIZE), MAX_LOT_SIZE)
        volume_step = _safe_float(getattr(info, "volume_step", 0.01), 0.01)
        tick_value = _safe_float(getattr(info, "trade_tick_value", 0.0))
        tick_size = _safe_float(getattr(info, "trade_tick_size", point))

        lot, money_at_risk, skip_reason = _calculate_order_size(
            equity=equity,
            sl_dist=sl_dist,
            spread_points=spread_points,
            point=point,
            tick_value=tick_value,
            tick_size=tick_size,
            volume_min=volume_min,
            volume_max=volume_max,
            volume_step=volume_step,
        )
        if lot <= 0 or skip_reason is not None:
            return {
                "status": "risk_limit_exceeded",
                "moneyAtRisk": round(money_at_risk, 2),
                "message": skip_reason or "Calculated lot exceeds 1% equity risk.",
            }

        entry_price = float(tick.ask if side == "Buy" else tick.bid)
        if side == "Buy":
            sl_price = round(entry_price - sl_dist, digits)
            tp_price = round(entry_price + tp_dist, digits)
            order_type = getattr(mt5, "ORDER_TYPE_BUY", 0)
        else:
            sl_price = round(entry_price + sl_dist, digits)
            tp_price = round(entry_price - tp_dist, digits)
            order_type = getattr(mt5, "ORDER_TYPE_SELL", 1)

        request = {
            "action": getattr(mt5, "TRADE_ACTION_DEAL", 1),
            "symbol": demo_symbol,
            "volume": lot,
            "type": order_type,
            "price": round(entry_price, digits),
            "sl": sl_price,
            "tp": tp_price,
            "deviation": DEVIATION_POINTS,
            "magic": BOT_MAGIC,
            "comment": f"TrAIder:{clean_req[:16]}",
            "type_time": getattr(mt5, "ORDER_TIME_GTC", 0),
            "type_filling": _resolve_filling_mode(mt5, info),
        }

        # Record request_id before sending to prevent duplicate execution if interrupted.
        _record_request_result(record, clean_req, {"status": "in_progress"})
        save_demo_state(resolved_demo_state, all_state)

        outcome = _check_and_send(mt5, request)
        outcome["side"] = side
        outcome["symbol"] = demo_symbol
        outcome["sl"] = sl_price
        outcome["tp"] = tp_price
        outcome["volume"] = lot
        outcome["moneyAtRisk"] = round(money_at_risk, 2)
        if outcome.get("status") == "ok":
            record["tradesToday"] = trades_today + 1
        _record_request_result(record, clean_req, outcome)
        save_demo_state(resolved_demo_state, all_state)
        return outcome


def _execute_demo_close(
    mt5,
    account,
    *,
    clean_login: str,
    clean_server: str,
    ticket: int,
    clean_req: str,
    resolved_demo_state: Path,
    demo_state_lock: Lock,
    now: float,
) -> dict[str, Any]:
    if account.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
        return {"status": "demo_only", "message": "Orders are strictly allowed on MT5 DEMO accounts only."}

    terminal = mt5.terminal_info()
    if terminal is not None and getattr(terminal, "trade_allowed", True) is False:
        return {"status": "algo_trading_off", "message": "Algo Trading is turned off in MetaTrader 5. Enable the Algo Trading button in MT5."}

    equity = _safe_float(getattr(account, "equity", 0.0), 0.0)
    today = utc_date_str(now)
    key = _account_key(clean_server, clean_login)
    with demo_state_lock:
        all_state = load_demo_state(resolved_demo_state)
        record = _get_account_state(all_state, key, today, equity if equity > 0 else None)
        if clean_req in record.get("requestIds", {}):
            return {"status": "duplicate_request", "message": "Repeated request_id ignored."}

        positions = mt5.positions_get(ticket=ticket)
        if not positions:
            positions = [p for p in (mt5.positions_get() or ()) if int(p.ticket) == ticket]
        if not positions:
            return {"status": "position_not_found", "message": f"Open position {ticket} was not found."}
        pos = positions[0]
        if int(getattr(pos, "magic", 0)) != BOT_MAGIC:
            return {"status": "unmanaged_position", "message": "Refused: this position was not opened by the TrAIder bot."}

        info = _get_symbol_for_trading(mt5, pos.symbol)
        if info is None:
            return {"status": "symbol_unavailable", "message": f"Symbol {pos.symbol} is unavailable in MT5."}
        tick = mt5.symbol_info_tick(pos.symbol)
        if tick is None or not (math.isfinite(tick.bid) and math.isfinite(tick.ask) and 0 < tick.bid <= tick.ask):
            return {"status": "quote_unavailable", "message": f"No valid bid/ask quote for {pos.symbol}."}

        digits = int(getattr(info, "digits", 5))
        is_buy = int(getattr(pos, "type", 0)) == 0
        close_type = getattr(mt5, "ORDER_TYPE_SELL", 1) if is_buy else getattr(mt5, "ORDER_TYPE_BUY", 0)
        close_price = float(tick.bid if is_buy else tick.ask)

        request = {
            "action": getattr(mt5, "TRADE_ACTION_DEAL", 1),
            "position": int(pos.ticket),
            "symbol": pos.symbol,
            "volume": float(pos.volume),
            "type": close_type,
            "price": round(close_price, digits),
            "deviation": DEVIATION_POINTS,
            "magic": BOT_MAGIC,
            "comment": f"TrAIderClose:{clean_req[:12]}",
            "type_time": getattr(mt5, "ORDER_TIME_GTC", 0),
            "type_filling": _resolve_filling_mode(mt5, info),
        }

        _record_request_result(record, clean_req, {"status": "in_progress"})
        save_demo_state(resolved_demo_state, all_state)

        outcome = _check_and_send(mt5, request)
        outcome["ticket"] = int(pos.ticket)
        _record_request_result(record, clean_req, outcome)
        save_demo_state(resolved_demo_state, all_state)
        return outcome


class _DemoBot:
    """In-bridge H4 trend-breakout (EMA 50/200 + ADX >= 25) loop. Always starts Stopped."""

    def __init__(
        self,
        mt5,
        *,
        terminal_lock: Lock,
        demo_state_path: Path,
        demo_state_lock: Lock,
        allow_demo_trading: bool,
        demo_symbol: str,
        now_fn: Callable[[], float],
        poll_seconds: float = BOT_POLL_SECONDS,
        news_provider: Callable[[float], dict[str, Any]] | None = None,
        news_path: Path | None = None,
        news_refresher: "_NewsCalendarRefresher | None" = None,
    ):
        self._mt5 = mt5
        self._terminal_lock = terminal_lock
        self._demo_state_path = demo_state_path
        self._demo_state_lock = demo_state_lock
        self._allow_demo_trading = allow_demo_trading
        self._demo_symbol = demo_symbol
        self._now_fn = now_fn
        self._poll_seconds = poll_seconds
        self._news_provider = news_provider
        self._news_path = news_path
        self._news_refresher = news_refresher

        self._lock = Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._running = False
        self._login: str | None = None
        self._server: str | None = None
        self._last_candle_time: int | None = None
        self._acted_candle_time: int | None = None
        self._last_stale_logged_candle: int | None = None
        self._last_algo_off_logged_at: float | None = None
        self._next_candle_time: int | None = None
        self._last_checked_at: float | None = None
        self._last_error: str | None = None
        self._pending_close_ticket: int | None = None
        self._pending_open_side: str | None = None
        self._pending_close_candle_time: int | None = None
        self._next_log_id = 1
        self._log: list[dict[str, Any]] = []

    def _append_log(
        self,
        event: str,
        reason: str,
        *,
        level: str = "info",
        side: str | None = None,
        ticket: int | None = None,
        candle_time: int | None = None,
        at: float | None = None,
    ) -> None:
        ts = int(at if at is not None else self._now_fn())
        with self._lock:
            entry: dict[str, Any] = {
                "id": self._next_log_id,
                "time": ts,
                "event": event,
                "reason": reason,
                "level": level,
            }
            if side is not None:
                entry["side"] = side
            if ticket is not None:
                entry["ticket"] = ticket
            if candle_time is not None:
                entry["candleTime"] = candle_time
            self._next_log_id += 1
            self._log.insert(0, entry)
            if len(self._log) > MAX_BOT_LOG_ENTRIES:
                del self._log[MAX_BOT_LOG_ENTRIES:]

    def snapshot(self) -> dict[str, Any]:
        now = self._now_fn()
        with self._lock:
            next_candle = self._next_candle_time
            if self._running and (next_candle is None or next_candle <= int(now)):
                next_candle = ((int(now) // H1_SECONDS) + 1) * H1_SECONDS
            return {
                "running": self._running,
                "lastCandleTime": self._last_candle_time,
                "nextCandleTime": next_candle,
                "lastCheckedAt": int(self._last_checked_at) if self._last_checked_at is not None else None,
                "lastError": self._last_error,
                "activityLog": list(self._log),
            }

    def start(self, login: str, server: str) -> dict[str, Any]:
        if not self._allow_demo_trading:
            return {"status": "trading_disabled", "message": "Restart the bridge with --allow-demo-trading to start the bot."}
        now = self._now_fn()
        with self._lock:
            if self._running and self._login == login and self._server == server:
                return {"status": "ok", "running": True, "message": "Bot is already running."}
            self._running = True
            self._login = login
            self._server = server
            self._last_error = None
            self._next_candle_time = ((int(now) // H1_SECONDS) + 1) * H1_SECONDS
            self._stop_event.clear()
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, name="mt5-demo-bot", daemon=True)
                self._thread.start()
        self._append_log("Bot started", f"H4 EMA 50/200 + H1 20-bar breakout bot started for {self._demo_symbol}.", at=now)
        return {"status": "ok", "running": True, "message": "Bot started in the bridge."}

    def stop(self, reason: str = "Stopped from the website.") -> dict[str, Any]:
        now = self._now_fn()
        with self._lock:
            was_running = self._running
            self._running = False
            self._stop_event.set()
            self._pending_close_ticket = None
            self._pending_open_side = None
            self._pending_close_candle_time = None
        if was_running:
            self._append_log("Bot stopped", reason, at=now)
        return {"status": "ok", "running": False, "message": "Bot stopped."}

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.step()
            except Exception as exc:
                msg = f"Unexpected bot error: {exc}"
                with self._lock:
                    self._last_error = msg
                self._append_log("Error", msg, level="error")
            self._stop_event.wait(self._poll_seconds)

    def _attempt_open_after_cross(self, account, login: str, server: str, side: str, candle_time: int, now: float) -> None:
        open_positions = self._mt5.positions_get() or ()
        same_side = [
            p for p in open_positions
            if int(getattr(p, "magic", 0)) == BOT_MAGIC
            and ("Buy" if int(getattr(p, "type", 0)) == 0 else "Sell") == side
        ]
        if same_side:
            self._append_log(
                "Skipped",
                f"Bot already has an open {side} position (#{same_side[0].ticket}).",
                side=side,
                ticket=int(same_side[0].ticket),
                candle_time=candle_time,
                at=now,
            )
            return

        req_id = f"bot-open-{candle_time}-{side}"
        outcome = _execute_demo_order(
            self._mt5,
            account,
            clean_login=login,
            clean_server=server,
            side=side,
            clean_req=req_id,
            resolved_demo_state=self._demo_state_path,
            demo_state_lock=self._demo_state_lock,
            demo_symbol=self._demo_symbol,
            now=now,
            news_provider=self._news_provider,
            news_path=self._news_path,
        )
        status = outcome.get("status")
        if status == "ok":
            with self._lock:
                self._last_error = None
            self._append_log(
                "Opened",
                f"H4 trend-breakout {side} on {self._demo_symbol} ({outcome.get('volume', 0):.2f} lot, risk ${outcome.get('moneyAtRisk', 0):.2f}, SL {outcome.get('sl')}, TP {outcome.get('tp')}).",
                side=side,
                ticket=outcome.get("order") or None,
                candle_time=candle_time,
                at=now,
            )
        elif status == "duplicate_request":
            return
        elif status in ("orders_blocked", "daily_loss_limit", "daily_trade_limit", "position_limit",
                        "spread_too_wide", "risk_limit_exceeded", "peak_drawdown_halt",
                        "outside_session", "weekend_window", "news_blocked"):
            if status == "peak_drawdown_halt":
                self.stop("Bot stopped: 10% peak drawdown limit reached. Manual reset required.")
            self._append_log("Skipped", outcome.get("message", status), level="warn", side=side, candle_time=candle_time, at=now)
        else:
            msg = outcome.get("message", str(status))
            with self._lock:
                self._last_error = msg
            self._append_log("Error", msg, level="error", side=side, candle_time=candle_time, at=now)

    def close_due_positions(self, account, login: str, server: str, now: float, *, include_same_day_close: bool = True) -> list[dict[str, Any]]:
        """Close bot-managed positions that are from an earlier UTC day or past 17:00 UTC.

        Runs even when the bot is stopped, orders are blocked, limits are reached, or strategy changed.
        Never touches positions without BOT_MAGIC.
        """
        if not self._allow_demo_trading or account.trade_mode != self._mt5.ACCOUNT_TRADE_MODE_DEMO:
            return []
        dt_now = datetime.fromtimestamp(now, tz=timezone.utc)
        today_date = dt_now.date()
        today = utc_date_str(now)
        is_day_close = include_same_day_close and dt_now.hour >= DAY_TRADE_CLOSE_HOUR

        open_positions = self._mt5.positions_get() or ()
        bot_positions = [p for p in open_positions if int(getattr(p, "magic", 0)) == BOT_MAGIC]
        outcomes: list[dict[str, Any]] = []
        for pos in bot_positions:
            ticket = int(pos.ticket)
            pos_time = int(getattr(pos, "time", 0) or 0)
            from_earlier_day = False
            if pos_time > 0:
                pos_date = datetime.fromtimestamp(pos_time, tz=timezone.utc).date()
                from_earlier_day = pos_date < today_date
            if not (from_earlier_day or is_day_close):
                continue

            reason_label = "earlier-day position" if from_earlier_day else f"{DAY_TRADE_CLOSE_HOUR:02d}:00 UTC day-trade close"
            close_req = f"bot-dayclose-{today}-{ticket}-{secrets.token_hex(3)}"
            close_res = _execute_demo_close(
                self._mt5, account,
                clean_login=login, clean_server=server, ticket=ticket, clean_req=close_req,
                resolved_demo_state=self._demo_state_path, demo_state_lock=self._demo_state_lock, now=now,
            )
            if close_res.get("status") == "ok":
                with self._lock:
                    if self._pending_close_ticket == ticket:
                        self._pending_close_ticket = None
                        self._pending_open_side = None
                    self._last_error = None
                self._append_log("Closed", f"Closed #{ticket} ({reason_label}).", ticket=ticket, at=now)
            else:
                retcode = close_res.get("retcode")
                msg = close_res.get("message", "Close failed.")
                if retcode == 10018:
                    alert = f"Market closed — could not close {reason_label} #{ticket}. Will close when market reopens."
                else:
                    alert = f"Failed to close {reason_label} #{ticket}: {msg}. Will retry."
                with self._lock:
                    self._pending_close_ticket = ticket
                    self._pending_open_side = None
                    self._last_error = alert
                self._append_log("Close failed", alert, level="error", ticket=ticket, at=now)
            outcomes.append({"ticket": ticket, "fromEarlierDay": from_earlier_day, **close_res})
        return outcomes

    def _run_tick(self, account, login: str, server: str, now: float) -> None:
        if account.trade_mode != self._mt5.ACCOUNT_TRADE_MODE_DEMO:
            self.stop("Bot stopped: only MT5 DEMO accounts are allowed.")
            return

        # Check peak equity drawdown halt before evaluating candles.
        equity = _safe_float(getattr(account, "equity", 0.0), 0.0)
        today = utc_date_str(now)
        key = _account_key(server, login)
        with self._demo_state_lock:
            all_state = load_demo_state(self._demo_state_path)
            record = _get_account_state(all_state, key, today, equity if equity > 0 else None)
            save_demo_state(self._demo_state_path, all_state)
            halted_dd = bool(record.get("haltedByDrawdown", False))

        with self._lock:
            self._last_checked_at = now
            self._next_candle_time = ((int(now) // H1_SECONDS) + 1) * H1_SECONDS
            pending_ticket = self._pending_close_ticket
            pending_open = self._pending_open_side
            pending_candle = self._pending_close_candle_time

        terminal = self._mt5.terminal_info()
        if terminal is not None and getattr(terminal, "trade_allowed", True) is False:
            msg = "Algo Trading is turned off in MetaTrader 5. Enable Algo Trading so the bot can trade."
            with self._lock:
                self._last_error = msg
                should_log = (self._last_algo_off_logged_at is None or (now - self._last_algo_off_logged_at) >= 60.0)
                if should_log:
                    self._last_algo_off_logged_at = now
            if should_log:
                self._append_log("Error", msg, level="error", at=now)
            return
        with self._lock:
            self._last_algo_off_logged_at = None

        # Retry any failed close before processing new candles.
        if pending_ticket is not None:
            positions = self._mt5.positions_get() or ()
            still_open = [p for p in positions if int(p.ticket) == pending_ticket and int(getattr(p, "magic", 0)) == BOT_MAGIC]
            if not still_open:
                with self._lock:
                    self._pending_close_ticket = None
                    self._pending_open_side = None
                    self._pending_close_candle_time = None
                self._append_log(
                    "Info",
                    f"Pending position #{pending_ticket} is no longer open; stopped retrying close.",
                    ticket=pending_ticket,
                    at=now,
                )
            else:
                retry_req = f"bot-close-retry-{pending_ticket}-{int(now)}"
                close_res = _execute_demo_close(
                    self._mt5,
                    account,
                    clean_login=login,
                    clean_server=server,
                    ticket=pending_ticket,
                    clean_req=retry_req,
                    resolved_demo_state=self._demo_state_path,
                    demo_state_lock=self._demo_state_lock,
                    now=now,
                )
                if close_res.get("status") == "ok":
                    with self._lock:
                        self._pending_close_ticket = None
                        self._pending_open_side = None
                        self._pending_close_candle_time = None
                        self._last_error = None
                    self._append_log(
                        "Closed",
                        f"Retry succeeded closing position #{pending_ticket}.",
                        ticket=pending_ticket,
                        candle_time=pending_candle,
                        at=now,
                    )
                else:
                    msg = close_res.get("message", "Close retry failed.")
                    with self._lock:
                        self._last_error = msg
                    self._append_log(
                        "Close failed",
                        f"Retry failed for #{pending_ticket}: {msg}. Will retry.",
                        level="error",
                        ticket=pending_ticket,
                        candle_time=pending_candle,
                        at=now,
                    )
                    return

        # Always close earlier-day or >= 17:00 UTC bot positions (even if blocked, halted, or strategy changed).
        dt_now = datetime.fromtimestamp(now, tz=timezone.utc)
        due_results = self.close_due_positions(account, login, server, now, include_same_day_close=True)
        if any(r.get("status") != "ok" for r in due_results):
            return
        if dt_now.hour >= DAY_TRADE_CLOSE_HOUR:
            return

        if halted_dd:
            self.stop("Bot stopped: 10% peak drawdown limit reached. Manual reset required.")
            return

        h4_rates = self._mt5.copy_rates_from_pos(self._demo_symbol, getattr(self._mt5, "TIMEFRAME_H4", 16388), 1, BOT_H4_CANDLE_COUNT)
        h1_rates = self._mt5.copy_rates_from_pos(self._demo_symbol, getattr(self._mt5, "TIMEFRAME_H1", 16385), 1, BOT_H1_CANDLE_COUNT)
        if h4_rates is None or len(h4_rates) < MIN_H4_CANDLES:
            msg = f"Insufficient closed H4 candles for {self._demo_symbol} (need at least {MIN_H4_CANDLES})."
            with self._lock:
                self._last_error = msg
            self._append_log("Skipped", msg, level="warn", at=now)
            return
        if h1_rates is None or len(h1_rates) < MIN_H1_CANDLES:
            msg = f"Insufficient closed H1 candles for {self._demo_symbol} (need at least {MIN_H1_CANDLES})."
            with self._lock:
                self._last_error = msg
            self._append_log("Skipped", msg, level="warn", at=now)
            return

        h1_bars = sorted(h1_rates, key=lambda b: int(b["time"]))
        latest_time = int(h1_bars[-1]["time"])
        with self._lock:
            self._last_candle_time = latest_time

        # Refuse stale candle data (older than 2 H1 bars after candle close).
        if (now - (latest_time + H1_SECONDS)) > MAX_CANDLE_STALE_SECONDS:
            with self._lock:
                already_logged = self._last_stale_logged_candle == latest_time
                self._last_stale_logged_candle = latest_time
                msg = "Stale H1 candle data; bot took no action."
                self._last_error = msg
            if not already_logged:
                self._append_log("Skipped", msg, level="warn", candle_time=latest_time, at=now)
            return

        with self._lock:
            if self._acted_candle_time == latest_time:
                return
            self._acted_candle_time = latest_time

        signal = evaluate_h4_h1_trend_breakout(h4_rates, h1_rates)
        open_positions = self._mt5.positions_get() or ()
        bot_positions = [p for p in open_positions if int(getattr(p, "magic", 0)) == BOT_MAGIC]

        # Close bot's own positions on opposite 10-candle H1 close exit regardless of blocks/limits.
        for pos in bot_positions:
            ticket = int(pos.ticket)
            is_buy = int(getattr(pos, "type", 0)) == 0
            should_exit = (is_buy and signal["exitLong"]) or ((not is_buy) and signal["exitShort"])
            if not should_exit:
                continue
            close_req = f"bot-exit10-{latest_time}-{ticket}"
            close_res = _execute_demo_close(
                self._mt5, account,
                clean_login=login, clean_server=server, ticket=ticket, clean_req=close_req,
                resolved_demo_state=self._demo_state_path, demo_state_lock=self._demo_state_lock, now=now,
            )
            if close_res.get("status") != "ok":
                msg = close_res.get("message", "Exit close failed.")
                with self._lock:
                    self._pending_close_ticket = ticket
                    self._pending_open_side = None
                    self._pending_close_candle_time = latest_time
                    self._last_error = msg
                self._append_log("Close failed", f"10-bar exit close failed for #{ticket}: {msg}. Will retry.", level="error", ticket=ticket, candle_time=latest_time, at=now)
                return
            self._append_log(
                "Closed",
                f"Closed position #{ticket} on opposite 10-candle H1 close.",
                ticket=ticket,
                candle_time=latest_time,
                at=now,
            )

        entry_side = signal["entry"]
        if entry_side is None:
            with self._lock:
                self._last_error = None
            self._append_log("Checked", signal["reason"], candle_time=latest_time, at=now)
            return

        self._attempt_open_after_cross(account, login, server, entry_side, latest_time, now)

    def step(self) -> None:
        with self._lock:
            if not self._running or not self._login or not self._server:
                return
            login = self._login
            server = self._server
        now = self._now_fn()
        if self._news_provider is None and self._news_refresher is not None:
            self._news_refresher.maybe_refresh(now)
        with self._terminal_lock:
            res = verify_account(self._mt5, login, server, lambda account: (self._run_tick(account, login, server, now) or {}))
        if res.get("status") != "verified":
            msg = f"MT5 verification failed ({res.get('status')}); bot waiting."
            with self._lock:
                self._last_error = msg
            self._append_log("Error", msg, level="error", at=now)


def _read_demo_state_inner(
    mt5,
    account,
    *,
    state_record: dict[str, Any],
    allow_demo_trading: bool,
    demo_symbol: str,
    now: float,
    bot_snapshot: dict[str, Any] | None = None,
    active_strategy: str = STRATEGY_TREND_BREAKOUT,
    trial_state: dict[str, Any] | None = None,
    account_key: str = "",
    backtest_store: dict[str, Any] | None = None,
    news_provider: Callable[[float], dict[str, Any]] | None = None,
    news_path: Path | None = None,
) -> dict[str, Any]:
    digits = account.currency_digits if 0 <= account.currency_digits <= 8 else 2
    end = datetime.fromtimestamp(now, tz=timezone.utc) + timedelta(minutes=1)
    deals = mt5.history_deals_get(datetime(1970, 1, 1, tzinfo=timezone.utc), end)
    positions = mt5.positions_get()
    today_dt = datetime.fromtimestamp(now, tz=timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    mt5_entries_today = _count_bot_entries_today(deals, today_dt.timestamp())
    trades_today = max(int(state_record.get("tradesToday", 0)), mt5_entries_today)

    earnings, decision_log = _summarize_earnings_and_log(deals, positions, digits, BOT_MAGIC)
    formatted_positions = _format_positions(positions, BOT_MAGIC)
    bot_open_count = sum(1 for p in formatted_positions if p["managed"])

    quote = None
    info = _get_symbol_for_trading(mt5, demo_symbol)
    spread_points = 0.0
    if info is not None:
        tick = mt5.symbol_info_tick(demo_symbol)
        if tick is not None and math.isfinite(tick.bid) and math.isfinite(tick.ask) and 0 < tick.bid <= tick.ask:
            quote = {
                "symbol": demo_symbol,
                "digits": int(getattr(info, "digits", 5)),
                "bid": float(tick.bid),
                "ask": float(tick.ask),
            }
            pt = _safe_float(getattr(info, "point", 0.0))
            if pt > 0:
                spread_points = (tick.ask - tick.bid) / pt

    # Fetch closed H1 candles for ATR stop calculation and display.
    rates = mt5.copy_rates_from_pos(demo_symbol, getattr(mt5, "TIMEFRAME_H1", 16385), 1, 30)
    closed_candles = [] if rates is None else [
        {"time": int(bar["time"]), "open": float(bar["open"]), "high": float(bar["high"]),
         "low": float(bar["low"]), "close": float(bar["close"]), "volume": int(bar["tick_volume"])}
        for bar in sorted(rates, key=lambda b: int(b["time"]))
    ]

    equity = _safe_float(getattr(account, "equity", 0.0))
    start_equity = state_record.get("startEquity")
    daily_loss_pct = 0.0
    if isinstance(start_equity, (int, float)) and start_equity > 0:
        daily_loss_pct = max(0.0, (float(start_equity) - equity) / float(start_equity))

    peak_equity = state_record.get("peakEquity")
    peak_val = float(peak_equity) if isinstance(peak_equity, (int, float)) and peak_equity > 0 else equity
    peak_dd_pct = max(0.0, (peak_val - equity) / peak_val) if peak_val > 0 else 0.0
    halted_by_dd = bool(state_record.get("haltedByDrawdown", False))

    news_ok, news_msg = _check_news_window(
        now, news_provider=news_provider, news_path=news_path, currencies=_symbol_currencies(demo_symbol),
    )
    calc_lot = 0.0
    money_at_risk = 0.0
    risk_skip_reason: str | None = None
    atr = _compute_atr(rates, ATR_PERIOD)
    if info is not None and atr is not None and equity > 0:
        pt = _safe_float(getattr(info, "point", 0.0))
        stops_level = max(int(getattr(info, "trade_stops_level", 0) or 0), int(getattr(info, "trade_freeze_level", 0) or 0))
        sl_dist = max(atr * ATR_SL_MULTIPLIER, stops_level * pt)
        calc_lot, money_at_risk, risk_skip_reason = _calculate_order_size(
            equity=equity,
            sl_dist=sl_dist,
            spread_points=spread_points,
            point=pt,
            tick_value=_safe_float(getattr(info, "trade_tick_value", 0.0)),
            tick_size=_safe_float(getattr(info, "trade_tick_size", pt)),
            volume_min=_safe_float(getattr(info, "volume_min", 0.01), 0.01),
            volume_max=_safe_float(getattr(info, "volume_max", MAX_LOT_SIZE), MAX_LOT_SIZE),
            volume_step=_safe_float(getattr(info, "volume_step", 0.01), 0.01),
        )
    elif atr is None:
        risk_skip_reason = "Insufficient H1 candles for ATR stop calculation."

    bt_ok, bt_entry, bt_reason = (
        _evaluate_saved_backtest(backtest_store, account_key, demo_symbol, info=info, now=now, strategy_id=active_strategy)
        if backtest_store is not None and account_key
        else (False, None, "No backtest has been run for this market yet.")
    )
    active_verdict = bt_entry.get("verdict") if isinstance(bt_entry, dict) else VERDICT_FAILED
    demo_trial: dict[str, Any] = {"active": False}
    if (
        isinstance(trial_state, dict)
        and trial_state.get("active")
        and trial_state.get("symbol") == demo_symbol
        and trial_state.get("strategyId") == active_strategy
    ):
        started_at = int(trial_state.get("startedAt") or 0)
        trial_trades = 0
        trial_net = 0.0
        for deal in (deals or ()):
            if int(getattr(deal, "magic", 0)) != BOT_MAGIC:
                continue
            deal_time = int(getattr(deal, "time", 0) or 0)
            deal_entry = int(getattr(deal, "entry", -1))
            if deal_time >= started_at and deal_entry in (1, 2, 3):  # OUT / INOUT / OUT_BY
                trial_trades += 1
                trial_net += (
                    _safe_float(getattr(deal, "profit", 0.0))
                    + _safe_float(getattr(deal, "commission", 0.0))
                    + _safe_float(getattr(deal, "swap", 0.0))
                    + _safe_float(getattr(deal, "fee", 0.0))
                )
        demo_trial = {
            "active": True,
            "label": "Demo trial",
            "startedAt": started_at,
            "trades": trial_trades,
            "netResult": round(trial_net, digits),
        }
    return {
        "tradingEnabled": bool(allow_demo_trading),
        "blocked": bool(state_record.get("blocked", False)),
        "haltedByDrawdown": halted_by_dd,
        "peakEquity": round(peak_val, 2),
        "peakDrawdownPct": round(peak_dd_pct * 100.0, 2),
        "symbol": demo_symbol,
        "activeStrategy": active_strategy,
        "activeStrategyName": STRATEGY_NAME_BY_ID.get(active_strategy, active_strategy),
        "activeVerdict": active_verdict,
        "demoTrial": demo_trial,
        "strategyLibrary": list(STRATEGY_LIBRARY),
        "backtested": bt_ok,
        "backtestReason": bt_reason,
        "lotSize": calc_lot if calc_lot > 0 else 0.0,
        "magic": BOT_MAGIC,
        "positions": formatted_positions,
        "botOpenPositions": bot_open_count,
        "tradesToday": trades_today,
        "dailyStartEquity": float(start_equity) if isinstance(start_equity, (int, float)) else equity,
        "dailyLossPct": round(daily_loss_pct * 100.0, 2),
        "limits": {
            "maxOpenPositions": MAX_OPEN_POSITIONS,
            "maxTradesPerDay": MAX_TRADES_PER_DAY,
            "maxDailyLossPct": MAX_DAILY_LOSS_PCT * 100.0,
            "maxPeakDrawdownPct": MAX_PEAK_DRAWDOWN_PCT * 100.0,
            "maxRiskPerTradePct": MAX_RISK_PER_TRADE_PCT * 100.0,
            "maxSpreadPoints": MAX_SPREAD_POINTS,
            "maxLotSize": MAX_LOT_SIZE,
        },
        "risk": {
            "calculatedLot": calc_lot,
            "moneyAtRisk": round(money_at_risk, 2),
            "skipReason": risk_skip_reason,
            "newsAllowed": news_ok,
            "newsStatus": news_msg,
        },
        "quote": quote,
        "earnings": {**earnings, "currency": account.currency[:16], "digits": digits},
        "closedCandles": closed_candles,
        "decisionLog": decision_log,
        "bot": bot_snapshot if bot_snapshot is not None else {
            "running": False,
            "lastCandleTime": None,
            "nextCandleTime": None,
            "lastCheckedAt": None,
            "lastError": None,
            "activityLog": [],
        },
    }


def create_bridge(
    mt5,
    origin: str,
    *,
    allow_demo_trading: bool = False,
    demo_symbol: str = DEFAULT_DEMO_SYMBOL,
    store_path: Path | None = None,
    demo_state_path: Path | None = None,
    backtest_store_path: Path | None = None,
    news_provider: Callable[[float], dict[str, Any]] | None = None,
    news_path: Path | None = None,
    news_fetch_fn: Callable[[str], bytes] | None = None,
    history_retry_wait: float = HISTORY_RETRY_WAIT_SECONDS,
    history_max_retries: int = HISTORY_CHUNK_MAX_RETRIES,
    prompt_fn: Callable[[str, str], str] | None = None,
    update_prompt_fn: Callable[[str, str], str] | None = None,
    update_fetch_fn: Callable[[str], bytes] | None = None,
    update_fn: Callable[[str], dict[str, Any]] | None = None,
    restart_fn: Callable[[], None] | None = None,
    pair_timeout: float = PAIR_TIMEOUT_SECONDS,
    rate_limit_seconds: float = PAIR_RATE_LIMIT_SECONDS,
    now_fn: Callable[[], float] = time.time,
):
    from mcp.server.fastmcp import FastMCP
    from mcp.server.transport_security import TransportSecuritySettings
    from mcp.types import ToolAnnotations
    from starlette.responses import JSONResponse, Response

    resolved_store = store_path if store_path is not None else default_store_path()
    resolved_demo_state = demo_state_path if demo_state_path is not None else default_demo_state_path()
    resolved_backtest_store = backtest_store_path if backtest_store_path is not None else default_backtest_store_path()
    resolved_news_path = news_path if news_path is not None else default_news_calendar_path()
    news_refresher = _NewsCalendarRefresher(resolved_news_path, fetch_fn=news_fetch_fn)
    store_lock = Lock()
    demo_state_lock = Lock()
    backtest_store_lock = Lock()
    pair_state_lock = Lock()
    pair_pending = False
    last_pair_attempt: float | None = None
    stdin_prompter = _StdinPrompter()
    required_scope = SCOPE_DEMO_TRADING if allow_demo_trading else None

    host_header = f"{HOST}:{PORT}"
    mcp = FastMCP(
        "Pipline MT5 Bridge", host=HOST, port=PORT, streamable_http_path=MCP_PATH,
        stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[host_header], allowed_origins=[origin],
        ),
    )
    terminal_lock = Lock()
    symbol_state = {"current": demo_symbol}
    strategy_state = {"current": STRATEGY_TREND_BREAKOUT}
    trial_state: dict[str, Any] = {"active": False, "startedAt": None, "symbol": None, "strategyId": None}
    backtest_manager = _BacktestManager(
        mt5,
        terminal_lock=terminal_lock,
        store_path=resolved_backtest_store,
        store_lock=backtest_store_lock,
        now_fn=now_fn,
        history_retry_wait=history_retry_wait,
        history_max_retries=history_max_retries,
    )
    bot = _DemoBot(
        mt5,
        terminal_lock=terminal_lock,
        demo_state_path=resolved_demo_state,
        demo_state_lock=demo_state_lock,
        allow_demo_trading=allow_demo_trading,
        demo_symbol=symbol_state["current"],
        now_fn=now_fn,
        news_provider=news_provider,
        news_path=resolved_news_path,
        news_refresher=news_refresher,
    )

    def _has_open_bot_position() -> bool:
        try:
            with terminal_lock:
                if not mt5.initialize(timeout=5000):
                    return False
                try:
                    positions = mt5.positions_get() or ()
                    return any(int(getattr(p, "magic", 0)) == BOT_MAGIC for p in positions)
                finally:
                    mt5.shutdown()
        except Exception:
            return False

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def get_bridge_info() -> dict[str, Any]:
        """Return the running bridge version and normalized SHA-256 hash."""
        return {
            "version": BRIDGE_VERSION,
            "hash": bridge_file_hash(),
            "scriptName": Path(__file__).name,
            "autoUpdate": True,
        }

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True))
    def update_bridge() -> dict[str, Any]:
        """Stage latest mt5-bridge.py from HTTPS origin, require console yes/no approval with hashes, refuse if bot position open."""
        if _has_open_bot_position():
            return {
                "status": "position_open",
                "message": "Cannot update while a bot position is open. Close the bot position first.",
            }

        if update_fn is not None:
            staged_or_result = update_fn(origin)
            if staged_or_result.get("status") != "ready":
                if staged_or_result.get("status") == "updated":
                    bot.stop("Bot stopped for bridge update and restart.")

                    def _do_restart_legacy() -> None:
                        time.sleep(0.5)
                        if restart_fn is not None:
                            restart_fn()
                        else:
                            script = str(Path(__file__).resolve())
                            os.execv(sys.executable, [sys.executable, script, *sys.argv[1:]])

                    threading.Thread(target=_do_restart_legacy, name="mt5-bridge-restart", daemon=True).start()
                return staged_or_result
            staged = staged_or_result
        else:
            staged = stage_self_update(origin, fetch_fn=update_fetch_fn)
            if staged.get("status") != "ready":
                return staged

        old_hash = staged["oldHash"]
        new_hash = staged["hash"]
        if update_prompt_fn is not None:
            answer = update_prompt_fn(old_hash, new_hash)
        else:
            print(
                f"\nBridge update requested from {origin}\n"
                f"Old SHA-256: {old_hash}\n"
                f"New SHA-256: {new_hash}\n"
                f"Apply this update and restart? [y/N] ",
                end="", flush=True,
            )
            try:
                answer = sys.stdin.readline()
            except Exception:
                answer = ""

        if not isinstance(answer, str) or answer.strip().lower() != "y":
            return {"status": "update_denied", "message": "Bridge update was denied in the bridge window."}

        if _has_open_bot_position():
            return {
                "status": "position_open",
                "message": "Update aborted: a bot position opened while waiting for approval.",
            }

        result = apply_staged_update(staged)
        if result.get("status") == "updated":
            bot.stop("Bot stopped for bridge update and restart.")

            def _do_restart() -> None:
                time.sleep(0.5)
                if restart_fn is not None:
                    restart_fn()
                else:
                    script = str(Path(__file__).resolve())
                    os.execv(sys.executable, [sys.executable, script, *sys.argv[1:]])

            threading.Thread(target=_do_restart, name="mt5-bridge-restart", daemon=True).start()
        return result

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def verify_mt5_account(login: str, server: str) -> dict[str, Any]:
        """Confirm the requested Exness login and server match an online MT5 terminal."""
        clean_login = login.strip()
        clean_server = server.strip()
        def verify_and_cleanup(account):
            if allow_demo_trading and account.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO:
                bot.close_due_positions(account, clean_login, clean_server, now_fn(), include_same_day_close=True)
            return {}
        with terminal_lock:
            return verify_account(mt5, clean_login, clean_server, verify_and_cleanup)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def get_mt5_overview(login: str, server: str, pair: str, period: str) -> dict[str, Any]:
        """Read recent price bars and account-wide closed-position totals from the verified MT5 account."""
        clean_pair = pair.strip() if isinstance(pair, str) else ""
        if not clean_pair or len(clean_pair) > 64 or period not in TIMEFRAMES:
            return {"status": "invalid_market"}
        with terminal_lock:
            return verify_account(mt5, login.strip(), server.strip(),
                                  lambda account: read_overview(mt5, account, clean_pair, period))

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def list_mt5_markets(
        login: str,
        server: str,
        search: str = "",
        category: str = "All",
        page: int = 1,
    ) -> dict[str, Any]:
        """Read-only paginated list of all MT5 symbols offered by the connected account."""
        safe_page = page if isinstance(page, int) and not isinstance(page, bool) else 1
        with terminal_lock:
            return verify_account(
                mt5, login.strip(), server.strip(),
                lambda _account: list_mt5_markets_inner(
                    mt5,
                    search=search if isinstance(search, str) else "",
                    category=category if isinstance(category, str) else "All",
                    page=safe_page,
                    page_size=MARKETS_PAGE_SIZE,
                    now=now_fn(),
                ),
            )

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def get_demo_trading_state(login: str, server: str) -> dict[str, Any]:
        """Read live MT5 positions, separated earnings, closed candles, limits, and deal log."""
        clean_login = login.strip()
        clean_server = server.strip()
        now = now_fn()
        if news_provider is None:
            news_refresher.maybe_refresh(now)
        today = utc_date_str(now)
        key = _account_key(clean_server, clean_login)

        def read(account):
            if allow_demo_trading and account.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO:
                # Enforce overnight / 17:00 UTC closes even while the bot is Stopped.
                bot.close_due_positions(account, clean_login, clean_server, now, include_same_day_close=True)
            equity = _safe_float(getattr(account, "equity", 0.0), 0.0)
            with demo_state_lock:
                all_state = load_demo_state(resolved_demo_state)
                record = _get_account_state(all_state, key, today, equity if equity > 0 else None)
                save_demo_state(resolved_demo_state, all_state)
                record_copy = json.loads(json.dumps(record))
            with backtest_store_lock:
                bt_store = load_backtest_store(resolved_backtest_store)
            return _read_demo_state_inner(
                mt5, account,
                state_record=record_copy,
                allow_demo_trading=allow_demo_trading,
                demo_symbol=symbol_state["current"],
                now=now,
                bot_snapshot=bot.snapshot(),
                active_strategy=strategy_state["current"],
                trial_state=trial_state,
                account_key=key,
                backtest_store=bt_store,
                news_provider=news_provider,
                news_path=resolved_news_path,
            )

        with terminal_lock:
            return verify_account(mt5, clean_login, clean_server, read)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def get_market_recommendations(login: str, server: str, symbols: list[str] | None = None) -> dict[str, Any]:
        """Read-only scan of selected symbols (up to 20) ranked by lowest spread % of 1.5x H1 ATR stop."""
        clean_login = login.strip()
        clean_server = server.strip()
        now = now_fn()
        if news_provider is None:
            news_refresher.maybe_refresh(now)
        with backtest_store_lock:
            bt_store = load_backtest_store(resolved_backtest_store)
        with terminal_lock:
            return verify_account(
                mt5, clean_login, clean_server,
                lambda account: evaluate_market_recommendations(
                    mt5, account,
                    now=now,
                    active_symbol=symbol_state["current"],
                    symbols=symbols,
                    account_key=_account_key(clean_server, clean_login),
                    backtest_store=bt_store,
                    news_provider=news_provider,
                    news_path=resolved_news_path,
                ),
            )

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def start_market_backtest(login: str, server: str, symbol: str, research_equity: float | None = None) -> dict[str, Any]:
        """Start a background read-only up-to-5-year backtest for any MT5 symbol."""
        clean_login = login.strip()
        clean_server = server.strip()
        clean_symbol = symbol.strip()
        if not clean_symbol or len(clean_symbol) > 64:
            return {"status": "invalid_symbol", "message": "Invalid symbol name."}

        def check_and_start(_account):
            info = _get_symbol_for_trading(mt5, clean_symbol)
            if info is None:
                return {"status": "symbol_unavailable", "message": f"Symbol {clean_symbol} is not offered by this broker."}
            return backtest_manager.start(clean_login, clean_server, clean_symbol, research_equity=research_equity)

        with terminal_lock:
            return verify_account(mt5, clean_login, clean_server, check_and_start)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def start_all_markets_backtest(login: str, server: str, research_equity: float | None = None) -> dict[str, Any]:
        """Queue a read-only backtest across every symbol returned by mt5.symbols_get()."""
        clean_login = login.strip()
        clean_server = server.strip()

        def list_and_start(_account):
            raw = mt5.symbols_get() or ()
            symbols = [str(getattr(s, "name", "")).strip() for s in raw if getattr(s, "name", None)]
            if not symbols:
                return {"status": "no_symbols", "message": "MT5 returned no symbols from symbols_get()."}
            return backtest_manager.start_all(clean_login, clean_server, symbols, research_equity=research_equity)

        with terminal_lock:
            return verify_account(mt5, clean_login, clean_server, list_and_start)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def pause_backtest_queue(login: str, server: str) -> dict[str, Any]:
        """Pause the active all-markets backtest queue without losing remaining symbols."""
        _ = (login, server)
        return backtest_manager.pause()

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def resume_backtest_queue(login: str, server: str) -> dict[str, Any]:
        """Resume a paused or restart-interrupted all-markets backtest queue."""
        clean_login = login.strip()
        clean_server = server.strip()
        with terminal_lock:
            res = verify_account(mt5, clean_login, clean_server, lambda _account: {"status": "ok"})
        if not isinstance(res, dict) or res.get("status") != "ok":
            return res
        return backtest_manager.resume(clean_login, clean_server)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def get_backtest_status(login: str, server: str) -> dict[str, Any]:
        """Read background backtest progress, queue state, and all saved results for this account."""
        clean_login = login.strip()
        clean_server = server.strip()
        key = _account_key(clean_server, clean_login)
        return backtest_manager.snapshot(key)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def cancel_backtest(login: str, server: str) -> dict[str, Any]:
        """Cancel the currently running background backtest and clear any active queue."""
        _ = (login, server)
        return backtest_manager.cancel()

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
    def set_demo_strategy(login: str, server: str, strategy_id: str) -> dict[str, Any]:
        """Switch active bot strategy (bot stays stopped; requires stopped bot and no open bot position)."""
        clean_login = login.strip()
        clean_server = server.strip()
        clean_strategy = strategy_id.strip()
        if clean_strategy not in VALID_STRATEGIES:
            return {"status": "invalid_strategy", "message": f"Unknown strategy '{clean_strategy}'."}
        if bot.snapshot()["running"]:
            return {"status": "bot_running", "message": "Stop the bot before switching strategies."}

        def apply_strategy(account):
            if account.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
                return {"status": "demo_only", "message": "Strategy switching for trading is only allowed on DEMO accounts."}
            open_positions = mt5.positions_get() or ()
            if any(int(getattr(p, "magic", 0)) == BOT_MAGIC for p in open_positions):
                return {"status": "position_open", "message": "Close the open bot position before switching strategies."}
            current_sym = symbol_state["current"]
            info = _get_symbol_for_trading(mt5, current_sym)
            with backtest_store_lock:
                bt_store = load_backtest_store(resolved_backtest_store)
            bt_ok, _bt_entry, bt_reason = _evaluate_saved_backtest(
                bt_store, _account_key(clean_server, clean_login), current_sym,
                info=info, now=now_fn(), strategy_id=clean_strategy,
            )
            strategy_state["current"] = clean_strategy
            name = STRATEGY_NAME_BY_ID[clean_strategy]
            return {
                "status": "ok",
                "strategyId": clean_strategy,
                "strategyName": name,
                "symbol": current_sym,
                "backtested": bt_ok,
                "message": (
                    f"Active strategy set to {name} for {current_sym}. Bot remains stopped."
                    if bt_ok
                    else f"Active strategy set to {name} for {current_sym} ({bt_reason or 'Not passing'} — bot cannot start on it)."
                ),
            }

        with terminal_lock:
            return verify_account(mt5, clean_login, clean_server, apply_strategy)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
    def set_demo_symbol(login: str, server: str, symbol: str) -> dict[str, Any]:
        """Switch active symbol when bot is stopped and no bot position is open."""
        clean_login = login.strip()
        clean_server = server.strip()
        clean_symbol = symbol.strip()
        if not clean_symbol or len(clean_symbol) > 64:
            return {"status": "invalid_symbol", "message": "Invalid symbol name."}
        if bot.snapshot()["running"]:
            return {"status": "bot_running", "message": "Stop the bot before switching markets."}

        def apply_switch(account):
            if account.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
                return {"status": "demo_only", "message": "Market switching for trading is only allowed on DEMO accounts."}
            open_positions = mt5.positions_get() or ()
            if any(int(getattr(p, "magic", 0)) == BOT_MAGIC for p in open_positions):
                return {"status": "position_open", "message": "Close the open bot position before switching markets."}
            info = _get_symbol_for_trading(mt5, clean_symbol)
            if info is None:
                return {"status": "symbol_unavailable", "message": f"Symbol {clean_symbol} is not offered by this broker."}
            with backtest_store_lock:
                bt_store = load_backtest_store(resolved_backtest_store)
            bt_ok, _bt_entry, bt_reason = _evaluate_saved_backtest(
                bt_store, _account_key(clean_server, clean_login), clean_symbol,
                info=info, now=now_fn(), strategy_id=strategy_state["current"],
            )
            symbol_state["current"] = clean_symbol
            bot._demo_symbol = clean_symbol
            return {
                "status": "ok",
                "symbol": clean_symbol,
                "backtested": bt_ok,
                "message": (
                    f"Switched active market to {clean_symbol}. Bot remains stopped."
                    if bt_ok
                    else f"Switched active market to {clean_symbol} ({bt_reason or 'Not backtested'} — bot cannot start on it). Manual demo orders remain allowed within risk limits."
                ),
            }

        with terminal_lock:
            return verify_account(mt5, clean_login, clean_server, apply_switch)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
    def set_demo_orders_blocked(login: str, server: str, blocked: bool) -> dict[str, Any]:
        """Enable or disable the bridge-enforced kill-switch for new demo orders."""
        clean_login = login.strip()
        clean_server = server.strip()
        if not isinstance(blocked, bool):
            return {"status": "invalid_request", "message": "blocked must be a boolean."}
        now = now_fn()
        today = utc_date_str(now)
        key = _account_key(clean_server, clean_login)

        def apply_block(account):
            equity = _safe_float(getattr(account, "equity", 0.0), 0.0)
            with demo_state_lock:
                all_state = load_demo_state(resolved_demo_state)
                record = _get_account_state(all_state, key, today, equity if equity > 0 else None)
                record["blocked"] = blocked
                save_demo_state(resolved_demo_state, all_state)
            return {"status": "ok", "blocked": blocked}

        with terminal_lock:
            return verify_account(mt5, clean_login, clean_server, apply_block)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
    def reset_demo_drawdown_halt(login: str, server: str) -> dict[str, Any]:
        """Manually clear the 10% peak drawdown halt and reset peak equity to current equity."""
        clean_login = login.strip()
        clean_server = server.strip()
        now = now_fn()
        today = utc_date_str(now)
        key = _account_key(clean_server, clean_login)

        def reset_halt(account):
            equity = _safe_float(getattr(account, "equity", 0.0), 0.0)
            with demo_state_lock:
                all_state = load_demo_state(resolved_demo_state)
                record = _get_account_state(all_state, key, today, equity if equity > 0 else None)
                record["haltedByDrawdown"] = False
                if equity > 0:
                    record["peakEquity"] = equity
                save_demo_state(resolved_demo_state, all_state)
            return {"status": "ok", "haltedByDrawdown": False, "peakEquity": equity}

        with terminal_lock:
            return verify_account(mt5, clean_login, clean_server, reset_halt)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True))
    def start_demo_bot(login: str, server: str) -> dict[str, Any]:
        """Start the in-bridge H4 trend-breakout demo trading bot for a verified DEMO account."""
        if not allow_demo_trading:
            return {"status": "trading_disabled", "message": "Restart the bridge with --allow-demo-trading to start the bot."}
        clean_login = login.strip()
        clean_server = server.strip()

        def verify_and_start(account):
            if account.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
                return {"status": "demo_only", "message": "The bot runs only on MT5 DEMO accounts."}
            current_sym = symbol_state["current"]
            current_strat = strategy_state["current"]
            info = _get_symbol_for_trading(mt5, current_sym)
            with backtest_store_lock:
                bt_store = load_backtest_store(resolved_backtest_store)
            bt_ok, bt_entry, bt_reason = _evaluate_saved_backtest(
                bt_store, _account_key(clean_server, clean_login), current_sym,
                info=info, now=now_fn(), strategy_id=current_strat,
            )
            if not bt_ok:
                strat_name = STRATEGY_NAME_BY_ID.get(current_strat, current_strat)
                return {
                    "status": "not_backtested",
                    "message": f"{current_sym} ({strat_name}) cannot start the bot: {bt_reason or 'Backtest verdict must be GREAT or GOOD.'}",
                }
            res = bot.start(clean_login, clean_server)
            if res.get("status") == "ok":
                verdict = bt_entry.get("verdict") if isinstance(bt_entry, dict) else VERDICT_FAILED
                if verdict == VERDICT_GOOD:
                    trial_state.update({
                        "active": True,
                        "startedAt": int(now_fn()),
                        "symbol": current_sym,
                        "strategyId": current_strat,
                    })
                    res["demoTrial"] = True
                    res["message"] = "Demo trial started (GOOD verdict: edge is thin and may be luck)."
                else:
                    trial_state.update({"active": False, "startedAt": None, "symbol": None, "strategyId": None})
            return res

        with terminal_lock:
            return verify_account(mt5, clean_login, clean_server, verify_and_start)

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False))
    def stop_demo_bot(login: str, server: str) -> dict[str, Any]:
        """Stop the in-bridge H4 trend-breakout demo trading bot."""
        clean_login = login.strip()
        clean_server = server.strip()
        with terminal_lock:
            return verify_account(mt5, clean_login, clean_server, lambda _account: bot.stop())

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True))
    def place_demo_order(login: str, server: str, side: str, request_id: str) -> dict[str, Any]:
        """Place a fixed 0.01 lot market order on a verified MT5 DEMO account with ATR SL/TP."""
        if not allow_demo_trading:
            return {"status": "trading_disabled", "message": "Restart the bridge with --allow-demo-trading to enable demo orders."}
        clean_login = login.strip()
        clean_server = server.strip()
        clean_req = request_id.strip() if isinstance(request_id, str) else ""
        if not clean_req or len(clean_req) > 64:
            return {"status": "invalid_request_id", "message": "A unique request_id (1-64 chars) is required."}
        if side not in ("Buy", "Sell"):
            return {"status": "invalid_side", "message": "Side must be Buy or Sell."}

        now = now_fn()
        with terminal_lock:
            return verify_account(
                mt5, clean_login, clean_server,
                lambda account: _execute_demo_order(
                    mt5, account,
                    clean_login=clean_login,
                    clean_server=clean_server,
                    side=side,
                    clean_req=clean_req,
                    resolved_demo_state=resolved_demo_state,
                    demo_state_lock=demo_state_lock,
                    demo_symbol=symbol_state["current"],
                    now=now,
                    news_provider=news_provider,
                    news_path=resolved_news_path,
                ),
            )

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True))
    def close_demo_position(login: str, server: str, ticket: int, request_id: str) -> dict[str, Any]:
        """Close an open MT5 DEMO position owned by this bot's magic number."""
        if not allow_demo_trading:
            return {"status": "trading_disabled", "message": "Restart the bridge with --allow-demo-trading to enable demo orders."}
        clean_login = login.strip()
        clean_server = server.strip()
        clean_req = request_id.strip() if isinstance(request_id, str) else ""
        if not clean_req or len(clean_req) > 64:
            return {"status": "invalid_request_id", "message": "A unique request_id (1-64 chars) is required."}
        if not isinstance(ticket, int) or isinstance(ticket, bool) or ticket <= 0:
            return {"status": "invalid_ticket", "message": "Position ticket must be a positive integer."}

        now = now_fn()
        with terminal_lock:
            return verify_account(
                mt5, clean_login, clean_server,
                lambda account: _execute_demo_close(
                    mt5, account,
                    clean_login=clean_login,
                    clean_server=clean_server,
                    ticket=ticket,
                    clean_req=clean_req,
                    resolved_demo_state=resolved_demo_state,
                    demo_state_lock=demo_state_lock,
                    now=now,
                ),
            )

    app = mcp.streamable_http_app()

    async def read_limited_body(receive, max_bytes: int) -> bytes | None:
        chunks = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return None
            chunk = message.get("body", b"")
            if chunk:
                if len(chunks) + len(chunk) > max_bytes:
                    raise OverflowError("Request body too large")
                chunks.extend(chunk)
            if not message.get("more_body", False):
                return bytes(chunks)

    async def run_custom_prompt(request_origin: str, number: str) -> str | None:
        assert prompt_fn is not None
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        cancelled = threading.Event()

        def worker() -> None:
            try:
                answer = prompt_fn(request_origin, number)
            except Exception as exc:
                if not cancelled.is_set():
                    loop.call_soon_threadsafe(lambda: future.done() or future.set_exception(exc))
                return
            if not cancelled.is_set():
                loop.call_soon_threadsafe(lambda: future.done() or future.set_result(answer))

        threading.Thread(target=worker, name="mt5-bridge-prompt", daemon=True).start()
        try:
            return await asyncio.wait_for(future, timeout=pair_timeout)
        except asyncio.TimeoutError:
            cancelled.set()
            return None
        finally:
            cancelled.set()

    async def handle_pair(scope, receive, send, headers, cors):
        nonlocal pair_pending, last_pair_attempt
        if scope["method"] == "OPTIONS":
            await Response(status_code=204, headers=cors)(scope, receive, send)
            return
        if scope["method"] != "POST":
            await Response(status_code=405, headers=cors)(scope, receive, send)
            return

        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                declared = int(content_length.decode("ascii"))
            except (UnicodeDecodeError, ValueError):
                await JSONResponse({"error": "Invalid Content-Length header."}, status_code=400, headers=cors)(scope, receive, send)
                return
            if declared < 0 or declared > MAX_PAIR_BODY_BYTES:
                await JSONResponse({"error": "Pairing request body is too large."}, status_code=413, headers=cors)(scope, receive, send)
                return

        try:
            body = await read_limited_body(receive, MAX_PAIR_BODY_BYTES)
        except OverflowError:
            await JSONResponse({"error": "Pairing request body is too large."}, status_code=413, headers=cors)(scope, receive, send)
            return
        if body is None:
            return

        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            await JSONResponse({"error": "Pairing request must be valid JSON."}, status_code=400, headers=cors)(scope, receive, send)
            return
        number = data.get("number") if isinstance(data, dict) and set(data.keys()) == {"number"} else None
        if not isinstance(number, str) or not re.fullmatch(r"[0-9]{4}", number):
            await JSONResponse({"error": "Pairing number must be exactly 4 digits."}, status_code=400, headers=cors)(scope, receive, send)
            return

        now = now_fn()
        with pair_state_lock:
            if pair_pending:
                await JSONResponse({"error": "A pairing request is already waiting in the bridge window."}, status_code=409, headers=cors)(scope, receive, send)
                return
            if last_pair_attempt is not None and (now - last_pair_attempt) < rate_limit_seconds:
                await JSONResponse({"error": "Too many pairing requests. Wait a moment and try again."}, status_code=429, headers=cors)(scope, receive, send)
                return
            pair_pending = True
            last_pair_attempt = now

        try:
            if prompt_fn is not None:
                answer = await run_custom_prompt(origin, number)
            else:
                answer = await stdin_prompter.prompt(origin, number, pair_timeout, allow_demo_trading=allow_demo_trading)
        finally:
            with pair_state_lock:
                pair_pending = False

        if answer is None:
            await JSONResponse({"error": "Pairing request timed out in the bridge window."}, status_code=408, headers=cors)(scope, receive, send)
            return
        if not isinstance(answer, str) or answer.strip().lower() != "y":
            await JSONResponse({"error": "Pairing request was denied."}, status_code=403, headers=cors)(scope, receive, send)
            return

        token = secrets.token_urlsafe(32)
        scope_value = SCOPE_DEMO_TRADING if allow_demo_trading else SCOPE_READ
        with store_lock:
            add_paired_token(resolved_store, origin, token, now_fn(), scope=scope_value)
        await JSONResponse({"token": token}, status_code=200, headers=cors)(scope, receive, send)

    async def guarded(scope, receive, send):
        if scope["type"] != "http":
            await app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        if headers.get(b"host") != host_header.encode() or headers.get(b"origin") != origin.encode():
            await Response(status_code=403)(scope, receive, send)
            return
        cors = {
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "authorization, content-type, mcp-protocol-version",
            "Access-Control-Allow-Private-Network": "true",
            "Cache-Control": "no-store",
            "Vary": "Origin",
        }
        if scope["path"] == PAIR_PATH:
            await handle_pair(scope, receive, send, headers, cors)
            return
        if scope["path"] != MCP_PATH:
            await Response(status_code=404, headers=cors)(scope, receive, send)
            return
        if scope["method"] == "OPTIONS":
            await Response(status_code=204, headers=cors)(scope, receive, send)
            return
        if scope["method"] != "POST":
            await Response(status_code=405, headers=cors)(scope, receive, send)
            return
        auth_header = headers.get(b"authorization", b"").decode("latin-1")
        with store_lock:
            valid = is_valid_token(resolved_store, origin, auth_header, now_fn(), required_scope=required_scope)
        if not valid:
            await JSONResponse({"error": "Unauthorized. Approve this browser in the bridge window."}, status_code=401, headers=cors)(scope, receive, send)
            return

        async def send_with_cors(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message["headers"], *[
                    (key.lower().encode(), value.encode()) for key, value in cors.items()
                ]]}
            await send(message)

        await app(scope, receive, send_with_cors)

    guarded._mcp = mcp  # type: ignore[attr-defined]
    guarded._bot = bot  # type: ignore[attr-defined]
    return guarded


def main():
    parser = argparse.ArgumentParser(description="Pipline Exness MT5 MCP bridge (read-only by default; optional demo-only trading)")
    parser.add_argument("--origin", help="Exact HTTPS origin shown in Pipline")
    parser.add_argument("--allow-demo-trading", action="store_true",
                        help="Allow REAL orders on MT5 DEMO accounts only (real/contest always refused)")
    parser.add_argument("--reset", action="store_true", help="Revoke all paired browsers and exit")
    args = parser.parse_args()
    if args.reset:
        removed = reset_paired(default_store_path())
        print("All paired browsers have been revoked." if removed else "No paired browsers were stored.", flush=True)
        return
    if not args.origin:
        parser.error("the following arguments are required: --origin")
    origin = args.origin.rstrip("/")
    parsed = urlsplit(origin)
    if parsed.scheme != "https" or not parsed.hostname or origin != f"https://{parsed.netloc}" or parsed.username:
        parser.error("Use the exact https:// website origin shown in Pipline.")

    import MetaTrader5 as mt5
    import uvicorn

    app = create_bridge(mt5, origin, allow_demo_trading=args.allow_demo_trading)
    mode_label = "DEMO TRADING ENABLED (real/contest refused)" if args.allow_demo_trading else "READ ONLY"
    print(f"\nPipline MT5 Bridge · {origin} · {mode_label}\n"
          "Ready for one-time browser pairing approval. Keep this window open.\n", flush=True)
    uvicorn.run(app, host=HOST, port=PORT, access_log=False)


if __name__ == "__main__":
    main()
