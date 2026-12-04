"""Classificação de mercados. Os mercados desconhecidos nunca desaparecem."""
import unittest
from stock_universe import (
    classify_hip3_markets, coverage_summary, coverage_rows,
)


class StockUniverseTests(unittest.TestCase):
    def setUp(self):
        self.markets = [
            {"coin": "xyz:NVDA", "dex": "xyz", "ticker": "NVDA", "usdc": True},
            {"coin": "mkts:AAPL", "dex": "mkts", "ticker": "AAPL", "usdc": True},
            {"coin": "xyz:SMSN", "dex": "xyz", "ticker": "SMSN", "usdc": True},
            {"coin": "xyz:SP500", "dex": "xyz", "ticker": "SP500", "usdc": True},
            {"coin": "io:ANTH", "dex": "io", "ticker": "ANTH", "usdc": True},
            {"coin": "xyz:XXNEW", "dex": "xyz", "ticker": "XXNEW", "usdc": True},
        ]
        self.directory = {
            "NVDA": {"company": "NVIDIA Corporation", "listing": "NASDAQ"},
            "AAPL": {"company": "Apple Inc", "listing": "NASDAQ"},
        }

    def test_includes_all_hyperliquid_contracts(self):
        result = classify_hip3_markets(self.markets, self.directory)
        self.assertEqual(len(result), 6)
        self.assertEqual(result[0]["asset_class"], "ACAO_EUA")
        self.assertTrue(result[0]["paper_eligible"])
        self.assertEqual(result[2]["asset_class"], "ACAO_INTERNACIONAL")
        self.assertFalse(result[2]["paper_eligible"])
        self.assertEqual(result[3]["asset_class"], "OUTRO_ATIVO")
        self.assertEqual(result[4]["asset_class"], "PRE_IPO_OU_ESPECIAL")
        self.assertEqual(result[5]["asset_class"], "NAO_IDENTIFICADO")

    def test_coverage_counts_unique_companies(self):
        classify_hip3_markets(self.markets, self.directory)
        self.assertEqual(coverage_summary(self.markets)["stock_contracts"], 3)
        self.assertEqual(coverage_summary(self.markets)["unique_companies_by_ticker"], 3)
        rows = coverage_rows(self.markets, "2026-12-04")
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[1]["contrato_hip3"], "mkts:AAPL")

    def test_exclusion_overrides_symbol_directory(self):
        us = dict(self.directory)
        us["SMH"] = {"company": "Wrong ETF", "listing": "NASDAQ"}
        us["STRC"] = {"company": "Wrong preferred security", "listing": "NASDAQ"}
        markets = [{"ticker": "SMH"}, {"ticker": "STRC"}]
        classify_hip3_markets(markets, us)
        self.assertTrue(all(not m["paper_eligible"] for m in markets))


if __name__ == "__main__":
    unittest.main()
