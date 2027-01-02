import asyncio
import hashlib
import json
import os
import runpy
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as Row


BRIDGE_PATH = Path(__file__).resolve().parents[1] / "public" / "mt5-bridge.py"
bridge = runpy.run_path(str(BRIDGE_PATH))
ORIGIN = "https://traider.example"
HOST = "127.0.0.1:8765"


async def asgi_request(app, method, path, *, host=HOST, origin=ORIGIN, headers=None, body=b""):
    raw_headers = [
        (b"host", host.encode()),
        (b"origin", origin.encode()),
        (b"content-length", str(len(body)).encode()),
    ]
    for key, value in (headers or {}).items():
        raw_headers.append((key.lower().encode(), value.encode()))
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    status = None
    response_headers = {}
    chunks = bytearray()

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
            for key, value in message.get("headers", []):
                response_headers[key.decode("latin-1").lower()] = value.decode("latin-1")
        elif message["type"] == "http.response.body":
            chunks.extend(message.get("body", b""))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": raw_headers,
    }
    await app(scope, receive, send)
    return status, response_headers, bytes(chunks)


def fake_mt5():
    return Row(
        initialize=lambda **_: True,
        shutdown=lambda: None,
        terminal_info=lambda: Row(connected=True),
        account_info=lambda: None,
        ACCOUNT_TRADE_MODE_DEMO=0,
        ACCOUNT_TRADE_MODE_REAL=2,
    )


def deal(ticket, position, direction, entry, size, profit=0, commission=0, swap=0, fee=0):
    return Row(ticket=ticket, time_msc=ticket, type=direction, entry=entry,
               position_id=position, volume=size, profit=profit,
               commission=commission, swap=swap, fee=fee)


class TradeTotalsTests(unittest.TestCase):
    def test_net_totals_with_partial_closes_and_account_operations(self):
        deals = [
            deal(1, 10, 0, 0, .3, commission=-2),
            deal(2, 10, 1, 1, .1, profit=25, commission=-1),
            deal(3, 10, 1, 1, .2, profit=75, commission=-2, swap=-3, fee=-1),
            deal(4, 20, 1, 0, .5, commission=-2),
            deal(5, 20, 0, 3, .5, profit=-34),
            deal(6, 30, 0, 0, .4),
            deal(7, 30, 1, 1, .1, profit=900),  # still open
            deal(8, 0, 2, 0, 0, profit=5000),  # deposit
            deal(9, 40, 1, 1, .9, profit=300),  # missing entry
            deal(10, 50, 0, 0, .1, commission=-1),
            deal(11, 50, 1, 1, .1, profit=1),  # break-even is not a win
        ]
        totals = bridge["summarize_deals"](list(reversed(deals)), 2)
        self.assertEqual(totals, {"closed": 3, "wins": 1, "earned": 55.0, "highest": 91.0})

    def test_empty_and_losing_accounts_do_not_invent_wins(self):
        self.assertEqual(bridge["summarize_deals"]([], 2),
                         {"closed": 0, "wins": 0, "earned": 0.0, "highest": None})
        deals = [deal(1, 10, 0, 0, .1), deal(2, 10, 1, 1, .1, profit=-5)]
        self.assertEqual(bridge["summarize_deals"](deals, 2),
                         {"closed": 1, "wins": 0, "earned": -5.0, "highest": None})

    def test_reversal_uses_the_complete_mt5_position_lifecycle(self):
        deals = [deal(1, 10, 0, 0, 1), deal(2, 10, 1, 2, 2, profit=-50),
                 deal(3, 10, 0, 1, 1, profit=60)]
        self.assertEqual(bridge["summarize_deals"](deals, 2),
                         {"closed": 1, "wins": 1, "earned": 10.0, "highest": 10.0})


class MarketOverviewTests(unittest.TestCase):
    def test_broker_suffix_and_actual_bar_timestamps(self):
        symbol = Row(name="EURUSDm", currency_base="EUR", currency_profit="USD", visible=True, digits=5)
        latest = {"time": 1700000900, "open": 1.1, "high": 1.11, "low": 1.09,
                  "close": 1.105, "tick_volume": 48}

        def rates(name, timeframe, start, count):
            self.assertEqual((name, timeframe, start, count), ("EURUSDm", 15, 0, 53))
            return [latest, {**latest, "time": 1700000000}]

        terminal = Row(TIMEFRAME_M15=15, history_deals_get=lambda *_: (),
                       symbols_get=lambda **_: [symbol],
                       symbol_info_tick=lambda *_: Row(bid=1.1049, ask=1.1051),
                       copy_rates_from_pos=rates)
        data = bridge["read_overview"](terminal, Row(currency="USD", currency_digits=2), "EUR/USD", "15M")
        self.assertEqual(data["performance"]["currency"], "USD")
        self.assertEqual(data["market"]["symbol"], "EURUSDm")
        self.assertEqual(data["market"]["bidAsk"], {"bid": 1.1049, "ask": 1.1051})
        self.assertEqual(data["market"]["candles"][-1]["time"], latest["time"])

    def test_failed_reads_are_not_reported_as_zero(self):
        terminal = Row(history_deals_get=lambda *_: None, symbols_get=lambda **_: None)
        data = bridge["read_overview"](terminal, Row(currency="USD", currency_digits=2), "EUR/USD", "1H")
        self.assertEqual(data, {"performance": None, "market": None})


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "paired.json"
        self.now = 1_700_000_000.0

    def tearDown(self):
        self.tmp.cleanup()

    def make_app(self, **kwargs):
        return bridge["create_bridge"](
            fake_mt5(),
            ORIGIN,
            store_path=self.store,
            now_fn=lambda: self.now,
            rate_limit_seconds=kwargs.pop("rate_limit_seconds", 5.0),
            **kwargs,
        )

    def test_approve_stores_hash_only_and_accepts_token_on_mcp(self):
        seen = []

        def prompt(origin, number):
            seen.append((origin, number))
            return "y\n"

        app = self.make_app(prompt_fn=prompt)
        status, headers, body = asyncio.run(asgi_request(
            app, "POST", "/pair",
            headers={"content-type": "application/json"},
            body=json.dumps({"number": "4821"}).encode(),
        ))
        self.assertEqual(status, 200)
        self.assertEqual(headers["access-control-allow-origin"], ORIGIN)
        self.assertEqual(headers["access-control-allow-private-network"], "true")
        self.assertEqual(seen, [(ORIGIN, "4821")])

        token = json.loads(body)["token"]
        self.assertTrue(len(token) >= 32)

        raw_store = self.store.read_text(encoding="utf-8")
        self.assertNotIn(token, raw_store)
        entries = json.loads(raw_store)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["origin"], ORIGIN)
        self.assertEqual(entries[0]["hash"], hashlib.sha256(token.encode("utf-8")).hexdigest())
        self.assertEqual(entries[0]["expiresAt"], self.now + 30 * 24 * 60 * 60)

        # Valid token passes auth on /mcp (check auth passes even without entering FastMCP lifespan).
        self.assertTrue(bridge["is_valid_token"](self.store, ORIGIN, f"Bearer {token}", self.now))

    def test_deny_rejects_without_storing_token(self):
        for answer in ("n", "no", "yes", ""):
            with self.subTest(answer=answer):
                app = self.make_app(prompt_fn=lambda _o, _n, a=answer: a)
                status, _headers, _body = asyncio.run(asgi_request(
                    app, "POST", "/pair",
                    headers={"content-type": "application/json"},
                    body=b'{"number":"1234"}',
                ))
                self.assertEqual(status, 403)
                self.assertFalse(self.store.exists())

    def test_timeout_and_late_keypress_do_not_approve_later_request(self):
        release = threading.Event()
        calls = 0

        def prompt(_origin, _number):
            nonlocal calls
            calls += 1
            if calls == 1:
                release.wait(timeout=2.0)
                return "y"
            return "n"

        app = self.make_app(prompt_fn=prompt, pair_timeout=0.08, rate_limit_seconds=0.0)
        status1, _h1, _b1 = asyncio.run(asgi_request(
            app, "POST", "/pair",
            headers={"content-type": "application/json"},
            body=b'{"number":"1111"}',
        ))
        self.assertEqual(status1, 408)
        self.assertFalse(self.store.exists())

        # Release late "y" from the first request right as the second request runs.
        release.set()
        status2, _h2, _b2 = asyncio.run(asgi_request(
            app, "POST", "/pair",
            headers={"content-type": "application/json"},
            body=b'{"number":"2222"}',
        ))
        self.assertEqual(status2, 403)
        self.assertFalse(self.store.exists())

    def test_concurrent_pending_request_and_rate_limit(self):
        gate = threading.Event()

        def slow_prompt(_origin, _number):
            gate.wait(timeout=2.0)
            return "n"

        async def run():
            app = self.make_app(prompt_fn=slow_prompt, pair_timeout=2.0, rate_limit_seconds=10.0)
            first = asyncio.create_task(asgi_request(
                app, "POST", "/pair",
                headers={"content-type": "application/json"},
                body=b'{"number":"1234"}',
            ))
            await asyncio.sleep(0.05)
            second = await asgi_request(
                app, "POST", "/pair",
                headers={"content-type": "application/json"},
                body=b'{"number":"5678"}',
            )
            gate.set()
            first_result = await first
            third = await asgi_request(
                app, "POST", "/pair",
                headers={"content-type": "application/json"},
                body=b'{"number":"9999"}',
            )
            return first_result[0], second[0], third[0]

        first_status, second_status, third_status = asyncio.run(run())
        self.assertEqual(first_status, 403)
        self.assertEqual(second_status, 409)
        self.assertEqual(third_status, 429)

    def test_wrong_origin_wrong_host_and_preflight(self):
        app = self.make_app(prompt_fn=lambda _o, _n: "y")

        status, headers, _body = asyncio.run(asgi_request(app, "OPTIONS", "/pair"))
        self.assertEqual(status, 204)
        self.assertEqual(headers["access-control-allow-origin"], ORIGIN)
        self.assertIn("POST", headers["access-control-allow-methods"])
        self.assertEqual(headers["access-control-allow-private-network"], "true")

        for path in ("/pair", "/mcp"):
            s_origin, _, _ = asyncio.run(asgi_request(
                app, "POST", path, origin="https://evil.example", body=b'{"number":"1234"}',
            ))
            self.assertEqual(s_origin, 403)
            s_host, _, _ = asyncio.run(asgi_request(
                app, "POST", path, host="evil.example:8765", body=b'{"number":"1234"}',
            ))
            self.assertEqual(s_host, 403)

    def test_pair_body_validation_and_size_limit(self):
        app = self.make_app(prompt_fn=lambda _o, _n: "y")
        for bad_body in (b"not json", b'{"number":"123"}', b'{"number":"12ab"}', b'{"number":1234}', b'{"number":"1234","extra":1}'):
            with self.subTest(body=bad_body):
                status, _, _ = asyncio.run(asgi_request(app, "POST", "/pair", body=bad_body))
                self.assertEqual(status, 400)

        oversized = b'{"number":"1234","pad":"' + (b"x" * 300) + b'"}'
        status, _, _ = asyncio.run(asgi_request(app, "POST", "/pair", body=oversized))
        self.assertEqual(status, 413)

    def test_mcp_rejects_missing_wrong_wrong_origin_and_expired_tokens(self):
        token = "valid-test-token-value"
        bridge["add_paired_token"](self.store, ORIGIN, token, self.now, ttl=10.0)
        app = self.make_app(prompt_fn=lambda _o, _n: "n")

        # Missing token
        s1, _, _ = asyncio.run(asgi_request(app, "POST", "/mcp", body=b"{}"))
        self.assertEqual(s1, 401)
        # Wrong token
        s2, _, _ = asyncio.run(asgi_request(
            app, "POST", "/mcp", headers={"authorization": "Bearer wrong-token"}, body=b"{}",
        ))
        self.assertEqual(s2, 401)
        # Wrong origin stored for token
        other_token = "other-origin-token"
        bridge["add_paired_token"](self.store, "https://other.example", other_token, self.now, ttl=100.0)
        s3, _, _ = asyncio.run(asgi_request(
            app, "POST", "/mcp", headers={"authorization": f"Bearer {other_token}"}, body=b"{}",
        ))
        self.assertEqual(s3, 401)
        # Expired token
        self.now += 11.0
        s4, _, _ = asyncio.run(asgi_request(
            app, "POST", "/mcp", headers={"authorization": f"Bearer {token}"}, body=b"{}",
        ))
        self.assertEqual(s4, 401)

    def test_reset_flag_revokes_all_paired_browsers(self):
        local_app_data = Path(self.tmp.name) / "LocalAppData"
        paired_file = local_app_data / "TrAIder" / "paired.json"
        bridge["add_paired_token"](paired_file, ORIGIN, "tok-1", self.now)
        self.assertTrue(paired_file.exists())

        env = {**os.environ, "LOCALAPPDATA": str(local_app_data)}
        proc = subprocess.run(
            [sys.executable, str(BRIDGE_PATH), "--reset"],
            env=env, capture_output=True, text=True, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(paired_file.exists())

    def test_read_only_token_rejected_when_demo_trading_enabled(self):
        ro_token = "read-only-token-value"
        bridge["add_paired_token"](self.store, ORIGIN, ro_token, self.now, scope="read")
        app = self.make_app(allow_demo_trading=True, prompt_fn=lambda _o, _n: "y")

        status, _h, _b = asyncio.run(asgi_request(
            app, "POST", "/mcp", headers={"authorization": f"Bearer {ro_token}"}, body=b"{}",
        ))
        self.assertEqual(status, 401)

        pair_status, _h2, pair_body = asyncio.run(asgi_request(
            app, "POST", "/pair",
            headers={"content-type": "application/json"},
            body=b'{"number":"5678"}',
        ))
        self.assertEqual(pair_status, 200)
        new_token = json.loads(pair_body)["token"]
        self.assertTrue(bridge["is_valid_token"](self.store, ORIGIN, f"Bearer {new_token}", self.now, required_scope="demo_trading"))
        self.assertFalse(bridge["is_valid_token"](self.store, ORIGIN, f"Bearer {ro_token}", self.now, required_scope="demo_trading"))


def make_rates(base=1.1000, step=0.0005, count=20, start_time=1_700_000_000):
    bars = []
    for i in range(count):
        open_p = base + (i * 0.00005)
        bars.append({
            "time": start_time + i * 900,
            "open": open_p,
            "high": open_p + step,
            "low": open_p - step,
            "close": open_p + 0.0001,
            "tick_volume": 100 + i,
        })
    return bars


class FakeMt5:
    ACCOUNT_TRADE_MODE_DEMO = 0
    ACCOUNT_TRADE_MODE_REAL = 2
    ACCOUNT_TRADE_MODE_CONTEST = 1
    TRADE_ACTION_DEAL = 1
    ORDER_TYPE_BUY = 0
    ORDER_TYPE_SELL = 1
    ORDER_TIME_GTC = 0
    ORDER_FILLING_FOK = 0
    ORDER_FILLING_IOC = 1
    ORDER_FILLING_RETURN = 2
    TRADE_RETCODE_DONE = 10009
    TRADE_RETCODE_PLACED = 10008
    TIMEFRAME_M15 = 15
    TIMEFRAME_H1 = 16385
    TIMEFRAME_H4 = 16388

    def __init__(self, *, trade_mode=0, equity=10000.0, balance=10000.0,
                 bid=1.10000, ask=1.10010, stops_level=10, freeze_level=0,
                 tick_value=1.0, tick_size=0.00001, volume_min=0.01, volume_max=100.0,
                 volume_step=0.01, positions=None, deals=None,
                 rates=None, h4_rates=None, h1_rates=None, check_retcode=0, send_retcode=10009, send_comment="ok",
                 trade_allowed=True):
        self.trade_mode = trade_mode
        self.equity = equity
        self.balance = balance
        self.bid = bid
        self.ask = ask
        self.stops_level = stops_level
        self.freeze_level = freeze_level
        self.tick_value = tick_value
        self.tick_size = tick_size
        self.volume_min = volume_min
        self.volume_max = volume_max
        self.volume_step = volume_step
        self.positions = list(positions or [])
        self.deals = list(deals or [])
        self.rates = make_rates() if rates is None else rates
        self.h4_rates = h4_rates
        self.h1_rates = h1_rates
        self.check_retcode = check_retcode
        self.send_retcode = send_retcode
        self.send_comment = send_comment
        self.trade_allowed = trade_allowed
        self.check_calls = []
        self.send_calls = []

    def initialize(self, **_):
        return True

    def shutdown(self):
        return None

    def terminal_info(self):
        return Row(connected=True, trade_allowed=self.trade_allowed)

    def account_info(self):
        return Row(
            login=12345678,
            server="Exness-MT5Trial",
            company="Exness Technologies Ltd",
            trade_mode=self.trade_mode,
            currency="USD",
            currency_digits=2,
            equity=self.equity,
            balance=self.balance,
        )

    def symbol_info(self, name):
        if name != "EURUSDm":
            return None
        return Row(
            name=name,
            visible=True,
            digits=5,
            point=0.00001,
            trade_stops_level=self.stops_level,
            trade_freeze_level=self.freeze_level,
            trade_tick_value=self.tick_value,
            trade_tick_size=self.tick_size,
            volume_min=self.volume_min,
            volume_max=self.volume_max,
            volume_step=self.volume_step,
            filling_mode=2,
        )

    def symbol_select(self, *_):
        return True

    def symbol_info_tick(self, _name):
        return Row(bid=self.bid, ask=self.ask)

    def copy_rates_from_pos(self, _symbol, timeframe=None, *_):
        if timeframe == self.TIMEFRAME_H4 and self.h4_rates is not None:
            return self.h4_rates
        if timeframe == self.TIMEFRAME_H1 and self.h1_rates is not None:
            return self.h1_rates
        return self.rates

    def positions_get(self, ticket=None):
        if ticket is not None:
            return [p for p in self.positions if p.ticket == ticket]
        return list(self.positions)

    def history_deals_get(self, *_):
        return list(self.deals)

    def order_check(self, request):
        self.check_calls.append(request)
        return Row(retcode=self.check_retcode, comment="checked")

    def order_send(self, request):
        self.send_calls.append(request)
        return Row(
            retcode=self.send_retcode,
            order=9001,
            deal=8001,
            price=request["price"],
            volume=request["volume"],
            comment=self.send_comment,
        )


def call_mcp_tool(guarded_app, name, args):
    mcp = guarded_app._mcp
    tool = mcp._tool_manager.get_tool(name)
    return tool.fn(**args)


class DemoTradingTests(unittest.TestCase):
    LOGIN = "12345678"
    SERVER = "Exness-MT5Trial"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "paired.json"
        self.demo_state = Path(self.tmp.name) / "demo-state.json"
        # Wednesday 2025-01-08 10:00:00 UTC (inside 08:00-17:00 UTC session).
        self.now = 1_736_330_400.0

    def tearDown(self):
        self.tmp.cleanup()

    def clear_news(self, now):
        return {"updatedAt": now, "events": []}

    def make_bridge(self, mt5, *, allow_demo_trading=True, news_provider="clear"):
        provider = self.clear_news if news_provider == "clear" else news_provider
        return bridge["create_bridge"](
            mt5,
            ORIGIN,
            allow_demo_trading=allow_demo_trading,
            store_path=self.store,
            demo_state_path=self.demo_state,
            news_provider=provider,
            now_fn=lambda: self.now,
        )

    def test_refuses_when_demo_trading_flag_is_off(self):
        mt5 = FakeMt5()
        app = self.make_bridge(mt5, allow_demo_trading=False)
        res = call_mcp_tool(app, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "r1"})
        self.assertEqual(res["status"], "trading_disabled")
        self.assertEqual(mt5.send_calls, [])

    def test_refuses_real_and_contest_accounts(self):
        for mode in (FakeMt5.ACCOUNT_TRADE_MODE_REAL, FakeMt5.ACCOUNT_TRADE_MODE_CONTEST):
            with self.subTest(mode=mode):
                mt5 = FakeMt5(trade_mode=mode)
                app = self.make_bridge(mt5)
                res = call_mcp_tool(app, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": f"r-{mode}"})
                self.assertIn(res["status"], ("demo_only", "unsupported_mode"))
                self.assertEqual(mt5.send_calls, [])

    def test_places_order_with_atr_sl_tp_and_checks_before_send(self):
        mt5 = FakeMt5(stops_level=20)
        app = self.make_bridge(mt5)
        res = call_mcp_tool(app, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "req-ok"})
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(mt5.check_calls), 1)
        self.assertEqual(len(mt5.send_calls), 1)
        req = mt5.send_calls[0]
        self.assertEqual(req["symbol"], "EURUSDm")
        self.assertGreaterEqual(req["volume"], 0.01)
        self.assertLessEqual(req["volume"], 0.10)
        self.assertEqual(req["magic"], bridge["BOT_MAGIC"])
        self.assertLess(req["sl"], req["price"])
        self.assertGreater(req["tp"], req["price"])

    def test_duplicate_request_id_is_ignored(self):
        mt5 = FakeMt5()
        app = self.make_bridge(mt5)
        first = call_mcp_tool(app, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "dup-1"})
        second = call_mcp_tool(app, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "dup-1"})
        self.assertEqual(first["status"], "ok")
        self.assertEqual(second["status"], "duplicate_request")
        self.assertEqual(len(mt5.send_calls), 1)

    def test_blocked_switch_enforced_by_bridge(self):
        mt5 = FakeMt5()
        app = self.make_bridge(mt5)
        set_res = call_mcp_tool(app, "set_demo_orders_blocked", {"login": self.LOGIN, "server": self.SERVER, "blocked": True})
        self.assertEqual(set_res["status"], "ok")
        self.assertTrue(set_res["blocked"])
        order_res = call_mcp_tool(app, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Sell", "request_id": "blk-1"})
        self.assertEqual(order_res["status"], "orders_blocked")
        self.assertEqual(mt5.send_calls, [])

    def test_enforces_open_position_and_daily_trade_limits_across_restart(self):
        open_pos = Row(ticket=501, symbol="EURUSDm", type=0, volume=0.01, price_open=1.1, price_current=1.1002,
                       sl=1.098, tp=1.104, profit=2.0, swap=0.0, time=1700000000, magic=bridge["BOT_MAGIC"])
        mt5_open = FakeMt5(positions=[open_pos])
        app_open = self.make_bridge(mt5_open)
        res_open = call_mcp_tool(app_open, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "pos-lim"})
        self.assertEqual(res_open["status"], "position_limit")

        # 2 trades today persisted across a fresh bridge instance (restart simulation).
        mt5 = FakeMt5()
        app1 = self.make_bridge(mt5)
        for i in range(2):
            r = call_mcp_tool(app1, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": f"day-{i}"})
            self.assertEqual(r["status"], "ok")
        app2 = self.make_bridge(mt5)
        r3 = call_mcp_tool(app2, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "day-2"})
        self.assertEqual(r3["status"], "daily_trade_limit")

    def test_enforces_daily_loss_and_peak_drawdown_halt_with_manual_reset(self):
        mt5_start = FakeMt5(equity=10000.0)
        app1 = self.make_bridge(mt5_start)
        call_mcp_tool(app1, "get_demo_trading_state", {"login": self.LOGIN, "server": self.SERVER})

        # Simulate restart with 3.5% equity drawdown.
        mt5_down = FakeMt5(equity=9650.0)
        app2 = self.make_bridge(mt5_down)
        res = call_mcp_tool(app2, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "loss-1"})
        self.assertEqual(res["status"], "daily_loss_limit")
        self.assertEqual(mt5_down.send_calls, [])

        # 10%+ drop from peak equity halts until manually reset.
        mt5_dd = FakeMt5(equity=8900.0)
        app3 = self.make_bridge(mt5_dd)
        res_dd = call_mcp_tool(app3, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "dd-1"})
        self.assertEqual(res_dd["status"], "peak_drawdown_halt")

        reset = call_mcp_tool(app3, "reset_demo_drawdown_halt", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(reset["status"], "ok")
        self.assertFalse(reset["haltedByDrawdown"])

    def test_news_blackout_and_unavailable_news_fail_closed(self):
        mt5 = FakeMt5()
        # High-impact USD news 15 minutes from now.
        app_news = self.make_bridge(
            mt5,
            news_provider=lambda now: {"updatedAt": now, "events": [{"currency": "USD", "impact": "high", "time": now + 900, "title": "US CPI"}]},
        )
        res_news = call_mcp_tool(app_news, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "n1"})
        self.assertEqual(res_news["status"], "news_blocked")

        # Unavailable news fails closed (use an isolated missing news file path).
        missing_news = Path(self.tmp.name) / "missing-news.json"
        app_missing = bridge["create_bridge"](
            mt5,
            ORIGIN,
            allow_demo_trading=True,
            store_path=self.store,
            demo_state_path=self.demo_state,
            news_provider=None,
            news_path=missing_news,
            now_fn=lambda: self.now,
        )
        res_missing = call_mcp_tool(app_missing, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "n2"})
        self.assertEqual(res_missing["status"], "news_blocked")
        self.assertEqual(mt5.send_calls, [])

    def test_enforces_spread_and_risk_at_stop_limits(self):
        mt5_wide = FakeMt5(bid=1.10000, ask=1.10025)  # 25 points > 20 max
        app_wide = self.make_bridge(mt5_wide)
        self.assertEqual(
            call_mcp_tool(app_wide, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "spr-1"})["status"],
            "spread_too_wide",
        )

        # Tiny equity on a fresh state makes min lot (0.01) ATR stop exceed 1% equity risk.
        self.demo_state.unlink(missing_ok=True)
        mt5_risk = FakeMt5(equity=5.0)
        app_risk = self.make_bridge(mt5_risk)
        self.assertEqual(
            call_mcp_tool(app_risk, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "rsk-1"})["status"],
            "risk_limit_exceeded",
        )

    def test_order_check_failure_aborts_send_and_handles_retcode(self):
        mt5_check = FakeMt5(check_retcode=10019)
        app_check = self.make_bridge(mt5_check)
        res_check = call_mcp_tool(app_check, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "chk-1"})
        self.assertEqual(res_check["status"], "order_check_failed")
        self.assertEqual(res_check["retcode"], 10019)
        self.assertEqual(mt5_check.send_calls, [])

        mt5_send = FakeMt5(send_retcode=10018, send_comment="closed")
        app_send = self.make_bridge(mt5_send)
        res_send = call_mcp_tool(app_send, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "snd-1"})
        self.assertEqual(res_send["status"], "order_failed")
        self.assertEqual(res_send["retcode"], 10018)

    def test_close_demo_position_checks_magic_number(self):
        foreign_pos = Row(ticket=777, symbol="EURUSDm", type=0, volume=0.01, magic=999999)
        bot_pos = Row(ticket=888, symbol="EURUSDm", type=0, volume=0.01, magic=bridge["BOT_MAGIC"])
        mt5 = FakeMt5(positions=[foreign_pos, bot_pos])
        app = self.make_bridge(mt5)

        refused = call_mcp_tool(app, "close_demo_position", {"login": self.LOGIN, "server": self.SERVER, "ticket": 777, "request_id": "cl-1"})
        self.assertEqual(refused["status"], "unmanaged_position")
        self.assertEqual(mt5.send_calls, [])

        closed = call_mcp_tool(app, "close_demo_position", {"login": self.LOGIN, "server": self.SERVER, "ticket": 888, "request_id": "cl-2"})
        self.assertEqual(closed["status"], "ok")
        self.assertEqual(closed["ticket"], 888)
        self.assertEqual(len(mt5.send_calls), 1)
        self.assertEqual(mt5.send_calls[0]["position"], 888)

    def test_earnings_and_decision_log_separate_account_bot_and_open_pnl(self):
        deals = [
            # Deposit (excluded)
            Row(ticket=1, time=100, time_msc=100000, type=2, entry=0, position_id=0, volume=0, profit=5000, commission=0, swap=0, fee=0, magic=0, reason=0, symbol="", price=0),
            # Bot position (closed by SL, negative loss incl. commission/swap/fee)
            Row(ticket=2, time=200, time_msc=200000, type=0, entry=0, position_id=10, volume=0.01, profit=0, commission=-0.5, swap=0, fee=0, magic=bridge["BOT_MAGIC"], reason=3, symbol="EURUSDm", price=1.1001),
            Row(ticket=3, time=300, time_msc=300000, type=1, entry=1, position_id=10, volume=0.01, profit=-10.0, commission=-0.5, swap=-0.25, fee=-0.1, magic=bridge["BOT_MAGIC"], reason=4, symbol="EURUSDm", price=1.0991),
            # Manual/phone position (closed on phone)
            Row(ticket=4, time=400, time_msc=400000, type=0, entry=0, position_id=20, volume=0.01, profit=0, commission=0, swap=0, fee=0, magic=0, reason=1, symbol="EURUSDm", price=1.1000),
            Row(ticket=5, time=500, time_msc=500000, type=1, entry=1, position_id=20, volume=0.01, profit=25.0, commission=-1.0, swap=0, fee=0, magic=0, reason=1, symbol="EURUSDm", price=1.1025),
        ]
        open_pos = Row(ticket=99, symbol="EURUSDm", type=0, volume=0.01, price_open=1.1, price_current=1.099,
                       sl=1.095, tp=1.105, profit=-3.5, swap=-0.5, time=600, magic=bridge["BOT_MAGIC"])
        mt5 = FakeMt5(deals=deals, positions=[open_pos])
        app = self.make_bridge(mt5)
        state = call_mcp_tool(app, "get_demo_trading_state", {"login": self.LOGIN, "server": self.SERVER})

        earnings = state["earnings"]
        self.assertEqual(earnings["closedBot"], -11.35)
        self.assertEqual(earnings["closedAccount"], 12.65)
        self.assertEqual(earnings["openTotal"], -4.0)

        events = [item["event"] for item in state["decisionLog"]]
        self.assertIn("Closed (phone)", events)
        self.assertIn("Closed (stop-loss)", events)
        self.assertIn("Bot opened", events)
        self.assertIn("Opened", events)


def make_h4_trend_rates(direction: str, count: int = 230, end_time: int = 1_736_316_000):
    """Build >= 205 closed H4 candles establishing EMA 50 > EMA 200 (Buy) or < (Sell)."""
    step_s = 4 * 3600
    start_time = end_time - (count - 1) * step_s
    bars = []
    for i in range(count):
        if direction == "Buy":
            open_p = 1.05000 + i * 0.00025
            close_p = open_p + 0.00020
        else:
            open_p = 1.15000 - i * 0.00025
            close_p = open_p - 0.00020
        bars.append({
            "time": start_time + i * step_s,
            "open": open_p,
            "high": max(open_p, close_p) + 0.00010,
            "low": min(open_p, close_p) - 0.00010,
            "close": close_p,
            "tick_volume": 500,
        })
    return bars


def make_h1_breakout_rates(direction: str, count: int = 35, end_time: int = 1_736_326_800):
    """Build >= 25 closed H1 candles whose final bar breaks the previous 20-bar high/low and opposite 10-bar low/high."""
    step_s = 3600
    start_time = end_time - (count - 1) * step_s
    bars = []
    for i in range(count - 1):
        open_p = 1.10000
        close_p = 1.10010 if i % 2 == 0 else 1.09990
        bars.append({
            "time": start_time + i * step_s,
            "open": open_p,
            "high": 1.10040,
            "low": 1.09960,
            "close": close_p,
            "tick_volume": 200,
        })
    if direction == "Buy":
        bars.append({"time": end_time, "open": 1.10010, "high": 1.10160, "low": 1.10000, "close": 1.10150, "tick_volume": 400})
    else:
        bars.append({"time": end_time, "open": 1.09990, "high": 1.10000, "low": 1.09840, "close": 1.09850, "tick_volume": 400})
    return bars


class DemoBotTests(unittest.TestCase):
    LOGIN = "12345678"
    SERVER = "Exness-MT5Trial"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "paired.json"
        self.demo_state = Path(self.tmp.name) / "demo-state.json"
        # Wednesday 2025-01-08 09:00:00Z open H1 bar -> closes 10:00:00Z
        self.latest_h1 = 1_736_326_800
        self.latest_h4 = 1_736_316_000
        self.now = float(self.latest_h1 + 3600 + 60)  # 10:01 UTC (fresh, in session)

    def tearDown(self):
        self.tmp.cleanup()

    def clear_news(self, now):
        return {"updatedAt": now, "events": []}

    def make_bridge(self, mt5, *, allow_demo_trading=True, backtest_store_path=None):
        return bridge["create_bridge"](
            mt5,
            ORIGIN,
            allow_demo_trading=allow_demo_trading,
            store_path=self.store,
            demo_state_path=self.demo_state,
            backtest_store_path=backtest_store_path or (Path(self.tmp.name) / "backtests.json"),
            news_provider=self.clear_news,
            now_fn=lambda: self.now,
        )

    def test_bot_starts_stopped_even_after_restart(self):
        mt5 = FakeMt5(
            h4_rates=make_h4_trend_rates("Buy", end_time=self.latest_h4),
            h1_rates=make_h1_breakout_rates("Buy", end_time=self.latest_h1),
        )
        bt_path = Path(self.tmp.name) / "backtests.json"
        key = bridge["_account_key"](self.SERVER, self.LOGIN)
        info = mt5.symbol_info("EURUSDm")
        bridge["save_backtest_store"](bt_path, {
            "accounts": {
                key: {
                    "EURUSDm": {
                        "symbol": "EURUSDm",
                        "status": "PASSED",
                        "passed": True,
                        "reasons": [],
                        "testedAt": int(self.now),
                        "expiresAt": int(self.now) + bridge["BACKTEST_PASS_TTL_SECONDS"],
                        "configHash": bridge["_backtest_config_hash"]("EURUSDm", info),
                    }
                }
            }
        })
        app1 = self.make_bridge(mt5, backtest_store_path=bt_path)
        self.assertFalse(app1._bot.snapshot()["running"])
        start_res = call_mcp_tool(app1, "start_demo_bot", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(start_res["status"], "ok")
        self.assertTrue(app1._bot.snapshot()["running"])
        app1._bot.stop()

        # New bridge instance (restart) always starts Stopped.
        app2 = self.make_bridge(mt5)
        self.assertFalse(app2._bot.snapshot()["running"])

    def test_h4_h1_breakout_buy_entry_and_acts_once_per_candle(self):
        h4_rates = make_h4_trend_rates("Buy", end_time=self.latest_h4)
        h1_rates = make_h1_breakout_rates("Buy", end_time=self.latest_h1)
        sig = bridge["evaluate_h4_h1_trend_breakout"](h4_rates, h1_rates)
        self.assertEqual(sig["entry"], "Buy")
        mt5 = FakeMt5(h4_rates=h4_rates, h1_rates=h1_rates)
        app = self.make_bridge(mt5)
        bot = app._bot
        bot._running = True
        bot._login = self.LOGIN
        bot._server = self.SERVER

        bot.step()
        self.assertEqual(len(mt5.send_calls), 1)
        req = mt5.send_calls[0]
        self.assertEqual(req["type"], FakeMt5.ORDER_TYPE_BUY)
        self.assertEqual(req["magic"], bridge["BOT_MAGIC"])
        self.assertLessEqual(req["volume"], 0.10)
        self.assertLess(req["sl"], req["price"])
        self.assertGreater(req["tp"], req["price"])

        # Stepping again on the same closed H1 candle does not open a second order.
        bot.step()
        self.assertEqual(len(mt5.send_calls), 1)

    def test_live_bot_and_backtest_give_identical_signals(self):
        backtest_mod = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "backtest_trend_breakout.py"))
        for direction in ("Buy", "Sell"):
            h4 = make_h4_trend_rates(direction, end_time=self.latest_h4)
            h1 = make_h1_breakout_rates(direction, end_time=self.latest_h1)
            live_sig = bridge["evaluate_h4_h1_trend_breakout"](h4, h1)

            fast = backtest_mod["compute_ema"]([b["close"] for b in h4], bridge["H4_EMA_FAST"])[-1]
            slow = backtest_mod["compute_ema"]([b["close"] for b in h4], bridge["H4_EMA_SLOW"])[-1]
            bt_sig = backtest_mod["evaluate_trend_breakout_signal"](
                h4_fast=fast,
                h4_slow=slow,
                h1_close=h1[-1]["close"],
                prev_20_high=max(b["high"] for b in h1[-21:-1]),
                prev_20_low=min(b["low"] for b in h1[-21:-1]),
                prev_10_high=max(b["high"] for b in h1[-11:-1]),
                prev_10_low=min(b["low"] for b in h1[-11:-1]),
            )
            self.assertEqual(live_sig, bt_sig)

    def test_10bar_exit_closes_bot_position_even_when_blocked_and_ignores_foreign(self):
        h4_rates = make_h4_trend_rates("Sell", end_time=self.latest_h4)
        h1_rates = make_h1_breakout_rates("Sell", end_time=self.latest_h1)
        sig = bridge["evaluate_h4_h1_trend_breakout"](h4_rates, h1_rates)
        self.assertTrue(sig["exitLong"])
        bot_buy = Row(ticket=2001, symbol="EURUSDm", type=0, volume=0.01, magic=bridge["BOT_MAGIC"])
        foreign_buy = Row(ticket=3001, symbol="EURUSDm", type=0, volume=0.05, magic=424242)
        mt5 = FakeMt5(h4_rates=h4_rates, h1_rates=h1_rates, positions=[bot_buy, foreign_buy])
        app = self.make_bridge(mt5)

        # Block new orders: bot must STILL close its own position on 10-bar exit, NOT touch foreign, and NOT open Sell.
        call_mcp_tool(app, "set_demo_orders_blocked", {"login": self.LOGIN, "server": self.SERVER, "blocked": True})
        bot = app._bot
        bot._running = True
        bot._login = self.LOGIN
        bot._server = self.SERVER
        bot.step()

        self.assertEqual(len(mt5.send_calls), 1)
        self.assertEqual(mt5.send_calls[0].get("position"), 2001)
        events = [entry["event"] for entry in bot.snapshot()["activityLog"]]
        self.assertIn("Closed", events)
        self.assertIn("Skipped", events)

    def test_failed_close_logs_error_and_retries_next_tick(self):
        h4_rates = make_h4_trend_rates("Sell", end_time=self.latest_h4)
        h1_rates = make_h1_breakout_rates("Sell", end_time=self.latest_h1)
        bot_buy = Row(ticket=4001, symbol="EURUSDm", type=0, volume=0.01, magic=bridge["BOT_MAGIC"])
        mt5 = FakeMt5(h4_rates=h4_rates, h1_rates=h1_rates, positions=[bot_buy], send_retcode=10021, send_comment="no quotes")
        app = self.make_bridge(mt5)
        bot = app._bot
        bot._running = True
        bot._login = self.LOGIN
        bot._server = self.SERVER

        bot.step()
        self.assertEqual(len(mt5.send_calls), 1)
        self.assertEqual(mt5.send_calls[0].get("position"), 4001)
        self.assertEqual(bot.snapshot()["activityLog"][0]["event"], "Close failed")

        # Next tick retries the failed close and succeeds.
        self.now += 35.0
        mt5.send_retcode = 10009
        mt5.send_comment = "ok"
        original_order_send = mt5.order_send

        def closing_order_send(request):
            res = original_order_send(request)
            if request.get("position") == 4001:
                mt5.positions = []
            return res

        mt5.order_send = closing_order_send
        bot.step()
        self.assertEqual(len(mt5.send_calls), 2)
        self.assertEqual(mt5.send_calls[1].get("position"), 4001)

    def test_weekend_close_runs_even_when_blocked(self):
        # Friday 2025-01-10 21:00:00 UTC
        self.now = 1_736_542_800.0
        bot_pos = Row(ticket=5001, symbol="EURUSDm", type=0, volume=0.01, magic=bridge["BOT_MAGIC"])
        mt5 = FakeMt5(positions=[bot_pos])
        app = self.make_bridge(mt5)
        call_mcp_tool(app, "set_demo_orders_blocked", {"login": self.LOGIN, "server": self.SERVER, "blocked": True})
        bot = app._bot
        bot._running = True
        bot._login = self.LOGIN
        bot._server = self.SERVER
        bot.step()
        self.assertEqual(len(mt5.send_calls), 1)
        self.assertEqual(mt5.send_calls[0].get("position"), 5001)

    def test_stale_data_and_algo_trading_off_do_not_trade(self):
        # Stale H1 candle data (> 2 H1 bars after close).
        h4_rates = make_h4_trend_rates("Buy", end_time=self.latest_h4)
        stale_h1 = make_h1_breakout_rates("Buy", end_time=self.latest_h1 - 4 * 3600)
        mt5_stale = FakeMt5(h4_rates=h4_rates, h1_rates=stale_h1)
        app_stale = self.make_bridge(mt5_stale)
        bot_stale = app_stale._bot
        bot_stale._running = True
        bot_stale._login = self.LOGIN
        bot_stale._server = self.SERVER
        bot_stale.step()
        self.assertEqual(mt5_stale.send_calls, [])
        self.assertIn("Stale", bot_stale.snapshot()["activityLog"][0]["reason"])

        # Algo Trading turned off in MT5 terminal.
        fresh_h1 = make_h1_breakout_rates("Buy", end_time=self.latest_h1)
        mt5_off = FakeMt5(h4_rates=h4_rates, h1_rates=fresh_h1, trade_allowed=False)
        app_off = self.make_bridge(mt5_off)
        bot_off = app_off._bot
        bot_off._running = True
        bot_off._login = self.LOGIN
        bot_off._server = self.SERVER
        bot_off.step()
        self.assertEqual(mt5_off.send_calls, [])
        self.assertIn("Algo Trading", bot_off.snapshot()["activityLog"][0]["reason"])


class NewsCalendarTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.news_path = Path(self.tmp.name) / "news-calendar.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_converts_ff_calendar_and_rate_limits_to_once_per_hour(self):
        feed_bytes = json.dumps([
            {"title": "Non-Farm Employment Change", "country": "USD", "date": "2025-01-10T08:30:00-05:00", "impact": "High"},
            {"title": "ECB Press Conference", "country": "EUR", "date": "2025-01-09T13:45:00Z", "impact": "high"},
        ]).encode("utf-8")
        fetches = 0

        def fake_fetch(url):
            nonlocal fetches
            fetches += 1
            self.assertEqual(url, bridge["NEWS_FEED_URL"])
            return feed_bytes

        refresher = bridge["_NewsCalendarRefresher"](self.news_path, fetch_fn=fake_fetch)
        t0 = 1_736_330_400.0
        self.assertTrue(refresher.maybe_refresh(t0))
        self.assertFalse(refresher.maybe_refresh(t0 + 600))
        self.assertEqual(fetches, 1)

        saved = json.loads(self.news_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["updatedAt"], int(t0))
        self.assertEqual(len(saved["events"]), 2)
        self.assertEqual(saved["events"][0]["currency"], "USD")
        self.assertEqual(saved["events"][0]["impact"], "high")
        self.assertEqual(saved["events"][0]["time"], 1_736_515_800)
        self.assertEqual(saved["events"][1]["currency"], "EUR")
        self.assertEqual(saved["events"][1]["time"], 1_736_430_300)

        # After 1 hour, it fetches again.
        self.assertTrue(refresher.maybe_refresh(t0 + 3601))
        self.assertEqual(fetches, 2)


class BridgeUpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.target = Path(self.tmp.name) / "mt5-bridge.py"
        self.original = b'BRIDGE_VERSION = "2.0.0"\ndef create_bridge():\n    return None\n'
        self.target.write_bytes(self.original)

    def tearDown(self):
        self.tmp.cleanup()

    def test_crlf_and_lf_hashes_match_and_skip_update(self):
        crlf = self.original.replace(b"\n", b"\r\n")
        res = bridge["perform_self_update"](ORIGIN, self.target, fetch_fn=lambda _url: crlf)
        self.assertEqual(res["status"], "up_to_date")
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_updates_atomically_and_saves_backup(self):
        newer = b'BRIDGE_VERSION = "2.2.0"\ndef create_bridge():\n    return "new"\n'
        res = bridge["perform_self_update"](ORIGIN, self.target, fetch_fn=lambda _url: newer)
        self.assertEqual(res["status"], "updated")
        self.assertEqual(self.target.read_bytes(), newer)
        self.assertEqual(self.target.with_suffix(".py.bak").read_bytes(), self.original)

    def test_rejects_bad_syntax_and_insecure_origin(self):
        bad_syntax = b'BRIDGE_VERSION = "2.2.0"\ndef create_bridge(\n'
        res_bad = bridge["perform_self_update"](ORIGIN, self.target, fetch_fn=lambda _url: bad_syntax)
        self.assertEqual(res_bad["status"], "error")
        self.assertEqual(self.target.read_bytes(), self.original)

        res_http = bridge["perform_self_update"]("http://evil.example", self.target, fetch_fn=lambda _url: self.original)
        self.assertEqual(res_http["status"], "error")

    def test_update_requires_approval_shows_hashes_and_refuses_open_bot_position(self):
        restarted = threading.Event()
        newer = b'BRIDGE_VERSION = "2.2.0"\ndef create_bridge():\n    return "new"\n'
        store = Path(self.tmp.name) / "paired.json"
        demo_state = Path(self.tmp.name) / "demo-state.json"

        # 1) Refuses while a bot position is open.
        bot_pos = Row(ticket=999, symbol="EURUSDm", type=0, volume=0.01, magic=bridge["BOT_MAGIC"])
        mt5_open = FakeMt5(positions=[bot_pos])
        app_open = bridge["create_bridge"](
            mt5_open, ORIGIN, allow_demo_trading=True, store_path=store, demo_state_path=demo_state,
            update_fn=lambda _orig: bridge["stage_self_update"](ORIGIN, self.target, fetch_fn=lambda _u: newer),
            update_prompt_fn=lambda _old, _new: "y",
            restart_fn=restarted.set,
        )
        res_open = call_mcp_tool(app_open, "update_bridge", {})
        self.assertEqual(res_open["status"], "position_open")
        self.assertEqual(self.target.read_bytes(), self.original)

        # 2) Shows old & new hashes and denies on "n".
        seen_hashes = []
        mt5_flat = FakeMt5()
        app_deny = bridge["create_bridge"](
            mt5_flat, ORIGIN, allow_demo_trading=True, store_path=store, demo_state_path=demo_state,
            update_fn=lambda _orig: bridge["stage_self_update"](ORIGIN, self.target, fetch_fn=lambda _u: newer),
            update_prompt_fn=lambda old_h, new_h: (seen_hashes.append((old_h, new_h)) or "n"),
            restart_fn=restarted.set,
        )
        res_deny = call_mcp_tool(app_deny, "update_bridge", {})
        self.assertEqual(res_deny["status"], "update_denied")
        self.assertEqual(len(seen_hashes), 1)
        self.assertNotEqual(seen_hashes[0][0], seen_hashes[0][1])
        self.assertEqual(self.target.read_bytes(), self.original)

        # 3) Explicit "y" applies update, stops bot, and schedules restart.
        app_ok = bridge["create_bridge"](
            mt5_flat, ORIGIN, allow_demo_trading=True, store_path=store, demo_state_path=demo_state,
            update_fn=lambda _orig: bridge["stage_self_update"](ORIGIN, self.target, fetch_fn=lambda _u: newer),
            update_prompt_fn=lambda _old, _new: "y",
            restart_fn=restarted.set,
        )
        info = call_mcp_tool(app_ok, "get_bridge_info", {})
        self.assertEqual(info["version"], bridge["BRIDGE_VERSION"])
        self.assertTrue(info["autoUpdate"])
        self.assertEqual(len(info["hash"]), 64)

        app_ok._bot._running = True
        res_ok = call_mcp_tool(app_ok, "update_bridge", {})
        self.assertEqual(res_ok["status"], "updated")
        self.assertFalse(app_ok._bot.snapshot()["running"])
        self.assertEqual(self.target.read_bytes(), newer)
        self.assertTrue(restarted.wait(timeout=2.0))


class FakeMultiSymbolMt5(FakeMt5):
    def __init__(self, symbols_cfg, *, now, trade_mode=0, equity=10000.0, positions=None):
        super().__init__(trade_mode=trade_mode, equity=equity, balance=equity, positions=positions)
        self.symbols_cfg = symbols_cfg
        self.now = now

    def symbol_info(self, name):
        cfg = self.symbols_cfg.get(name)
        if cfg is None:
            return None
        return Row(
            name=name,
            visible=True,
            digits=cfg.get("digits", 5),
            point=cfg.get("point", 0.00001),
            trade_stops_level=cfg.get("stops_level", 10),
            trade_freeze_level=0,
            trade_tick_value=cfg.get("tick_value", 1.0),
            trade_tick_size=cfg.get("tick_size", cfg.get("point", 0.00001)),
            volume_min=cfg.get("volume_min", 0.01),
            volume_max=cfg.get("volume_max", 100.0),
            volume_step=cfg.get("volume_step", 0.01),
            filling_mode=2,
            trade_mode=cfg.get("trade_mode", 4),
        )

    def symbol_info_tick(self, name):
        cfg = self.symbols_cfg.get(name)
        if cfg is None:
            return None
        return Row(bid=cfg["bid"], ask=cfg["ask"], time=cfg.get("tick_time", self.now - 10))

    def copy_rates_from_pos(self, name, timeframe=None, *_):
        cfg = self.symbols_cfg.get(name)
        if cfg is None:
            return None
        if timeframe == self.TIMEFRAME_H1:
            return cfg["h1"]
        if timeframe == self.TIMEFRAME_H4:
            return cfg["h4"]
        return self.rates


class MarketRecommendationTests(unittest.TestCase):
    LOGIN = "12345678"
    SERVER = "Exness-MT5Trial"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "paired.json"
        self.demo_state = Path(self.tmp.name) / "demo-state.json"
        self.latest_h1 = 1_736_326_800
        self.latest_h4 = 1_736_316_000
        self.now = float(self.latest_h1 + 3600 + 60)

    def tearDown(self):
        self.tmp.cleanup()

    def _base_cfg(self, *, spread=0.00005, trade_mode=4, tick_value=1.0, volume_min=0.01, h1_end=None, h4_end=None):
        return {
            "bid": 1.10000,
            "ask": 1.10000 + spread,
            "trade_mode": trade_mode,
            "tick_value": tick_value,
            "volume_min": volume_min,
            "h1": make_h1_breakout_rates("Buy", count=30, end_time=h1_end if h1_end is not None else self.latest_h1),
            "h4": make_h4_trend_rates("Buy", count=210, end_time=h4_end if h4_end is not None else self.latest_h4),
        }

    def test_ranks_qualified_rejects_bad_markets_and_skips_unoffered(self):
        symbols_cfg = {
            # Qualified, higher spread
            "EURUSDm": self._base_cfg(spread=0.00008),
            # Qualified, lowest spread -> should be ranked #1
            "AUDUSDm": self._base_cfg(spread=0.00003),
            # Spread > 10% of stop
            "GBPUSDm": self._base_cfg(spread=0.00050),
            # Market closed
            "USDCADm": self._base_cfg(trade_mode=0),
            # Stale H1 candles
            "USDJPYm": self._base_cfg(h1_end=self.latest_h1 - 5 * 3600),
            # High-impact XAU/USD news blocked (via news_provider below)
            "XAUUSDm": self._base_cfg(spread=0.00004),
            # BTCUSDm omitted -> skippedUnoffered
        }
        mt5 = FakeMultiSymbolMt5(symbols_cfg, now=self.now, equity=1000.0)
        app = bridge["create_bridge"](
            mt5,
            ORIGIN,
            allow_demo_trading=True,
            store_path=self.store,
            demo_state_path=self.demo_state,
            news_provider=lambda now: {
                "updatedAt": now,
                "events": [{"currency": "XAU", "impact": "high", "time": now + 600, "title": "Gold Shock"}],
            },
            now_fn=lambda: self.now,
        )
        res = call_mcp_tool(app, "get_market_recommendations", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual([m["symbol"] for m in res["recommended"]], ["AUDUSDm", "EURUSDm"])
        self.assertEqual(res["skippedUnoffered"], ["BTCUSDm"])
        self.assertTrue(res["summary"].startswith("Recommended: AUDUSDm"))

        by_sym = {m["symbol"]: m for m in res["markets"]}
        self.assertFalse(by_sym["AUDUSDm"]["backtested"])
        # EURUSDm no longer gets an automatic pass without a valid saved backtest.
        self.assertFalse(by_sym["EURUSDm"]["backtested"])
        self.assertFalse(by_sym["GBPUSDm"]["qualifies"])
        self.assertIn("Spread", " ".join(by_sym["GBPUSDm"]["reasons"]))
        self.assertFalse(by_sym["USDCADm"]["qualifies"])
        self.assertFalse(by_sym["USDJPYm"]["qualifies"])
        self.assertFalse(by_sym["XAUUSDm"]["qualifies"])
        self.assertFalse(by_sym["XAUUSDm"]["newsAllowed"])

    def test_returns_do_not_trade_now_when_none_qualify(self):
        symbols_cfg = {
            "EURUSDm": self._base_cfg(spread=0.00080),
            "GBPUSDm": self._base_cfg(trade_mode=0),
        }
        mt5 = FakeMultiSymbolMt5(symbols_cfg, now=self.now, equity=100.0)
        app = bridge["create_bridge"](
            mt5,
            ORIGIN,
            allow_demo_trading=True,
            store_path=self.store,
            demo_state_path=self.demo_state,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            now_fn=lambda: self.now,
        )
        res = call_mcp_tool(app, "get_market_recommendations", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(res["recommended"], [])
        self.assertEqual(res["summary"], "Do not trade now")

    def test_switch_symbol_guards_and_blocks_bot_on_unbacktested_symbol(self):
        symbols_cfg = {
            "EURUSDm": self._base_cfg(),
            "GBPUSDm": self._base_cfg(),
        }
        mt5 = FakeMultiSymbolMt5(symbols_cfg, now=self.now, equity=10000.0)
        app = bridge["create_bridge"](
            mt5,
            ORIGIN,
            allow_demo_trading=True,
            store_path=self.store,
            demo_state_path=self.demo_state,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            now_fn=lambda: self.now,
        )

        # Refuse switch when bot is running.
        app._bot._running = True
        r_run = call_mcp_tool(app, "set_demo_symbol", {"login": self.LOGIN, "server": self.SERVER, "symbol": "GBPUSDm"})
        self.assertEqual(r_run["status"], "bot_running")
        app._bot._running = False

        # Refuse switch when a bot position is open.
        mt5.positions = [Row(ticket=111, symbol="EURUSDm", type=0, volume=0.01, magic=bridge["BOT_MAGIC"])]
        r_pos = call_mcp_tool(app, "set_demo_symbol", {"login": self.LOGIN, "server": self.SERVER, "symbol": "GBPUSDm"})
        self.assertEqual(r_pos["status"], "position_open")
        mt5.positions = []

        # Allow switch when bot stopped and flat.
        r_ok = call_mcp_tool(app, "set_demo_symbol", {"login": self.LOGIN, "server": self.SERVER, "symbol": "GBPUSDm"})
        self.assertEqual(r_ok["status"], "ok")
        self.assertFalse(r_ok["backtested"])
        self.assertFalse(app._bot.snapshot()["running"])

        # Refuse starting bot on unbacktested symbol.
        r_start = call_mcp_tool(app, "start_demo_bot", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(r_start["status"], "not_backtested")
        self.assertFalse(app._bot.snapshot()["running"])

        # Active state reflects GBPUSDm and backtested=False.
        st = call_mcp_tool(app, "get_demo_trading_state", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(st["symbol"], "GBPUSDm")
        self.assertFalse(st["backtested"])


class FakeCatalogMt5(FakeMt5):
    def __init__(self, symbols, ticks, *, now, trade_mode=0, equity=10000.0):
        super().__init__(trade_mode=trade_mode, equity=equity, balance=equity)
        self._symbols = symbols
        self._by_name = {s.name: s for s in symbols}
        self._ticks = ticks
        self.selected = []
        self.now = now

    def symbols_get(self, group=None):
        if group is None:
            return list(self._symbols)
        if group.endswith("*"):
            prefix = group[:-1]
            return [s for s in self._symbols if s.name.startswith(prefix)]
        return [s for s in self._symbols if s.name == group]

    def symbol_info(self, name):
        return self._by_name.get(name)

    def symbol_select(self, name, enable):
        if enable:
            self.selected.append(name)
            sym = self._by_name.get(name)
            if sym is not None:
                sym.visible = True
        return name in self._by_name

    def symbol_info_tick(self, name):
        return self._ticks.get(name)

    def copy_rates_from_pos(self, name, timeframe=None, *_):
        if timeframe == self.TIMEFRAME_H1:
            return make_h1_breakout_rates("Buy", count=30, end_time=int(self.now - 3660))
        if timeframe == self.TIMEFRAME_H4:
            return make_h4_trend_rates("Buy", count=210, end_time=int(self.now - 15000))
        return self.rates


class MarketCatalogTests(unittest.TestCase):
    LOGIN = "12345678"
    SERVER = "Exness-MT5Trial"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "paired.json"
        self.demo_state = Path(self.tmp.name) / "demo-state.json"
        self.now = 1_736_330_460.0

    def tearDown(self):
        self.tmp.cleanup()

    def _make_symbol(self, name, desc, path, base, profit, *, visible=False, trade_mode=4, digits=5, point=0.00001):
        return Row(
            name=name,
            description=desc,
            path=path,
            currency_base=base,
            currency_profit=profit,
            visible=visible,
            trade_mode=trade_mode,
            digits=digits,
            point=point,
            trade_stops_level=10,
            trade_freeze_level=0,
            trade_tick_value=1.0,
            trade_tick_size=point,
            volume_min=0.01,
            volume_max=100.0,
            volume_step=0.01,
            filling_mode=2,
        )

    def _build_mt5(self):
        symbols = [
            self._make_symbol("XAUUSDm", "Gold vs US Dollar", "Metals\\XAUUSDm", "XAU", "USD", digits=2, point=0.01),
            self._make_symbol("BTCUSDm", "Bitcoin vs US Dollar", "Crypto\\BTCUSDm", "BTC", "USD", digits=2, point=0.01),
            self._make_symbol("US30m", "Dow Jones Index", "Indices\\US30m", "USD", "USD", digits=1, point=0.1),
            self._make_symbol("AAPLm", "Apple Stock", "Stocks\\AAPLm", "USD", "USD", digits=2, point=0.01),
        ]
        # Add 54 forex symbols so total = 58 (> 50 per page).
        for i in range(54):
            symbols.append(self._make_symbol(
                f"FX{i:02d}USDm", f"Forex Pair {i:02d}", f"Forex\\FX{i:02d}USDm", "EUR", "USD",
                trade_mode=0 if i == 0 else 4,
            ))
        ticks = {}
        for s in symbols:
            if s.name == "FX01USDm":
                ticks[s.name] = Row(bid=1.1000, ask=1.1001, time=self.now - 9999)  # stale quote -> Closed
            elif s.name == "FX00USDm":
                ticks[s.name] = Row(bid=1.1000, ask=1.1001, time=self.now - 10)  # trade_mode=0 -> Closed
            else:
                ticks[s.name] = Row(bid=1.1000, ask=1.10005, time=self.now - 10)
        return FakeCatalogMt5(symbols, ticks, now=self.now)

    def test_pagination_search_category_and_open_status_with_58_symbols(self):
        mt5 = self._build_mt5()
        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            now_fn=lambda: self.now,
        )

        page1 = call_mcp_tool(app, "list_mt5_markets", {"login": self.LOGIN, "server": self.SERVER, "page": 1})
        self.assertEqual(page1["total"], 58)
        self.assertEqual(page1["pageSize"], 50)
        self.assertEqual(page1["totalPages"], 2)
        self.assertEqual(len(page1["markets"]), 50)

        page2 = call_mcp_tool(app, "list_mt5_markets", {"login": self.LOGIN, "server": self.SERVER, "page": 2})
        self.assertEqual(len(page2["markets"]), 8)

        # Search by description ("gold" -> XAUUSDm)
        gold = call_mcp_tool(app, "list_mt5_markets", {"login": self.LOGIN, "server": self.SERVER, "search": "gold"})
        self.assertEqual([m["symbol"] for m in gold["markets"]], ["XAUUSDm"])
        self.assertEqual(gold["markets"][0]["category"], "Metals")
        self.assertTrue(gold["markets"][0]["open"])

        # Category filter
        crypto = call_mcp_tool(app, "list_mt5_markets", {"login": self.LOGIN, "server": self.SERVER, "category": "Crypto"})
        self.assertEqual([m["symbol"] for m in crypto["markets"]], ["BTCUSDm"])

        # Closed checks (trade_mode=0 and stale quote)
        closed_mode = call_mcp_tool(app, "list_mt5_markets", {"login": self.LOGIN, "server": self.SERVER, "search": "FX00USDm"})
        self.assertFalse(closed_mode["markets"][0]["tradeAllowed"])
        self.assertFalse(closed_mode["markets"][0]["open"])

        stale_quote = call_mcp_tool(app, "list_mt5_markets", {"login": self.LOGIN, "server": self.SERVER, "search": "FX01USDm"})
        self.assertTrue(stale_quote["markets"][0]["tradeAllowed"])
        self.assertFalse(stale_quote["markets"][0]["open"])

    def test_overview_selects_arbitrary_symbol_and_recs_cap_at_20(self):
        mt5 = self._build_mt5()
        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            now_fn=lambda: self.now,
        )
        ov = call_mcp_tool(app, "get_mt5_overview", {"login": self.LOGIN, "server": self.SERVER, "pair": "XAUUSDm", "period": "1H"})
        self.assertEqual(ov["market"]["symbol"], "XAUUSDm")
        self.assertIn("XAUUSDm", mt5.selected)

        # Recommendations cap requested symbols at 20.
        many = [f"FX{i:02d}USDm" for i in range(30)]
        recs = call_mcp_tool(app, "get_market_recommendations", {"login": self.LOGIN, "server": self.SERVER, "symbols": many})
        self.assertEqual(len(recs["markets"]) + len(recs["skippedUnoffered"]), 20)


class SharedSpreadRuleTests(unittest.TestCase):
    LOGIN = "12345678"
    SERVER = "Exness-MT5Trial"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "paired.json"
        self.demo_state = Path(self.tmp.name) / "demo.json"
        self.now = 1767268800.0  # 2026-01-01 12:00 UTC

    def tearDown(self):
        self.tmp.cleanup()

    def test_bridge_version_bumped_to_2_10_0(self):
        self.assertEqual(bridge["BRIDGE_VERSION"], "2.10.0")

    def test_check_spread_allowed_helper_rules(self):
        fn = bridge["_check_spread_allowed"]
        # EURUSDm keeps the fixed 20-point cap even when spread is well under 10% of stop.
        ok, pts, pct, err = fn("EURUSDm", 0.00020, 0.00001, 0.00500)
        self.assertTrue(ok)
        self.assertAlmostEqual(pts, 20.0)
        self.assertAlmostEqual(pct, 4.0)
        self.assertIsNone(err)

        ok, pts, pct, err = fn("EURUSDm", 0.00025, 0.00001, 0.00500)
        self.assertFalse(ok)
        self.assertAlmostEqual(pts, 25.0)
        self.assertAlmostEqual(pct, 5.0)
        self.assertIn("20", err)

        # Other symbols allow > 20 points as long as spread <= 10% of stop distance.
        ok, pts, pct, err = fn("GBPUSDm", 0.00030, 0.00001, 0.00400)
        self.assertTrue(ok)
        self.assertAlmostEqual(pts, 30.0)
        self.assertAlmostEqual(pct, 7.5)
        self.assertIsNone(err)

        # Other symbols refuse > 10% of stop distance.
        ok, pts, pct, err = fn("GBPUSDm", 0.00045, 0.00001, 0.00400)
        self.assertFalse(ok)
        self.assertAlmostEqual(pct, 11.25)
        self.assertIn("10%", err)

        # Other symbols refuse when stop distance is unavailable.
        ok, _pts, pct, err = fn("XAUUSDm", 0.30, 0.01, 0.0)
        self.assertFalse(ok)
        self.assertIsNone(pct)
        self.assertIn("ATR", err)

    def _make_symbol_mt5(self, symbol: str, spread_price: float, atr_range: float = 0.0020):
        mt5 = FakeMt5(bid=1.20000, ask=1.20000 + spread_price, equity=10000.0)
        # H1 ATR(14) ~= atr_range -> 1.5x ATR stop ~= 0.00300; provide enough bars for H4 checks too.
        h1_rates = [
            {"time": int(self.now) - 3600 * (25 - i), "open": 1.2000, "high": 1.2000 + atr_range / 2,
             "low": 1.2000 - atr_range / 2, "close": 1.2000, "tick_volume": 100}
            for i in range(25)
        ]
        h4_rates = [
            {"time": int(self.now) - 14400 * (210 - i), "open": 1.2000, "high": 1.2010,
             "low": 1.1990, "close": 1.2000, "tick_volume": 100}
            for i in range(210)
        ]
        orig_symbol_info = mt5.symbol_info

        def symbol_info(name):
            if name == symbol:
                return Row(
                    name=name,
                    visible=True,
                    digits=5,
                    point=0.00001,
                    trade_mode=4,
                    trade_stops_level=0,
                    trade_freeze_level=0,
                    trade_tick_value=1.0,
                    trade_tick_size=0.00001,
                    volume_min=0.01,
                    volume_max=100.0,
                    volume_step=0.01,
                    filling_mode=2,
                )
            return orig_symbol_info(name)

        mt5.symbol_info = symbol_info
        mt5.copy_rates_from_pos = lambda _sym, tf=None, *_args: h4_rates if tf == getattr(mt5, "TIMEFRAME_H4", 16388) else h1_rates
        return mt5

    def _make_app(self, mt5):
        return bridge["create_bridge"](
            mt5,
            ORIGIN,
            allow_demo_trading=True,
            store_path=self.store,
            demo_state_path=self.demo_state,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            now_fn=lambda: self.now,
        )

    def test_place_demo_order_uses_shared_spread_rule(self):
        # 1) GBPUSDm with 25 pts (0.00025) and 1.5*ATR=0.0030 -> 8.33% <= 10%: allowed!
        mt5_gbp_ok = self._make_symbol_mt5("GBPUSDm", spread_price=0.00025, atr_range=0.0020)
        app_gbp_ok = self._make_app(mt5_gbp_ok)
        switched = call_mcp_tool(app_gbp_ok, "set_demo_symbol", {"login": self.LOGIN, "server": self.SERVER, "symbol": "GBPUSDm"})
        self.assertEqual(switched["status"], "ok")
        res_ok = call_mcp_tool(app_gbp_ok, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "gbp-ok"})
        self.assertEqual(res_ok["status"], "ok")
        self.assertEqual(len(mt5_gbp_ok.send_calls), 1)

        # 2) GBPUSDm with 45 pts (0.00045) and 1.5*ATR=0.0030 -> 15% > 10%: refused!
        self.demo_state.unlink(missing_ok=True)
        mt5_gbp_wide = self._make_symbol_mt5("GBPUSDm", spread_price=0.00045, atr_range=0.0020)
        app_gbp_wide = self._make_app(mt5_gbp_wide)
        call_mcp_tool(app_gbp_wide, "set_demo_symbol", {"login": self.LOGIN, "server": self.SERVER, "symbol": "GBPUSDm"})
        res_wide = call_mcp_tool(app_gbp_wide, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "gbp-wide"})
        self.assertEqual(res_wide["status"], "spread_too_wide")
        self.assertIn("10%", res_wide["message"])
        self.assertEqual(mt5_gbp_wide.send_calls, [])

        # 3) EURUSDm with the exact same 25 pts (0.00025) and 1.5*ATR=0.0030 -> still refused by 20-pt cap!
        self.demo_state.unlink(missing_ok=True)
        mt5_eur_wide = self._make_symbol_mt5("EURUSDm", spread_price=0.00025, atr_range=0.0020)
        app_eur_wide = self._make_app(mt5_eur_wide)
        res_eur = call_mcp_tool(app_eur_wide, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "eur-wide"})
        self.assertEqual(res_eur["status"], "spread_too_wide")
        self.assertIn("20", res_eur["message"])
        self.assertEqual(mt5_eur_wide.send_calls, [])

    def test_recommendations_apply_20_point_cap_to_eurusdm_only(self):
        mt5 = self._make_symbol_mt5("GBPUSDm", spread_price=0.00025, atr_range=0.0020)
        # Fresh quote timestamp for recommendation scan
        mt5.symbol_info_tick = lambda _name: Row(bid=1.20000, ask=1.20025, time=int(self.now) - 5)
        app = self._make_app(mt5)
        res = call_mcp_tool(app, "get_market_recommendations", {
            "login": self.LOGIN,
            "server": self.SERVER,
            "symbols": ["EURUSDm", "GBPUSDm"],
        })
        by_sym = {m["symbol"]: m for m in res["markets"]}
        # Same 25-pt spread and 0.0030 stop: EURUSDm rejected (20-pt cap), GBPUSDm qualifies (8.33% <= 10%).
        self.assertFalse(by_sym["EURUSDm"]["qualifies"])
        self.assertIn("20 pts", " ".join(by_sym["EURUSDm"]["reasons"]))
        self.assertTrue(by_sym["GBPUSDm"]["qualifies"])


class BacktestEngineTests(unittest.TestCase):
    LOGIN = "12345678"
    SERVER = "Exness-MT5Trial"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "paired.json"
        self.demo_state = Path(self.tmp.name) / "demo.json"
        self.bt_store = Path(self.tmp.name) / "backtests.json"
        self.now = 1767268800.0  # 2026-01-01 12:00 UTC

    def tearDown(self):
        self.tmp.cleanup()

    def _info(self, **overrides):
        base = dict(
            point=0.00001,
            trade_tick_value=1.0,
            trade_tick_size=0.00001,
            trade_contract_size=100000.0,
            volume_min=0.01,
            volume_max=100.0,
            volume_step=0.01,
            swap_long=-2.0,
            swap_short=0.5,
            swap_mode=1,
            spread=8,
        )
        base.update(overrides)
        return Row(**base)

    def _save_pass(self, key: str, symbol: str, info, *, tested_at: float | None = None, status: str = "PASSED", passed: bool = True):
        ts = int(self.now if tested_at is None else tested_at)
        store = {
            "accounts": {
                key: {
                    symbol: {
                        "symbol": symbol,
                        "status": status,
                        "passed": passed,
                        "reasons": [] if passed else ["Test failure"],
                        "older": {"label": "Older 70%", "netAbs": 50.0, "trades": 40},
                        "newer": {"label": "Newest 30%", "netAbs": 40.0, "trades": 35, "profitFactor": 1.4, "maxDdPct": 5.0},
                        "testedAt": ts,
                        "expiresAt": ts + bridge["BACKTEST_PASS_TTL_SECONDS"],
                        "configHash": bridge["_backtest_config_hash"](symbol, info),
                    }
                }
            }
        }
        bridge["save_backtest_store"](self.bt_store, store)

    def test_eurusdm_gets_no_automatic_pass_and_bot_requires_valid_pass(self):
        mt5 = FakeMt5(equity=10000.0)
        info = self._info()
        orig_symbol_info = mt5.symbol_info
        mt5.symbol_info = lambda n: info if n == "EURUSDm" else orig_symbol_info(n)

        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            now_fn=lambda: self.now,
        )

        # Without a saved pass, EURUSDm cannot start the bot.
        res_no_bt = call_mcp_tool(app, "start_demo_bot", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(res_no_bt["status"], "not_backtested")
        self.assertFalse(app._bot.snapshot()["running"])

        key = bridge["_account_key"](self.SERVER, self.LOGIN)

        # Expired (>30 days) pass must still block the bot.
        self._save_pass(key, "EURUSDm", info, tested_at=self.now - (31 * 86400))
        res_expired = call_mcp_tool(app, "start_demo_bot", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(res_expired["status"], "not_backtested")
        self.assertIn("expired", res_expired["message"].lower())

        # Changed symbol cost (swap_long) changes configHash and blocks the bot.
        self._save_pass(key, "EURUSDm", info, tested_at=self.now)
        changed_info = self._info(swap_long=-9.5)
        mt5.symbol_info = lambda n: changed_info if n == "EURUSDm" else orig_symbol_info(n)
        res_changed = call_mcp_tool(app, "start_demo_bot", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(res_changed["status"], "not_backtested")
        self.assertIn("changed", res_changed["message"].lower())

        # Valid pass with matching configHash allows the bot to start.
        mt5.symbol_info = lambda n: info if n == "EURUSDm" else orig_symbol_info(n)
        res_ok = call_mcp_tool(app, "start_demo_bot", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(res_ok["status"], "ok")
        self.assertTrue(app._bot.snapshot()["running"])
        call_mcp_tool(app, "stop_demo_bot", {"login": self.LOGIN, "server": self.SERVER})

    def test_backtest_insufficient_data_returns_not_enough_data(self):
        result = bridge["run_trend_breakout_backtest"](
            symbol="EURUSDm",
            h1_bars=[],
            h4_bars=[],
            info=self._info(),
            initial_equity=10000.0,
            now=self.now,
        )
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["verdict"], "FAILED")
        self.assertTrue(result["notEnoughData"])
        self.assertFalse(result["passed"])
        self.assertTrue(result["reasons"][0].startswith("Not enough data to judge"))

    def test_background_backtest_runs_persists_and_supports_cancel(self):
        mt5 = FakeMt5(equity=10000.0)
        info = self._info()
        orig_symbol_info = mt5.symbol_info
        mt5.symbol_info = lambda n: info if n == "EURUSDm" else orig_symbol_info(n)
        # Provide minimal H1/H4 bars via copy_rates_range so background thread completes cleanly.
        mt5.copy_rates_range = lambda *_args, **_kwargs: [
            {"time": int(self.now) - 3600 * (20 - i), "open": 1.1, "high": 1.101, "low": 1.099, "close": 1.1, "spread": 8}
            for i in range(20)
        ]

        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            history_retry_wait=0.0,
            history_max_retries=2,
            now_fn=lambda: self.now,
        )
        started = call_mcp_tool(app, "start_market_backtest", {"login": self.LOGIN, "server": self.SERVER, "symbol": "EURUSDm"})
        self.assertEqual(started["status"], "started")

        # Poll until background thread finishes (non-blocking).
        import time as _time
        deadline = _time.time() + 5.0
        snap = None
        while _time.time() < deadline:
            snap = call_mcp_tool(app, "get_backtest_status", {"login": self.LOGIN, "server": self.SERVER})
            if snap["job"]["status"] != "running":
                break
            _time.sleep(0.05)
        self.assertIsNotNone(snap)
        self.assertEqual(snap["job"]["status"], "completed")
        self.assertIn("EURUSDm", snap["results"])
        self.assertEqual(snap["results"]["EURUSDm"]["status"], "FAILED")
        self.assertEqual(snap["results"]["EURUSDm"]["verdict"], "FAILED")
        self.assertTrue(snap["results"]["EURUSDm"]["notEnoughData"])

        # Cancel when idle returns idle cleanly.
        cancel_res = call_mcp_tool(app, "cancel_backtest", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(cancel_res["status"], "idle")

    def test_backtest_swap_helper_calculates_points_and_currency_modes(self):
        fn = bridge["_compute_daily_swap"]
        pts_swap = fn(
            side="Buy", lot=0.10, price=1.10, swap_long=-5.0, swap_short=1.0, swap_mode=1,
            point=0.00001, value_per_price_unit_per_lot=100000.0, contract_size=100000.0, days=2,
        )
        self.assertAlmostEqual(pts_swap, -1.0)
        ccy_swap = fn(
            side="Sell", lot=0.10, price=1.10, swap_long=-5.0, swap_short=3.0, swap_mode=2,
            point=0.00001, value_per_price_unit_per_lot=100000.0, contract_size=100000.0, days=1,
        )
        self.assertAlmostEqual(ccy_swap, 0.3)


class StrategyLibraryTests(unittest.TestCase):
    LOGIN = "12345678"
    SERVER = "Exness-MT5Trial"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "paired.json"
        self.demo_state = Path(self.tmp.name) / "demo.json"
        self.bt_store = Path(self.tmp.name) / "backtests.json"
        self.now = 1767268800.0

    def tearDown(self):
        self.tmp.cleanup()

    def test_library_has_four_strategies_labeled_unproven(self):
        lib = bridge["STRATEGY_LIBRARY"]
        self.assertEqual(len(lib), 4)
        self.assertEqual(
            [s["id"] for s in lib],
            ["trend_breakout", "london_range_breakout", "range_reversion", "trend_pullback"],
        )
        for s in lib:
            self.assertEqual(s["label"], "Unproven until tested")

    def test_signal_rules_for_b_c_d_and_no_lookahead(self):
        # B. London Range Breakout
        lrb = bridge["evaluate_london_range_signal"]
        self.assertEqual(lrb(bar_close=1.1050, range_high=1.1040, range_low=1.1010, hour_utc=9, already_traded_today=False), "Buy")
        self.assertEqual(lrb(bar_close=1.1000, range_high=1.1040, range_low=1.1010, hour_utc=9, already_traded_today=False), "Sell")
        self.assertIsNone(lrb(bar_close=1.1050, range_high=1.1040, range_low=1.1010, hour_utc=12, already_traded_today=False))
        self.assertIsNone(lrb(bar_close=1.1050, range_high=1.1040, range_low=1.1010, hour_utc=9, already_traded_today=True))

        # C. Range Reversion
        rr = bridge["evaluate_range_reversion_signal"]
        self.assertEqual(rr(bar_close=1.090, adx=15.0, rsi=25.0, bb_mid=1.100, bb_upper=1.108, bb_lower=1.092)["entry"], "Buy")
        self.assertEqual(rr(bar_close=1.110, adx=15.0, rsi=75.0, bb_mid=1.100, bb_upper=1.108, bb_lower=1.092)["entry"], "Sell")
        # ADX >= 20 blocks entry
        self.assertIsNone(rr(bar_close=1.090, adx=22.0, rsi=25.0, bb_mid=1.100, bb_upper=1.108, bb_lower=1.092)["entry"])
        self.assertTrue(rr(bar_close=1.100, adx=25.0, rsi=50.0, bb_mid=1.100, bb_upper=1.108, bb_lower=1.092)["exitLong"])

        # D. Trend Pullback
        tpb = bridge["evaluate_trend_pullback_signal"]
        self.assertEqual(tpb(h1_fast=1.12, h1_slow=1.10, m15_low=1.109, m15_high=1.115, m15_close=1.112, m15_ema20=1.110), "Buy")
        self.assertEqual(tpb(h1_fast=1.08, h1_slow=1.10, m15_low=1.085, m15_high=1.091, m15_close=1.088, m15_ema20=1.090), "Sell")
        self.assertIsNone(tpb(h1_fast=1.12, h1_slow=1.10, m15_low=1.111, m15_high=1.115, m15_close=1.112, m15_ema20=1.110))

        # No look-ahead: mutating future bars does not change earlier aligned indicator values.
        closes_a = [1.10 + 0.001 * i for i in range(40)]
        closes_b = list(closes_a)
        closes_b[35:] = [9.99] * 5
        self.assertEqual(
            bridge["_compute_rsi_aligned"](closes_a, 14)[:35],
            bridge["_compute_rsi_aligned"](closes_b, 14)[:35],
        )
        self.assertEqual(
            bridge["_compute_bollinger_aligned"](closes_a, 20, 2.0)[0][:35],
            bridge["_compute_bollinger_aligned"](closes_b, 20, 2.0)[0][:35],
        )
        self.assertEqual(
            bridge["_compute_ema_aligned"](closes_a, 20)[:35],
            bridge["_compute_ema_aligned"](closes_b, 20)[:35],
        )

    def test_selects_best_using_older_70_only_never_newest_30(self):
        strategies = {
            # Huge newest 30%, but LOSES on older 70% -> must NOT be chosen.
            "trend_breakout": {"older": {"trades": 50, "netAbs": -20.0}, "newer": {"trades": 40, "netAbs": 9999.0}, "passed": False},
            # Modest profit on older 70%, but fails newest 30% -> still chosen by older 70%, so overall NO recommendation.
            "london_range_breakout": {"older": {"trades": 50, "netAbs": 120.0}, "newer": {"trades": 40, "netAbs": -10.0}, "passed": False},
            # Lower older 70% profit, even if newest 30% passed -> must NOT override older 70% winner.
            "range_reversion": {"older": {"trades": 50, "netAbs": 40.0}, "newer": {"trades": 40, "netAbs": 200.0}, "passed": True},
            "trend_pullback": {"older": {"trades": 50, "netAbs": 10.0}, "newer": {"trades": 40, "netAbs": 50.0}, "passed": True},
        }
        chosen = bridge["select_best_strategy_from_older"](strategies)
        self.assertEqual(chosen, "london_range_breakout")

    def test_set_demo_strategy_and_bot_requires_exact_strategy_pass(self):
        mt5 = FakeMt5(equity=10000.0)
        info = mt5.symbol_info("EURUSDm")
        key = bridge["_account_key"](self.SERVER, self.LOGIN)
        # Save a valid pass ONLY for trend_breakout (NOT london_range_breakout).
        bridge["save_backtest_store"](self.bt_store, {
            "accounts": {
                key: {
                    "EURUSDm": {
                        "symbol": "EURUSDm",
                        "strategies": {
                            "trend_breakout": {
                                "strategyId": "trend_breakout",
                                "status": "PASSED",
                                "passed": True,
                                "reasons": [],
                                "testedAt": int(self.now),
                                "expiresAt": int(self.now) + bridge["BACKTEST_PASS_TTL_SECONDS"],
                                "configHash": bridge["_backtest_config_hash"]("EURUSDm", info, "trend_breakout"),
                            },
                            "london_range_breakout": {
                                "strategyId": "london_range_breakout",
                                "status": "FAILED",
                                "passed": False,
                                "reasons": ["Newest 30% negative"],
                                "testedAt": int(self.now),
                                "expiresAt": int(self.now) + bridge["BACKTEST_PASS_TTL_SECONDS"],
                                "configHash": bridge["_backtest_config_hash"]("EURUSDm", info, "london_range_breakout"),
                            },
                        },
                    }
                }
            }
        })
        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            now_fn=lambda: self.now,
        )

        # Switching to london_range_breakout succeeds with bot stopped, but bot CANNOT start on it.
        sw = call_mcp_tool(app, "set_demo_strategy", {"login": self.LOGIN, "server": self.SERVER, "strategy_id": "london_range_breakout"})
        self.assertEqual(sw["status"], "ok")
        self.assertFalse(sw["backtested"])
        self.assertFalse(app._bot.snapshot()["running"])

        blocked = call_mcp_tool(app, "start_demo_bot", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(blocked["status"], "not_backtested")
        self.assertFalse(app._bot.snapshot()["running"])

        # Switching back to passing trend_breakout allows starting the bot.
        sw_ok = call_mcp_tool(app, "set_demo_strategy", {"login": self.LOGIN, "server": self.SERVER, "strategy_id": "trend_breakout"})
        self.assertEqual(sw_ok["status"], "ok")
        self.assertTrue(sw_ok["backtested"])
        started = call_mcp_tool(app, "start_demo_bot", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(started["status"], "ok")
        call_mcp_tool(app, "stop_demo_bot", {"login": self.LOGIN, "server": self.SERVER})

        # Refuse switching strategy while a bot position is open.
        mt5.positions = [Row(ticket=99, symbol="EURUSDm", type=0, volume=0.01, magic=bridge["BOT_MAGIC"])]
        refused = call_mcp_tool(app, "set_demo_strategy", {"login": self.LOGIN, "server": self.SERVER, "strategy_id": "range_reversion"})
        self.assertEqual(refused["status"], "position_open")


class HistoryCollectionTests(unittest.TestCase):
    LOGIN = "12345678"
    SERVER = "Exness-MT5Trial"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "paired.json"
        self.demo_state = Path(self.tmp.name) / "demo.json"
        self.bt_store = Path(self.tmp.name) / "backtests.json"
        self.now = 1767268800.0

    def tearDown(self):
        self.tmp.cleanup()

    def test_slow_background_download_retries_until_stable_and_dedups(self):
        import threading as _threading
        import time as _time
        from datetime import datetime, timedelta, timezone

        calls = {}
        end_dt = datetime.fromtimestamp(self.now, tz=timezone.utc)
        start_dt = end_dt - timedelta(days=90)

        class SlowMt5:
            def copy_rates_range(self, _sym, _tf, ws, we):
                key = (int(ws.timestamp()), int(we.timestamp()))
                calls[key] = calls.get(key, 0) + 1
                n = calls[key]
                base = int(ws.timestamp())
                # First call returns empty, second returns 2 bars, third+ returns 4 bars (stable).
                if n == 1:
                    return []
                count = 2 if n == 2 else 4
                return [
                    {"time": base + i * 3600, "open": 1.1, "high": 1.101, "low": 1.099, "close": 1.1, "spread": 8}
                    for i in range(count)
                ]

        bars = bridge["_fetch_timeframe_history"](
            SlowMt5(),
            _threading.Lock(),
            symbol="EURUSDm",
            timeframe=16385,
            start_dt=start_dt,
            end_dt=end_dt,
            chunk_days=90,
            default_spread=8,
            include_spread=True,
            cancel_event=_threading.Event(),
            deadline=_time.monotonic() + 5.0,
            retry_wait=0.01,
            max_retries=5,
        )
        self.assertEqual(len(bars), 4)
        # Retries stopped once the count stabilized at 4 (call 4 matched call 3).
        self.assertEqual(list(calls.values())[0], 4)

    def test_diagnoses_maxbars_too_low_and_disconnected_and_short_broker_history(self):
        diag = bridge["_diagnose_history_issue"]
        issue_disc, fix_disc = diag(
            timeframe="M15", bar_count=0, min_required=2000, span_days=0,
            terminal_connected=False, max_bars=100000,
        )
        self.assertIn("disconnected", issue_disc.lower())
        self.assertIn("MetaTrader 5", fix_disc)

        issue_mb, fix_mb = diag(
            timeframe="M15", bar_count=500, min_required=2000, span_days=50,
            terminal_connected=True, max_bars=5000,
        )
        self.assertIn("Max bars in chart", issue_mb)
        self.assertIn("Tools", fix_mb)

        issue_short, fix_short = diag(
            timeframe="H1", bar_count=400, min_required=1000, span_days=20,
            terminal_connected=True, max_bars=200000,
        )
        self.assertIn("Broker history too short", issue_short)
        self.assertTrue(len(fix_short) > 10)

    def test_cancel_stops_background_history_fetch_cleanly(self):
        import threading as _threading
        import time as _time
        from datetime import datetime, timedelta, timezone

        cancel_ev = _threading.Event()
        end_dt = datetime.fromtimestamp(self.now, tz=timezone.utc)
        start_dt = end_dt - timedelta(days=365)
        seen = {"count": 0}

        class HangingMt5:
            def copy_rates_range(self, *_args):
                seen["count"] += 1
                if seen["count"] >= 2:
                    cancel_ev.set()
                return []

        bars = bridge["_fetch_timeframe_history"](
            HangingMt5(),
            _threading.Lock(),
            symbol="EURUSDm",
            timeframe=15,
            start_dt=start_dt,
            end_dt=end_dt,
            chunk_days=90,
            default_spread=8,
            include_spread=True,
            cancel_event=cancel_ev,
            deadline=_time.monotonic() + 10.0,
            retry_wait=0.05,
            max_retries=10,
        )
        self.assertEqual(bars, [])
        self.assertLessEqual(seen["count"], 3)

    def test_backtest_records_data_coverage_and_selects_market_watch(self):
        import time as _time

        mt5 = FakeMt5(equity=10000.0)
        selected = []
        mt5.symbol_select = lambda sym, flag: (selected.append((sym, flag)), True)[1]
        mt5.terminal_info = lambda: Row(connected=True, trade_allowed=True, maxbars=5000)
        mt5.copy_rates_range = lambda *_args: [
            {"time": int(self.now) - 3600 * (30 - i), "open": 1.1, "high": 1.101, "low": 1.099, "close": 1.1, "spread": 8}
            for i in range(30)
        ]

        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            history_retry_wait=0.0,
            history_max_retries=2,
            now_fn=lambda: self.now,
        )
        # Speed up retries in test.
        started = call_mcp_tool(app, "start_market_backtest", {"login": self.LOGIN, "server": self.SERVER, "symbol": "EURUSDm"})
        self.assertEqual(started["status"], "started")

        deadline = _time.time() + 10.0
        snap = None
        while _time.time() < deadline:
            snap = call_mcp_tool(app, "get_backtest_status", {"login": self.LOGIN, "server": self.SERVER})
            if snap["job"]["status"] != "running":
                break
            _time.sleep(0.05)

        self.assertIsNotNone(snap)
        self.assertEqual(snap["job"]["status"], "completed")
        self.assertIn(("EURUSDm", True), selected)
        res = snap["results"]["EURUSDm"]
        self.assertIn("dataCoverage", res)
        self.assertEqual(res["terminalMaxBars"], 5000)
        self.assertIn("M15", res["dataCoverage"])
        self.assertIn("H1", res["dataCoverage"])
        self.assertIn("H4", res["dataCoverage"])
        self.assertIn("Max bars in chart", res["dataCoverage"]["M15"]["issue"])

    def test_backtest_initializes_per_chunk_when_shutdown_clears_connection(self):
        import time as _time

        class ShutdownAwareMt5(FakeMt5):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self._connected = False
                self._err = (0, "OK")
                self.init_calls = 0

            def initialize(self, timeout=10000):
                self._connected = True
                self.init_calls += 1
                return True

            def shutdown(self):
                self._connected = False

            def last_error(self):
                return self._err

            def copy_rates_range(self, _sym, _tf, ws, we):
                if not self._connected:
                    self._err = (-10004, "No IPC connection")
                    return None
                base = int(ws.timestamp())
                return [
                    {"time": base + i * 3600, "open": 1.1, "high": 1.101, "low": 1.099, "close": 1.1, "spread": 8}
                    for i in range(5)
                ]

        mt5 = ShutdownAwareMt5(equity=10000.0)
        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            history_retry_wait=0.0,
            history_max_retries=2,
            now_fn=lambda: self.now,
        )
        started = call_mcp_tool(app, "start_market_backtest", {"login": self.LOGIN, "server": self.SERVER, "symbol": "EURUSDm"})
        self.assertEqual(started["status"], "started")

        deadline = _time.time() + 10.0
        snap = None
        while _time.time() < deadline:
            snap = call_mcp_tool(app, "get_backtest_status", {"login": self.LOGIN, "server": self.SERVER})
            if snap["job"]["status"] != "running":
                break
            _time.sleep(0.05)

        self.assertEqual(snap["job"]["status"], "completed")
        cov = snap["results"]["EURUSDm"]["dataCoverage"]
        # Before the fix, every timeframe returned 0 bars because MT5 was already shut down.
        self.assertGreater(cov["M15"]["barCount"], 0)
        self.assertGreater(cov["H1"]["barCount"], 0)
        self.assertGreater(cov["H4"]["barCount"], 0)
        # Re-initialized once for prepare + each chunk fetch, and always left shut down.
        self.assertGreater(mt5.init_calls, 3)
        self.assertFalse(mt5._connected)

    def test_backtest_reports_last_error_when_data_unreadable(self):
        import time as _time

        class UnreadableMt5(FakeMt5):
            def last_error(self):
                return (-10001, "History unreachable")

            def copy_rates_range(self, *_args):
                return None

        mt5 = UnreadableMt5(equity=10000.0)
        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            history_retry_wait=0.0,
            history_max_retries=2,
            now_fn=lambda: self.now,
        )
        call_mcp_tool(app, "start_market_backtest", {"login": self.LOGIN, "server": self.SERVER, "symbol": "EURUSDm"})

        deadline = _time.time() + 10.0
        snap = None
        while _time.time() < deadline:
            snap = call_mcp_tool(app, "get_backtest_status", {"login": self.LOGIN, "server": self.SERVER})
            if snap["job"]["status"] != "running":
                break
            _time.sleep(0.05)

        self.assertEqual(snap["job"]["status"], "failed")
        err = snap["job"]["error"]
        self.assertIn("could not be read", err.lower())
        self.assertIn("History unreachable", err)
        self.assertNotIn("broker history too short", err.lower())
        self.assertNotIn("profitable", err.lower())

        # Also verify the diagnostic helper itself does not say "broker history too short" on read failure.
        issue, _fix = bridge["_diagnose_history_issue"](
            timeframe="H1", bar_count=0, min_required=1000, span_days=0,
            terminal_connected=True, max_bars=100000,
            last_error=(-10001, "History unreachable"), read_failed=True,
        )
        self.assertIn("could not be read", issue.lower())
        self.assertIn("History unreachable", issue)

    def test_backtest_stops_if_account_changes_mid_download(self):
        import time as _time

        class SwitchingMt5(FakeMt5):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.switched = False

            def account_info(self):
                return Row(
                    login=99999999 if self.switched else 12345678, server="Exness-MT5Trial",
                    company="Exness Technologies Ltd", trade_mode=self.trade_mode,
                    currency="USD", currency_digits=2, equity=self.equity, balance=self.balance,
                )

            def copy_rates_range(self, _sym, _tf, ws, _we):
                self.switched = True
                base = int(ws.timestamp())
                return [
                    {"time": base + i * 3600, "open": 1.1, "high": 1.101, "low": 1.099, "close": 1.1, "spread": 8}
                    for i in range(3)
                ]

        mt5 = SwitchingMt5(equity=10000.0)
        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            history_retry_wait=0.0,
            history_max_retries=2,
            now_fn=lambda: self.now,
        )
        call_mcp_tool(app, "start_market_backtest", {"login": self.LOGIN, "server": self.SERVER, "symbol": "EURUSDm"})

        deadline = _time.time() + 10.0
        snap = None
        while _time.time() < deadline:
            snap = call_mcp_tool(app, "get_backtest_status", {"login": self.LOGIN, "server": self.SERVER})
            if snap["job"]["status"] != "running":
                break
            _time.sleep(0.05)

        self.assertEqual(snap["job"]["status"], "failed")
        self.assertIn("changed", snap["job"]["error"].lower())


class RobustnessAndQueueTests(unittest.TestCase):
    LOGIN = "12345678"
    SERVER = "Exness-MT5Trial"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "paired.json"
        self.demo_state = Path(self.tmp.name) / "demo.json"
        self.bt_store = Path(self.tmp.name) / "backtests.json"
        self.now = 1767268800.0

    def tearDown(self):
        self.tmp.cleanup()

    def test_m1_intrabar_resolution_and_conservative_fallback(self):
        fn = bridge["_resolve_intrabar_hit"]
        parent = {"time": 1000, "low": 1.0900, "high": 1.1200}
        # Without M1, both SL and TP hit inside parent -> conservatively assume SL first.
        hit_no_m1 = fn("Buy", 1.0950, 1.1150, parent, 0.0, 0.0, None)
        self.assertEqual(hit_no_m1[0], "SL")

        # With M1 showing TP reached first (minute 1) before SL (minute 2) -> returns TP.
        m1 = [
            {"time": 1000, "low": 1.1000, "high": 1.1160},
            {"time": 1060, "low": 1.0940, "high": 1.1020},
        ]
        hit_m1 = fn("Buy", 1.0950, 1.1150, parent, 0.0, 0.0, m1)
        self.assertEqual(hit_m1[0], "TP")

    def test_verdict_boundaries_great_good_failed_and_recheck(self):
        cls = bridge["_classify_backtest_verdict"]
        base_older = {"trades": 50, "netAbs": 10.0}

        # GREAT: newest trades >= 30, PF >= 1.2, net > 0, DD <= 10%, older profitable
        v, reasons, ned = cls(base_older, {"trades": 30, "netAbs": 50.0, "profitFactor": 1.2, "maxDdPct": 10.0})
        self.assertEqual(v, "GREAT")
        self.assertEqual(reasons, [])
        self.assertFalse(ned)

        # GOOD: PF 1.19 (below 1.2, >= 1.1)
        v, reasons, ned = cls(base_older, {"trades": 30, "netAbs": 20.0, "profitFactor": 1.19, "maxDdPct": 9.9})
        self.assertEqual(v, "GOOD")
        self.assertIn("thin", " ".join(reasons).lower())
        self.assertFalse(ned)

        # GOOD boundary: PF == 1.1
        v, _, ned = cls(base_older, {"trades": 30, "netAbs": 1.0, "profitFactor": 1.1, "maxDdPct": 10.0})
        self.assertEqual(v, "GOOD")
        self.assertFalse(ned)

        # FAILED: PF == 1.09
        v, reasons, ned = cls(base_older, {"trades": 30, "netAbs": 1.0, "profitFactor": 1.09, "maxDdPct": 5.0})
        self.assertEqual(v, "FAILED")
        self.assertFalse(ned)
        self.assertIn("profit factor", " ".join(reasons).lower())

        # FAILED: DD > 10%
        v, reasons, ned = cls(base_older, {"trades": 40, "netAbs": 50.0, "profitFactor": 1.5, "maxDdPct": 10.1})
        self.assertEqual(v, "FAILED")
        self.assertFalse(ned)
        self.assertIn("drawdown", " ".join(reasons).lower())

        # FAILED: older not profitable
        v, reasons, ned = cls({"trades": 50, "netAbs": 0.0}, {"trades": 40, "netAbs": 50.0, "profitFactor": 1.5, "maxDdPct": 5.0})
        self.assertEqual(v, "FAILED")
        self.assertFalse(ned)
        self.assertIn("older", " ".join(reasons).lower())

        # FAILED with "Not enough data to judge": newest trades == 29 (never says lost money)
        v, reasons, ned = cls(base_older, {"trades": 29, "netAbs": 50.0, "profitFactor": 2.0, "maxDdPct": 2.0})
        self.assertEqual(v, "FAILED")
        self.assertTrue(ned)
        msg = " ".join(reasons)
        self.assertIn("Not enough data to judge", msg)
        self.assertNotIn("not profitable", msg.lower())

        # Recheck upgrades/downgrades saved legacy records using actual older/newer segments.
        rechecked = bridge["_recheck_strategy_entry"](
            {
                "verdict": "WEAK",
                "status": "FAILED",
                "passed": False,
                "older": base_older,
                "newer": {"trades": 35, "netAbs": 15.0, "profitFactor": 1.15, "maxDdPct": 6.0},
                "testedAt": int(self.now),
                "expiresAt": int(self.now) + bridge["BACKTEST_PASS_TTL_SECONDS"],
            },
            now=self.now,
        )
        self.assertEqual(rechecked["verdict"], "GOOD")
        self.assertTrue(rechecked["passed"])
        self.assertTrue(rechecked["validPass"])

    def test_research_equity_and_failed_verdict_never_unlock_bot_and_good_starts_demo_trial(self):
        mt5 = FakeMt5(equity=100.0)
        info = mt5.symbol_info("EURUSDm")
        key = bridge["_account_key"](self.SERVER, self.LOGIN)

        # 1) FAILED verdict stored in live accounts must NOT unlock the bot.
        bridge["save_backtest_store"](self.bt_store, {
            "accounts": {
                key: {
                    "EURUSDm": {
                        "symbol": "EURUSDm",
                        "strategies": {
                            "trend_breakout": {
                                "strategyId": "trend_breakout",
                                "status": "FAILED",
                                "verdict": "FAILED",
                                "passed": False,
                                "older": {"trades": 40, "netAbs": 20.0},
                                "newer": {"trades": 35, "netAbs": 5.0, "profitFactor": 1.05, "maxDdPct": 4.0},
                                "reasons": ["Profit factor too low"],
                                "testedAt": int(self.now),
                                "expiresAt": int(self.now) + bridge["BACKTEST_PASS_TTL_SECONDS"],
                                "configHash": bridge["_backtest_config_hash"]("EURUSDm", info, "trend_breakout"),
                            }
                        },
                    }
                }
            },
            # 2) GREAT verdict inside researchAccounts must NEVER unlock the bot.
            "researchAccounts": {
                key: {
                    "EURUSDm": {
                        "symbol": "EURUSDm",
                        "isResearch": True,
                        "strategies": {
                            "trend_breakout": {
                                "strategyId": "trend_breakout",
                                "status": "GREAT",
                                "verdict": "GREAT",
                                "passed": True,
                                "isResearch": True,
                                "older": {"trades": 40, "netAbs": 50.0},
                                "newer": {"trades": 35, "netAbs": 40.0, "profitFactor": 1.5, "maxDdPct": 4.0},
                                "reasons": [],
                                "testedAt": int(self.now),
                                "expiresAt": int(self.now) + bridge["BACKTEST_PASS_TTL_SECONDS"],
                                "configHash": bridge["_backtest_config_hash"]("EURUSDm", info, "trend_breakout"),
                            }
                        },
                    }
                }
            },
        })
        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            now_fn=lambda: self.now,
        )
        res = call_mcp_tool(app, "start_demo_bot", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(res["status"], "not_backtested")
        self.assertIn("FAILED", res["message"])

        # 3) GOOD verdict allows starting as "Demo trial" and tracks trades/net result.
        bridge["save_backtest_store"](self.bt_store, {
            "accounts": {
                key: {
                    "EURUSDm": {
                        "symbol": "EURUSDm",
                        "strategies": {
                            "trend_breakout": {
                                "strategyId": "trend_breakout",
                                "status": "GOOD",
                                "verdict": "GOOD",
                                "passed": True,
                                "older": {"trades": 40, "netAbs": 20.0},
                                "newer": {"trades": 35, "netAbs": 12.0, "profitFactor": 1.15, "maxDdPct": 5.0},
                                "reasons": [],
                                "testedAt": int(self.now),
                                "expiresAt": int(self.now) + bridge["BACKTEST_PASS_TTL_SECONDS"],
                                "configHash": bridge["_backtest_config_hash"]("EURUSDm", info, "trend_breakout"),
                            }
                        },
                    }
                }
            }
        })
        mt5.deals = [
            Row(ticket=1, position_id=10, magic=bridge["BOT_MAGIC"], entry=1, time=int(self.now) + 60,
                symbol="EURUSDm", type=1, volume=0.01, price=1.101, profit=12.5, commission=-0.5, swap=0.0, fee=0.0),
        ]
        res_good = call_mcp_tool(app, "start_demo_bot", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(res_good["status"], "ok")
        self.assertTrue(res_good.get("demoTrial"))
        state = call_mcp_tool(app, "get_demo_trading_state", {"login": self.LOGIN, "server": self.SERVER})
        self.assertTrue(state["demoTrial"]["active"])
        self.assertEqual(state["demoTrial"]["label"], "Demo trial")
        self.assertEqual(state["demoTrial"]["trades"], 1)
        self.assertAlmostEqual(state["demoTrial"]["netResult"], 12.0)
        call_mcp_tool(app, "stop_demo_bot", {"login": self.LOGIN, "server": self.SERVER})

    def test_all_markets_queue_isolates_errors_and_persists_pause_across_restart(self):
        import time as _time

        class MultiMt5(FakeMt5):
            def symbols_get(self):
                return [Row(name="BADSYM"), Row(name="EURUSDm")]

            def symbol_info(self, name):
                if name == "BADSYM":
                    return None
                return super().symbol_info(name)

            def copy_rates_range(self, _sym, _tf, ws, _we):
                base = int(ws.timestamp())
                return [
                    {"time": base + i * 3600, "open": 1.1, "high": 1.101, "low": 1.099, "close": 1.1, "spread": 8}
                    for i in range(5)
                ]

        mt5 = MultiMt5(equity=10000.0)
        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            history_retry_wait=0.0,
            history_max_retries=1,
            now_fn=lambda: self.now,
        )
        started = call_mcp_tool(app, "start_all_markets_backtest", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(started["status"], "started")
        self.assertEqual(started["total"], 2)

        deadline = _time.time() + 10.0
        snap = None
        while _time.time() < deadline:
            snap = call_mcp_tool(app, "get_backtest_status", {"login": self.LOGIN, "server": self.SERVER})
            if snap["queue"]["status"] in ("completed", "canceled"):
                break
            _time.sleep(0.05)

        self.assertEqual(snap["queue"]["status"], "completed")
        # BADSYM failed without stopping EURUSDm.
        self.assertEqual(snap["queue"]["errorCount"], 1)
        self.assertIn("BADSYM", snap["queue"]["errors"])
        self.assertIn("EURUSDm", snap["results"])
        self.assertEqual(snap["summary"]["marketsTested"], 1)
        self.assertIn("luck", snap["summary"]["warning"].lower())

        # Restart recovery: a persisted "running" queue loads as "paused" with pending items intact.
        q_path = self.bt_store.with_name("backtest-queue.json")
        key = bridge["_account_key"](self.SERVER, self.LOGIN)
        bridge["_atomic_write_json"](q_path, {
            "status": "running", "accountKey": key, "total": 3,
            "completed": ["EURUSDm"], "pending": ["GBPUSDm", "USDJPYm"],
            "errors": {}, "researchEquity": None, "updatedAt": int(self.now),
        })
        app2 = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            history_retry_wait=0.0,
            history_max_retries=1,
            now_fn=lambda: self.now,
        )
        snap2 = call_mcp_tool(app2, "get_backtest_status", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual(snap2["queue"]["status"], "paused")
        self.assertEqual(snap2["queue"]["pendingCount"], 2)


class DayTradingRulesTests(unittest.TestCase):
    LOGIN = "12345678"
    SERVER = "Exness-MT5Trial"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "paired.json"
        self.demo_state = Path(self.tmp.name) / "demo.json"
        self.bt_store = Path(self.tmp.name) / "backtests.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_entries_restricted_to_08_00_to_16_00_utc(self):
        # 2026-01-02 16:00 UTC must be refused.
        at_16 = 1767369600.0
        mt5 = FakeMt5(equity=10000.0)
        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            now_fn=lambda: at_16,
        )
        res = call_mcp_tool(app, "place_demo_order", {"login": self.LOGIN, "server": self.SERVER, "side": "Buy", "request_id": "dt-16"})
        self.assertEqual(res["status"], "outside_session")
        self.assertEqual(mt5.send_calls, [])

    def test_closes_all_bot_positions_at_17_00_utc_even_when_blocked_and_ignores_foreign(self):
        # 2026-01-02 17:00 UTC
        at_17 = 1767373200.0
        bot_pos = Row(ticket=501, symbol="EURUSDm", type=0, volume=0.01, magic=bridge["BOT_MAGIC"], time=int(at_17) - 3600)
        foreign_pos = Row(ticket=502, symbol="EURUSDm", type=0, volume=0.01, magic=999999, time=int(at_17) - 3600)
        mt5 = FakeMt5(positions=[bot_pos, foreign_pos], equity=10000.0)
        app = bridge["create_bridge"](
            mt5, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            now_fn=lambda: at_17,
        )
        # Even with new orders blocked, 17:00 UTC close runs.
        call_mcp_tool(app, "set_demo_orders_blocked", {"login": self.LOGIN, "server": self.SERVER, "blocked": True})
        call_mcp_tool(app, "get_demo_trading_state", {"login": self.LOGIN, "server": self.SERVER})
        closed_tickets = [c.get("position") for c in mt5.send_calls]
        self.assertEqual(closed_tickets, [501])

    def test_closes_earlier_day_position_when_bot_is_stopped_and_alerts_if_market_closed(self):
        # 2026-01-02 10:00 UTC; bot position opened 2026-01-01 12:00 UTC (earlier day).
        now_ts = 1767348000.0
        yesterday_ts = 1767268800
        old_bot_pos = Row(ticket=601, symbol="EURUSDm", type=0, volume=0.01, magic=bridge["BOT_MAGIC"], time=yesterday_ts)
        mt5_closed = FakeMt5(positions=[old_bot_pos], equity=10000.0, send_retcode=10018, send_comment="Market closed")
        app = bridge["create_bridge"](
            mt5_closed, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            now_fn=lambda: now_ts,
        )
        self.assertFalse(app._bot.snapshot()["running"])
        call_mcp_tool(app, "verify_mt5_account", {"login": self.LOGIN, "server": self.SERVER})
        snap = app._bot.snapshot()
        self.assertIn("market closed", (snap["lastError"] or "").lower())
        self.assertIn("reopens", (snap["lastError"] or "").lower())

        # When market reopens (retcode OK), verifying closes the earlier-day position while bot stays stopped.
        mt5_open = FakeMt5(positions=[old_bot_pos], equity=10000.0)
        app2 = bridge["create_bridge"](
            mt5_open, ORIGIN, allow_demo_trading=True,
            store_path=self.store, demo_state_path=self.demo_state, backtest_store_path=self.bt_store,
            news_provider=lambda now: {"updatedAt": now, "events": []},
            now_fn=lambda: now_ts,
        )
        call_mcp_tool(app2, "verify_mt5_account", {"login": self.LOGIN, "server": self.SERVER})
        self.assertEqual([c.get("position") for c in mt5_open.send_calls], [601])
        self.assertFalse(app2._bot.snapshot()["running"])


if __name__ == "__main__":
    unittest.main()
