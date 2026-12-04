"""Testes para surpresa de resultados e limites da simulação."""
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from monitor import (
    assess, report_with_prior_consensus,
    snapshot_consensus_before_release, surprise,
)
from paper_wallet import PaperWallet, exit_price_for_margin_roi


class EarningsGatesTests(unittest.TestCase):
    def setUp(self):
        self.market = {"volume24": 2_000_000, "mark": 100, "usdc": True}
        self.buy_rating = {"period": date.today().isoformat(),
                           "strongBuy": 20, "buy": 10, "hold": 1}

    def test_strictly_positive_eps_and_sales(self):
        report = {"eps_actual": 1.20, "eps_est": 1.0,
                  "rev_actual": 1100, "rev_est": 1000}
        label = assess(self.market, report, None, 100000)[0]
        self.assertEqual(label, "OBSERVAR_LONG")

    def test_negative_eps_and_sales_short(self):
        report = {"eps_actual": .8, "eps_est": 1.0,
                  "rev_actual": 900, "rev_est": 1000}
        label = assess(self.market, report, self.buy_rating, 100000)[0]
        self.assertEqual(label, "OBSERVAR_SHORT")

    def test_opposite_surprises_not_trade(self):
        report = {"eps_actual": 1.2, "eps_est": 1.0,
                  "rev_actual": 900, "rev_est": 1000}
        label = assess(self.market, report, self.buy_rating, 100000)[0]
        self.assertEqual(label, "DADOS_MISTOS_OU_EM_LINHA")

    def test_one_missing_metric_not_trade(self):
        report = {"eps_actual": 1.2, "eps_est": 1.0,
                  "rev_actual": None, "rev_est": 1000}
        self.assertEqual(
            assess(self.market, report, self.buy_rating, 100000)[0],
            "SEM_COMPARACAO"
        )

    def test_invalid_surprise_not_trade(self):
        self.assertEqual(surprise("não disponível", "2"), (0, None))
        self.assertEqual(surprise("NaN", 1), (0, None))
        self.assertEqual(surprise(5, 0), (0, None))

    def test_freeze_prior_forecast_no_rewrite(self):
        tomorrow = date.today() + timedelta(days=1)
        forecast = {"date": tomorrow.isoformat(), "eps_actual": None,
                    "rev_actual": None, "eps_est": 1.5, "rev_est": 1000}
        cache = {}
        snapshots = snapshot_consensus_before_release(
            cache, {"NVDA": [forecast]}, date.today()
        )
        self.assertEqual(snapshots["NVDA:" + tomorrow.isoformat()]["eps_est"], 1.5)
        altered = {**forecast, "eps_est": 1.9, "rev_est": 1100}
        snapshot_consensus_before_release(
            cache, {"NVDA": [altered]}, date.today()
        )
        self.assertEqual(snapshots["NVDA:" + tomorrow.isoformat()]["eps_est"], 1.5)
        results = {**altered, "eps_actual": 1.8, "rev_actual": 1200}
        compared = report_with_prior_consensus(results, "NVDA", snapshots)
        self.assertEqual(compared["eps_est"], 1.5)
        self.assertEqual(compared["rev_est"], 1000)

    def test_no_same_day_snapshot(self):
        today = date.today()
        forecast = {"date": today.isoformat(), "eps_actual": None,
                    "rev_actual": None, "eps_est": 1.5, "rev_est": 1000}
        cache = {}
        snap = snapshot_consensus_before_release(cache, {"NVDA": [forecast]}, today)
        self.assertEqual(snap, {})
        self.assertIsNone(report_with_prior_consensus(forecast, "NVDA", snap))


class VirtualThreePercentTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.wallet = PaperWallet(Path(self.folder.name) / "virtual.sqlite3")
        self.quote = {"bid": 99.9, "ask": 100.1}

    def tearDown(self):
        self.wallet.close()
        self.folder.cleanup()

    def test_net_three_percent_both_directions(self):
        for direction in ("LONG", "SHORT"):
            entry = 100
            leverage = 1
            fee_pct = .05
            for desired in (-3, 3):
                exit_price = exit_price_for_margin_roi(
                    entry, direction, desired, leverage, fee_pct
                )
                sign = 1 if direction == "LONG" else -1
                net_pct = (sign * (exit_price - entry) / entry -
                           fee_pct / 100 * (1 + exit_price / entry)) * leverage * 100
                self.assertAlmostEqual(net_pct, desired, places=8)

    def test_virtual_stop_is_not_guaranteed_loss_cap(self):
        opened, reason = self.wallet.try_open(
            "stock:NVDA", "NVDA", "NVIDIA",
            (date.today() - timedelta(days=1)).isoformat(), "LONG", self.quote
        )
        self.assertEqual(reason, "aberta")
        position = self.wallet.open_positions()[0]
        loss_target = position["margin"] * .03
        events = self.wallet.update_open_positions(
            lambda coin: {"bid": 85, "ask": 85.1}
        )
        self.assertEqual(len(events), 1)
        self.assertLess(events[0][2], -loss_target)
        self.assertEqual(events[0][1], "STOP_ATINGIDO")


if __name__ == "__main__":
    unittest.main()
