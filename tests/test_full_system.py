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

    def test_fast_check_detects_new_results_only_once(self):
        day = "2026-11-03"
        cache = {
            "earnings": {
                "at": "2026-11-03T20:50:00+00:00",
                "events": {"AMD": [
                    {"date": day, "hour": "amc",
                     "eps_actual": None, "rev_actual": None}
                ]}
            },
            "us_watch_symbols": ["AMD"]
        }
        def update_calendar(target, key, force_refresh=False):
            self.assertTrue(force_refresh)
            target["earnings"] = {
                "at": "2026-11-03T21:17:00+00:00",
                "events": {"AMD": [
                    {"date": day, "hour": "amc",
                     "eps_actual": 1.0, "rev_actual": 100.0}
                ]}
            }
            return target["earnings"]["events"]
        with (
            patch.object(monitor, "watch_window", return_value=True),
            patch.object(monitor, "earnings", side_effect=update_calendar),
            patch.object(monitor, "run_cycle", return_value=None) as cycle,
            patch.object(monitor, "save_cache", return_value=None),
            patch.object(monitor, "now", return_value=datetime(
                2026, 11, 3, 21, 17, tzinfo=timezone.utc)),
            patch.dict("os.environ", {"FINNHUB_API_KEY": "fictional-test-key"}, clear=False),
        ):
            self.assertTrue(monitor.poll_fast_earnings(cache, self.wallet))
            self.assertFalse(monitor.poll_fast_earnings(cache, self.wallet))
        cycle.assert_called_once()
        found = cache["first_observed_results"]["AMD:2026-11-03"]
        self.assertEqual(found["first_seen_utc"], "2026-11-03T21:17:00+00:00")
        self.assertFalse(found["actual_publication_timestamp_verified"])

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
            patch.dict("os.environ", {
                "FINNHUB_API_KEY": "", "SEND_DAILY_SUMMARY": "1",
                "PAPER_REQUIRE_RECENT_DETECTION": "0",
            }, clear=False),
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
        self.assertTrue((self.root / "catalogo_fontes_empresas.csv").is_file())
        status = json.loads((self.root / "estado_botija.json").read_text())
        self.assertEqual(status["hip3_contracts"], 3)
        self.assertEqual(status["stock_contracts"], 2)
        self.assertEqual(status["unknown_contracts"], 1)
        self.assertEqual(status["earnings_today"], 1)
        self.assertEqual(status["catalogo_fontes"]["empresas_no_catalogo"], 1)
        self.assertEqual(status["catalogo_fontes"]["paginas_resultados_ir_confirmadas"], 1)
        self.assertEqual(status["automated_estimates_provider"], "Finnhub")
        self.assertEqual(status["guidance_structured_events"], 0)
        data = (self.root / "alertas.csv").read_text(encoding="utf-8-sig")
        self.assertIn("guidance_estado", data)
        self.assertIn("fonte_comunicado_oficial", data)
        self.assertIn("atraso_deteccao_minutos", data)


if __name__ == "__main__":
    unittest.main()
