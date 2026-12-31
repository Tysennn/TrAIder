"""Run on the Windows PC where you are signed in to MetaTrader 5."""

import argparse
import math
import re
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Lock
from typing import Any
from urllib.parse import urlsplit


HOST = "127.0.0.1"
PORT = 8765
MCP_PATH = "/mcp"
PAIRS = ("EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD")
TIMEFRAMES = {"15M": "M15", "1H": "H1", "4H": "H4", "1D": "D1", "1W": "W1"}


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


def create_bridge(mt5, origin: str, code: str):
    from mcp.server.fastmcp import FastMCP
    from mcp.server.transport_security import TransportSecuritySettings
    from mcp.types import ToolAnnotations
    from starlette.responses import JSONResponse, Response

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
        if scope["path"] != MCP_PATH:
            await Response(status_code=404, headers=cors)(scope, receive, send)
            return
        if scope["method"] == "OPTIONS":
            await Response(status_code=204, headers=cors)(scope, receive, send)
            return
        if scope["method"] != "POST":
            await Response(status_code=405, headers=cors)(scope, receive, send)
            return
        if not secrets.compare_digest(headers.get(b"authorization", b""), f"Bearer {code}".encode()):
            await JSONResponse({"error": "Invalid pairing code."}, status_code=401, headers=cors)(scope, receive, send)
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
    parser.add_argument("--origin", required=True, help="Exact HTTPS origin shown in Pipline")
    args = parser.parse_args()
    origin = args.origin.rstrip("/")
    parsed = urlsplit(origin)
    if parsed.scheme != "https" or not parsed.hostname or origin != f"https://{parsed.netloc}" or parsed.username:
        parser.error("Use the exact https:// website origin shown in Pipline.")

    import MetaTrader5 as mt5
    import uvicorn

    code = secrets.token_urlsafe(24)
    app = create_bridge(mt5, origin, code)
    print(f"\nPipline MT5 Bridge · {origin}\nPairing code: {code}\n"
          "Paste the code only into your Pipline Connector. Keep this window open.\n", flush=True)
    uvicorn.run(app, host=HOST, port=PORT, access_log=False)


if __name__ == "__main__":
    main()
