"""Classificação de mercados. Os mercados desconhecidos nunca desaparecem."""
import unittest
from stock_universe import (
    classify_hip3_markets, coverage_summary, coverage_rows,
    profile_identifies_company, validate_international_reporting,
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

    def test_international_verified_only_with_exact_profile(self):
        from datetime import datetime, timezone
        market = [{"coin": "xyz:SMSN", "dex": "xyz",
                   "ticker": "SMSN", "usdc": True}]
        classify_hip3_markets(market, {})
        fetched = []
        def profile(candidate):
            fetched.append(candidate)
            return {"ticker": "005930.KS", "name": "Samsung Electronics Co., Ltd."}
        cache = {}
        result = validate_international_reporting(
            market, cache, profile,
            datetime(2026, 12, 4, tzinfo=timezone.utc))
        self.assertEqual(result["foreign_validated"], 1)
        self.assertEqual(fetched, ["005930.KS"])
        self.assertTrue(market[0]["paper_eligible"])
        self.assertEqual(market[0]["earnings_symbol"], "005930.KS")
        validate_international_reporting(
            market, cache, profile,
            datetime(2026, 12, 5, tzinfo=timezone.utc))
        self.assertEqual(len(fetched), 1)

    def test_international_wrong_company_remains_blocked(self):
        market = [{"coin": "xyz:SMSN", "ticker": "SMSN", "usdc": True}]
        classify_hip3_markets(market, {})
        cache = {}
        result = validate_international_reporting(
            market, cache, lambda _: {
                "ticker": "005930.KS", "name": "Different Company"
            })
        self.assertEqual(result["foreign_validated"], 0)
        self.assertFalse(market[0]["paper_eligible"])

    def test_cannot_trust_unverified_profile(self):
        self.assertFalse(profile_identifies_company(
            "000660.KS", "SK Hynix", {"ticker": "005930.KS", "name": "SK Hynix"}
        ))

    def test_exclusion_overrides_symbol_directory(self):
        us = dict(self.directory)
        us["SMH"] = {"company": "Wrong ETF", "listing": "NASDAQ"}
        us["STRC"] = {"company": "Wrong preferred security", "listing": "NASDAQ"}
        markets = [{"ticker": "SMH"}, {"ticker": "STRC"}]
        classify_hip3_markets(markets, us)
        self.assertTrue(all(not m["paper_eligible"] for m in markets))


if __name__ == "__main__":
    unittest.main()
