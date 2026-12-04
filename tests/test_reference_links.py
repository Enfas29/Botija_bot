import unittest
from reference_links import links_for_company, research_rows, telegram_links


class ReferenceLinksTests(unittest.TestCase):
    def test_nvda_links(self):
        r = links_for_company('NVDA', 'NASDAQ', 'https://www.nvidia.com', 1045810)
        self.assertIn('0001045810', r['sec'])
        self.assertIn('NVDA/analysis', r['yahoo_analysts'])
        self.assertEqual('NVDA US Equity EE', r['bloomberg_terminal_ee'])
        self.assertEqual('NVDA US Equity EEB', r['bloomberg_terminal_eeb'])
        self.assertEqual('NAO_LIGADO_API', r['bloomberg_consensus_status'])
        self.assertEqual('CONSULTA_MANUAL_NAO_AUTOMATICA', r['bloomberg_role'])
        self.assertIn('markets/news.rss', r['bloomberg_news_rss_manual'])
        self.assertIn('NASDAQ%3ANVDA', r['tradingview_chart'])
        self.assertEqual('https://www.nvidia.com', r['company_website'])
    def test_no_cik_no_guess(self):
        r = links_for_company('AMD', 'NASDAQ')
        self.assertEqual('', r['sec_cik'])
        self.assertEqual('https://www.sec.gov/edgar/search/', r['sec'])
    def test_ticker_normalization(self):
        r = links_for_company('BRK.B', 'OUTRA_USA')
        self.assertIn('BRK-B', r['yahoo_analysts'])
        self.assertNotIn('NASDAQ%3A', r['tradingview_chart'])
        self.assertEqual('BRK.B US Equity EEB', r['bloomberg_terminal_eeb'])
    def test_bad_ticker(self):
        with self.assertRaises(ValueError):
            links_for_company('BAD\nTEXT')
    def test_invalid_website(self):
        r = links_for_company('AAPL', 'NASDAQ', 'http://localhost:8000')
        self.assertEqual('', r['company_website'])
    def test_catalog_cache(self):
        markets = [{'coin': 'xy:NVDA', 'company': 'NVIDIA', 'ticker': 'NVDA', 'listing': 'NASDAQ'}]
        cache = {'official_sources': {'sec_ticker_map': {'tickers': {'NVDA': {'cik': 1045810}}},
                                      'profiles': {'NVDA': {'website': 'https://www.nvidia.com'}}}}
        rows = research_rows(markets, cache)
        self.assertEqual(rows[0]['sec_cik'], '0001045810')
        self.assertIn('Documentos SEC', telegram_links('NVDA', 'NASDAQ', cache))
        self.assertIn('Bloomberg Terminal', telegram_links('NVDA', 'NASDAQ', cache))


if __name__ == '__main__':
    unittest.main()
