"""Teste sem rede: da descoberta HIP-3 à carteira e à auditoria."""
import json
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch

import monitor
from paper_wallet import PaperWallet


class FullSystemIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.wallet = PaperWallet(self.root / "wallet.sqlite3", initial_cash=1000)
        self.today = datetime.now(timezone.utc).date().isoformat()
        self.snapshot = (
            datetime.now(timezone.utc) - timedelta(days=1)
        ).isoformat()
        self.markets = [
            {"dex": "xyz", "coin": "xyz:NVDA", "ticker": "NVDA",
             "mark": 100, "volume24": 2_000_000, "usdc": True,
             "company": "", "listing": "", "funding": 0.0001,
             "max_leverage": 3},
            {"dex": "mkts", "coin": "mkts:NVDA", "ticker": "NVDA",
             "mark": 100, "volume24": 1_500_000, "usdc": True,
             "company": "", "listing": "", "funding": 0.0001,
             "max_leverage": 3},
            {"dex": "xyz", "coin": "xyz:XXNEW", "ticker": "XXNEW",
             "mark": 50, "volume24": 100_000, "usdc": True,
             "company": "", "listing": "", "funding": 0.0001,
             "max_leverage": 3},
        ]

    def tearDown(self):
        self.wallet.close()
        self.temp.cleanup()

    def test_calendar_keeps_numeric_international_symbols(self):
        value = {"earningsCalendar": [{
            "date": self.today,
            "hour": "amc",
            "symbol": "005930.KS",
            "epsActual": 2.0, "epsEstimate": 1.8,
            "revenueActual": 1000, "revenueEstimate": 950,
        }]}
        with (
            patch.object(monitor, "json_request", return_value=value),
            patch.dict("os.environ", {"FINNHUB_INTERNATIONAL": "1"}, clear=False)
        ):
            records = monitor.earnings({}, "test-key-not-real")
        self.assertIn("005930.KS", records)
        self.assertEqual(records["005930.KS"][0]["eps_actual"], 2.0)

    def test_all_markets_audited_one_trade_per_company(self):
        cache = {
            "pre_release_estimates": {
                f"NVDA:{self.today}": {
                    "eps_est": 1.0,
                    "rev_est": 1000.0,
                    "captured_at": self.snapshot,
                    "source": "finnhub",
                }
            }
        }
        calendar = {
            "NVDA": [{
                "date": self.today,
                "hour": "amc",
                "eps_actual": 1.2,
                "eps_est": 1.0,
                "rev_actual": 1200,
                "rev_est": 1000,
            }]
        }
        with (
            patch.object(monitor, "ROOT", self.root),
            patch.object(monitor, "CACHE", self.root / "cache.json"),
            patch.object(monitor, "discover_markets", return_value=(self.markets, [])),
            patch.object(monitor, "symbols", return_value={
                "NVDA": {"company": "NVIDIA Corporation", "listing": "NASDAQ"}
            }),
            patch.object(monitor, "earnings", return_value=calendar),
            patch.object(monitor, "analysts", return_value=None),
            patch.object(monitor, "monitor_companies", return_value={"companies": 1, "sec": 0, "ir": 0}),
            patch.object(monitor, "l2book", return_value={
                "bid": 100.0, "ask": 100.1, "spread": 0.1,
                "at": datetime.now(timezone.utc).isoformat()
            }),
            patch.dict("os.environ", {"FINNHUB_API_KEY": "", "SEND_DAILY_SUMMARY": "1"}, clear=False),
        ):
            monitor.run_cycle(cache, self.wallet)
        self.assertEqual(self.wallet.snapshot()["open"], 1)
        self.assertEqual(
            len(self.wallet.db.execute("SELECT id FROM paper_positions").fetchall()), 1)
        records = self.wallet.db.execute(
            "SELECT coin,status FROM paper_opportunities ORDER BY coin"
        ).fetchall()
        self.assertEqual(len(records), 2)
        self.assertEqual(
            {r["status"] for r in records},
            {"PAPER_ABERTA", "RECUSADA_EVENTO_JA_EXPERIMENTADO"}
        )
        self.assertTrue((self.root / "cobertura_hip3.csv").is_file())
        self.assertTrue((self.root / "alertas.csv").is_file())
        status = json.loads((self.root / "estado_botija.json").read_text())
        self.assertEqual(status["hip3_contracts"], 3)
        self.assertEqual(status["stock_contracts"], 2)
        self.assertEqual(status["unknown_contracts"], 1)
        self.assertEqual(status["earnings_today"], 1)


if __name__ == "__main__":
    unittest.main()
