import unittest
from datetime import datetime, timezone

from earnings_clock import scheduled_label, watch_window, record_first_observation


class ClockTests(unittest.TestCase):
    def test_amc_window_after_different_dst_offsets(self):
        report = {"date": "2026-11-03", "hour": "amc"}
        self.assertTrue(watch_window(
            {"AMD": [report]}, {"AMD"},
            datetime(2026, 11, 3, 21, 15, tzinfo=timezone.utc)))
        self.assertFalse(watch_window(
            {"AMD": [report]}, {"AMD"},
            datetime(2026, 11, 3, 20, 59, tzinfo=timezone.utc)))
        # Junho: New York em UTC-4
        june = {"date": "2026-06-02", "hour": "amc"}
        self.assertTrue(watch_window(
            {"AMD": [june]}, {"AMD"},
            datetime(2026, 6, 2, 20, 1, tzinfo=timezone.utc)))

    def test_does_not_invent_minute_or_timezone_for_foreign(self):
        label = scheduled_label({"date": "2026-11-03", "hour": "amc"}, "FORA_EUA")
        self.assertIn("confirmar fuso", label)
        self.assertIn("hora exata da divulgação NÃO confirmada",
                      scheduled_label({"hour": "amc"}, "NASDAQ"))
        self.assertIn("não confirmado", scheduled_label({"hour": "tbd"}, "NASDAQ"))
        portugal = scheduled_label(
            {"date": "2026-11-03", "hour": "amc"}, "NASDAQ"
        )
        self.assertIn("Portugal:", portugal)
        self.assertIn("03/11 21:00", portugal)
        self.assertIn("04/11 01:30", portugal)

    def test_unknown_session_cannot_trigger_fast_poll(self):
        report = {"date": "2026-11-03", "hour": "não confirmada"}
        self.assertFalse(watch_window(
            {"AMD": [report]}, {"AMD"},
            datetime(2026, 11, 3, 22, tzinfo=timezone.utc)))
        self.assertFalse(watch_window(
            {"AMD": [{"date": "2026-11-03", "hour": "amc"}]}, {"TSLA"},
            datetime(2026, 11, 3, 22, tzinfo=timezone.utc)))

    def test_first_seen_is_not_publication_time(self):
        moment = datetime(2026, 11, 3, 21, 17, tzinfo=timezone.utc)
        calendar = {"AMD": [{
            "date": "2026-11-03", "hour": "amc",
            "eps_actual": 1.0, "rev_actual": 2.0,
        }]}
        cache = {}
        first = record_first_observation(cache, calendar, {"AMD"}, moment)
        self.assertEqual(len(first), 1)
        self.assertFalse(first[0]["actual_publication_timestamp_verified"])
        self.assertEqual(
            first[0]["first_seen_utc"], "2026-11-03T21:17:00+00:00")
        self.assertEqual(
            record_first_observation(cache, calendar, {"AMD"}, moment), [])

    def test_missing_actuals_not_marked(self):
        moment = datetime(2026, 11, 3, 21, 17, tzinfo=timezone.utc)
        cache = {}
        self.assertEqual(record_first_observation(
            cache, {"AMD": [{"date": "2026-11-03", "hour": "amc",
                            "eps_actual": None, "rev_actual": 2.0}]},
            {"AMD"}, moment), [])


if __name__ == "__main__":
    unittest.main()
