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


HOST = "127.0.0.1"
PORT = 8765
MCP_PATH = "/mcp"
PAIR_PATH = "/pair"
MAX_PAIR_BODY_BYTES = 256
PAIR_TIMEOUT_SECONDS = 60.0
PAIR_RATE_LIMIT_SECONDS = 5.0
TOKEN_TTL_SECONDS = 30 * 24 * 60 * 60
PAIRS = ("EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD")
TIMEFRAMES = {"15M": "M15", "1H": "H1", "4H": "H4", "1D": "D1", "1W": "W1"}


def default_store_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    return base / "TrAIder" / "paired.json"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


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
            entries.append({
                "hash": item["hash"],
                "origin": item["origin"],
                "expiresAt": float(item["expiresAt"]),
            })
    return entries


def save_paired(store_path: Path, entries: list[dict[str, Any]]) -> None:
    store_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(entries, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix="paired-", suffix=".tmp", dir=str(store_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, store_path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def reset_paired(store_path: Path) -> bool:
    try:
        store_path.unlink()
        return True
    except FileNotFoundError:
        return False


def add_paired_token(store_path: Path, origin: str, token: str, now: float, ttl: float = TOKEN_TTL_SECONDS) -> None:
    entries = [item for item in load_paired(store_path) if item["expiresAt"] > now]
    entries.append({"hash": hash_token(token), "origin": origin, "expiresAt": now + ttl})
    save_paired(store_path, entries)


def is_valid_token(store_path: Path, origin: str, auth_header: str, now: float) -> bool:
    if not auth_header.startswith("Bearer "):
        return False
    token = auth_header[7:]
    if not token:
        return False
    presented_hash = hash_token(token)
    matched = False
    for item in load_paired(store_path):
        if item["origin"] == origin and item["expiresAt"] > now:
            if secrets.compare_digest(item["hash"], presented_hash):
                matched = True
    return matched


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

    async def prompt(self, origin: str, number: str, timeout: float) -> str | None:
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        token = object()
        with self._lock:
            self._ensure_started()
            self._active = (token, loop, future)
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

    base, quote = pair.split("/")
    stem = base + quote
    symbols = mt5.symbols_get(group=f"{stem}*")
    candidates = [symbol for symbol in (symbols or ()) if symbol.currency_base == base
                  and symbol.currency_profit == quote]
    if not candidates:
        return {"performance": performance, "market": None}
    symbol = min(candidates, key=lambda item: (item.name != stem, not item.visible, len(item.name), item.name))
    if not symbol.visible and not mt5.symbol_select(symbol.name, True):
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


def create_bridge(
    mt5,
    origin: str,
    *,
    store_path: Path | None = None,
    prompt_fn: Callable[[str, str], str] | None = None,
    pair_timeout: float = PAIR_TIMEOUT_SECONDS,
    rate_limit_seconds: float = PAIR_RATE_LIMIT_SECONDS,
    now_fn: Callable[[], float] = time.time,
):
    from mcp.server.fastmcp import FastMCP
    from mcp.server.transport_security import TransportSecuritySettings
    from mcp.types import ToolAnnotations
    from starlette.responses import JSONResponse, Response

    resolved_store = store_path if store_path is not None else default_store_path()
    store_lock = Lock()
    pair_state_lock = Lock()
    pair_pending = False
    last_pair_attempt: float | None = None
    stdin_prompter = _StdinPrompter()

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

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def verify_mt5_account(login: str, server: str) -> dict[str, Any]:
        """Confirm the requested Exness login and server match an online MT5 terminal."""
        with terminal_lock:
            return verify_account(mt5, login.strip(), server.strip())

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def get_mt5_overview(login: str, server: str, pair: str, period: str) -> dict[str, Any]:
        """Read recent price bars and account-wide closed-position totals from the verified MT5 account."""
        if pair not in PAIRS or period not in TIMEFRAMES:
            return {"status": "invalid_market"}
        with terminal_lock:
            return verify_account(mt5, login.strip(), server.strip(),
                                  lambda account: read_overview(mt5, account, pair, period))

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
                answer = await stdin_prompter.prompt(origin, number, pair_timeout)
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
        with store_lock:
            add_paired_token(resolved_store, origin, token, now_fn())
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
            valid = is_valid_token(resolved_store, origin, auth_header, now_fn())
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

    return guarded


def main():
    parser = argparse.ArgumentParser(description="Pipline read-only Exness MT5 MCP bridge")
    parser.add_argument("--origin", help="Exact HTTPS origin shown in Pipline")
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

    app = create_bridge(mt5, origin)
    print(f"\nPipline MT5 Bridge · {origin}\n"
          "Ready for one-time browser pairing approval. Keep this window open.\n", flush=True)
    uvicorn.run(app, host=HOST, port=PORT, access_log=False)


if __name__ == "__main__":
    main()
