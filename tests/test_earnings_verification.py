import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from earnings_verification import (
    guidance_for_event, guidance_surprise, load_guidance_file, official_info,
    record_official,
)

DAY = "2026-11-03"
BASE = {
    "metric": "revenue", "period": "2026-Q4", "unit": "USD_BILLIONS",
    "consensus": 10, "actual": 10.4,
    "consensus_captured_at": "2026-11-02T18:00:00+00:00",
    "source_url": "https://ir.example.com/quarter-results",
    "source_published_at": "2026-11-03T21:15:00+00:00",
}


class EarningsEvidenceTests(unittest.TestCase):
    def test_guidance_positive(self):
        value = guidance_surprise(BASE, DAY)
        self.assertEqual(value["status"], "VALIDADO_POR_DADOS_E_FONTE_DECLARADA")
        self.assertAlmostEqual(value["surprise_pct"], 4.0)
        self.assertEqual(value["direction"], "POSITIVO")

    def test_guidance_negative(self):
        value = guidance_surprise({**BASE, "actual": 9.5}, DAY)
        self.assertEqual(value["direction"], "NEGATIVO")
        self.assertEqual(value["surprise_pct"], -5.0)

    def test_blocks_no_previous_snapshot(self):
        value = guidance_surprise({
            **BASE, "consensus_captured_at": "2026-11-03T20:00:00+00:00"
        }, DAY)
        self.assertEqual(value["status"], "SEM_CONSENSO_PREVIO")
        self.assertIsNone(value["surprise_pct"])

    def test_blocks_unknown_unit_and_bad_url(self):
        self.assertEqual(guidance_surprise({**BASE, "unit": "UNITS"}, DAY)["status"],
                         "UNIDADE_INVALIDA")
        self.assertEqual(guidance_surprise({
            **BASE, "source_url": "http://localhost/private"
        }, DAY)["status"], "GUIDANCE_FONTE_INVALIDA")

    def test_rejects_missing_guidance_without_invention(self):
        self.assertEqual(guidance_for_event({}, "AMD", DAY)["status"],
                         "SEM_GUIDANCE_VALIDADO")

    def test_official_link_and_lag(self):
        cache = {}
        evidence = record_official(
            cache, "AMD", DAY, "company_rss",
            "https://ir.example.com/quarter-results",
            "2026-11-03T21:15:00+00:00",
            "2026-11-03T21:17:00+00:00", title="Quarterly earnings")
        self.assertIsNotNone(evidence)
        self.assertTrue(evidence["published_time_is_source_claim"])
        self.assertFalse(evidence["true_first_company_release_confirmed"])
        result = official_info(cache, "AMD", DAY, "2026-11-03T21:18:00+00:00")
        self.assertEqual(result["source"], "company_rss")
        self.assertEqual(result["delay_minutes"], 3.0)

    def test_only_earnings_source_and_no_unplausible_clock(self):
        self.assertIsNone(record_official({}, "AMD", DAY, "unverified_blog",
                          "https://example.com/a", "2026-11-03T21:15:00Z"))
        self.assertIsNone(record_official({}, "AMD", DAY, "company_rss",
                          "https://example.com/a",
                          "2026-11-03T21:15:00Z",
                          "2026-11-02T15:00:00Z"))

    def test_missing_file_returns_no_fabricated_data(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(load_guidance_file(Path(td)/"does_not_exist.json"), {})


if __name__ == "__main__":
    unittest.main()
