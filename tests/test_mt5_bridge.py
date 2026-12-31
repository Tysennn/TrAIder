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


if __name__ == "__main__":
    unittest.main()
