import unittest
from datetime import date
from unittest.mock import patch
from monitor import surprise, risk_example, parse_symbols, relevant_dates, assess, analyst_score


class BotijaTests(unittest.TestCase):
    def test_surp_positive(self):
        self.assertEqual(surprise(110, 100), (1, 10))
    def test_surp_negative(self):
        self.assertEqual(surprise(90, 100), (-1, -10))
    def test_surp_missing(self):
        self.assertEqual(surprise(None, 100), (0, None))
    def test_surp_zero_estimate(self):
        self.assertEqual(surprise(2, 0), (0, None))
    def test_risk_long(self):
        r = risk_example(100, "LONG")
        self.assertEqual(r["margin"], 100)
        self.assertEqual(r["stop"], 98)
        self.assertEqual(r["take"], 104)
    def test_risk_short(self):
        r = risk_example(100, "SHORT")
        self.assertEqual(r["stop"], 102)
        self.assertEqual(r["take"], 96)
    def test_directory_excludes_etf(self):
        text = ("Symbol|Security Name|Test Issue|ETF\n"
                "NVDA|NVIDIA Corporation - Common Stock|N|N\n"
                "SMH|Semiconductor ETF|N|Y\n")
        data = parse_symbols(text, "NASDAQ")
        self.assertIn("NVDA", data)
        self.assertNotIn("SMH", data)
    def test_calendar_future(self):
        recent, future = relevant_dates([
            {"date": "2026-12-01", "eps_actual": 2},
            {"date": "2026-12-04", "eps_actual": None, "rev_actual": None},
        ], date(2026, 12, 2))
        self.assertEqual(recent["date"], "2026-12-01")
        self.assertEqual(future["date"], "2026-12-04")
    def test_no_report_no_signal(self):
        market = {"volume24": 2000000, "mark": 100, "usdc": True}
        rating = {"period": date.today().isoformat(), "strongBuy": 9, "buy": 9, "hold": 1}
        self.assertEqual(assess(market, None, rating, 100000)[0], "SEM_RELATORIO")
    def test_positive_report_research_only(self):
        market = {"volume24": 2000000, "mark": 100, "usdc": True}
        rating = {"period": date.today().isoformat(), "strongBuy": 7, "buy": 8, "hold": 1}
        label = assess(market, {"eps_actual": 1.1, "eps_est": 1.0,
                                "rev_actual": 110, "rev_est": 100}, rating, 100000)[0]
        self.assertEqual(label, "OBSERVAR_LONG")
    def test_no_liquidity_blocks(self):
        market = {"volume24": 1, "mark": 100, "usdc": True}
        rating = {"period": date.today().isoformat(), "strongBuy": 7, "buy": 8, "hold": 1}
        label = assess(market, {"eps_actual": 1.1, "eps_est": 1.0,
                                "rev_actual": 110, "rev_est": 100}, rating, 100000)[0]
        self.assertEqual(label, "RISCO_LIQUIDEZ_OU_COLATERAL")
    def test_stale_analysts(self):
        score, message = analyst_score({"period": "2020-01-01", "strongBuy": 15})
        self.assertEqual(score, 0)


if __name__ == "__main__":
    unittest.main()
