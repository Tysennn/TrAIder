import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace as Row


bridge = runpy.run_path(str(Path(__file__).resolve().parents[1] / "public" / "mt5-bridge.py"))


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
                       symbols_get=lambda **_: [symbol], copy_rates_from_pos=rates)
        data = bridge["read_overview"](terminal, Row(currency="USD", currency_digits=2), "EUR/USD", "15M")
        self.assertEqual(data["performance"]["currency"], "USD")
        self.assertEqual(data["market"]["symbol"], "EURUSDm")
        self.assertEqual(data["market"]["candles"][-1]["time"], latest["time"])

    def test_failed_reads_are_not_reported_as_zero(self):
        terminal = Row(history_deals_get=lambda *_: None, symbols_get=lambda **_: None)
        data = bridge["read_overview"](terminal, Row(currency="USD", currency_digits=2), "EUR/USD", "1H")
        self.assertEqual(data, {"performance": None, "market": None})


if __name__ == "__main__":
    unittest.main()
