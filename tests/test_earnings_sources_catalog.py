import unittest

from earnings_sources_catalog import build_source_registry, summary

class OfficialCatalogTests(unittest.TestCase):
    def test_verified_usa_and_regulators(self):
        markets = [
            {"ticker": "AMD", "company": "Advanced Micro Devices", "listing": "NASDAQ",
             "earnings_symbol": "AMD", "asset_class": "ACAO_EUA", "coin": "x:AMD"},
            {"ticker": "AMD", "company": "Advanced Micro Devices", "listing": "NASDAQ",
             "earnings_symbol": "AMD", "asset_class": "ACAO_EUA", "coin": "y:AMD"},
            {"ticker": "SMSN", "company": "Samsung Electronics", "listing": "FORA_EUA",
             "earnings_symbol": "005930.KS", "asset_class": "ACAO_INTERNACIONAL",
             "coin": "x:SMSN"},
            {"ticker": "TENCENT", "company": "Tencent Holdings", "listing": "FORA_EUA",
             "earnings_symbol": "0700.HK", "asset_class": "ACAO_INTERNACIONAL",
             "coin": "x:TENCENT"},
            {"ticker": "NEWCO", "company": "New Co", "listing": "NASDAQ",
             "earnings_symbol": "NEWCO", "asset_class": "ACAO_EUA", "coin": "x:NEWCO"},
        ]
        cache = {"official_sources": {
            "profiles": {"NEWCO": {"website": "https://newco.example.com"}},
            "feeds": {"NEWCO": {"url": "https://newco.example.com/rss"}},
            "sec_ticker_map": {"tickers": {"AMD": {"cik": 2488}}},
        }}
        rows = build_source_registry(markets, cache, sec_active=False)
        self.assertEqual(len(rows), 4)
        amd = next(r for r in rows if r["ticker_hip3"] == "AMD")
        self.assertIn("ir.amd.com/financial-information", amd["pagina_resultados_ir"])
        self.assertIn("0000002488", amd["url_regulador"])
        self.assertEqual(amd["mercados_hip3"], "x:AMD,y:AMD")
        self.assertFalse(amd["sec_ativa"])
        samsung = next(r for r in rows if r["ticker_hip3"] == "SMSN")
        self.assertEqual(samsung["fonte_regulatoria"], "OpenDART")
        self.assertEqual(samsung["fuso_publicacao"], "Asia/Seoul")
        self.assertEqual(samsung["pagina_resultados_ir"], "")
        tencent = next(r for r in rows if r["ticker_hip3"] == "TENCENT")
        self.assertEqual(tencent["fonte_regulatoria"], "HKEXnews")
        self.assertEqual(tencent["fuso_publicacao"], "Asia/Hong_Kong")
        newco = next(r for r in rows if r["ticker_hip3"] == "NEWCO")
        self.assertEqual(newco["estado_cobertura"],
                         "FEED_EMPRESARIAL_LOCALIZADO_IR_NAO_CONFIRMADA")
        self.assertEqual(summary(rows)["paginas_resultados_ir_confirmadas"], 1)
        self.assertEqual(summary(rows)["relatorios_com_extracao_automatica"], 0)

    def test_without_direct_source_does_not_invent_url(self):
        markets = [{"ticker": "TEST", "company": "Test Company", "listing": "NASDAQ",
                    "coin": "x:TEST", "earnings_symbol": "TEST"}]
        rows = build_source_registry(markets, {}, calendar={})
        self.assertEqual(rows[0]["pagina_resultados_ir"], "")
        self.assertEqual(rows[0]["estado_cobertura"],
                         "FONTE_DIRETA_POR_IDENTIFICAR")

if __name__ == "__main__":
    unittest.main()
