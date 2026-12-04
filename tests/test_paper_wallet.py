import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from paper_wallet import PaperWallet


class PaperWalletTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "wallet.sqlite3"
        self.wallet = PaperWallet(self.path, initial_cash=1000)
        self.quote = {"bid": 99.9, "ask": 100.1, "at": "test"}

    def tearDown(self):
        self.wallet.close()
        self.directory.cleanup()

    def test_initial_balance(self):
        state = self.wallet.snapshot()
        self.assertEqual(state["initial"], 1000)
        self.assertEqual(state["cash"], 1000)
        self.assertEqual(state["open"], 0)

    def test_open_long_and_prevent_duplicate(self):
        opened, reason = self.wallet.try_open(
            "abc:NVDA", "NVDA", "NVIDIA", "2026-12-01", "LONG", self.quote)
        self.assertEqual(reason, "aberta")
        self.assertGreater(opened, 0)
        self.assertEqual(self.wallet.snapshot()["open"], 1)
        self.assertEqual(self.wallet.try_open(
            "abc:NVDA", "NVDA", "NVIDIA", "2026-12-01", "LONG", self.quote)[1], "ja_experimentado")

    def test_persistence_restart(self):
        self.wallet.try_open("abc:NVDA", "NVDA", "NVIDIA", "2026-12-01", "SHORT", self.quote)
        self.wallet.close()
        self.wallet = PaperWallet(self.path, initial_cash=9000)
        self.assertEqual(self.wallet.snapshot()["initial"], 1000)
        self.assertEqual(self.wallet.snapshot()["open"], 1)

    def test_long_loss_close(self):
        self.wallet.try_open("abc:NVDA", "NVDA", "NVIDIA", "2026-12-01", "LONG", self.quote)
        events = self.wallet.update_open_positions(lambda _: {"bid": 90, "ask": 90.2})
        self.assertEqual(events[0][1], "STOP_ATINGIDO")
        self.assertLess(events[0][2], 0)
        self.assertLess(self.wallet.snapshot()["cash"], 1000)
        self.assertEqual(self.wallet.snapshot()["open"], 0)

    def test_short_profit_close(self):
        self.wallet.try_open("abc:NVDA", "NVDA", "NVIDIA", "2026-12-01", "SHORT", self.quote)
        events = self.wallet.update_open_positions(lambda _: {"bid": 90, "ask": 90.2})
        self.assertEqual(events[0][1], "TAKE_ATINGIDO")
        self.assertGreater(events[0][2], 0)
        self.assertEqual(self.wallet.snapshot()["open"], 0)

    def test_same_company_two_dexes_not_two_trades(self):
        self.assertEqual(self.wallet.try_open(
            "xyz:NVDA", "NVDA", "NVIDIA", "2026-12-01", "LONG", self.quote
        )[1], "aberta")
        self.assertEqual(self.wallet.try_open(
            "mkts:NVDA", "NVDA", "NVIDIA", "2026-12-01", "LONG", self.quote
        )[1], "evento_ja_experimentado")
        self.assertEqual(self.wallet.snapshot()["open"], 1)

    def test_outbox_persists(self):
        self.wallet.queue("test", "mensagem fictícia")
        self.wallet.close()
        self.wallet = PaperWallet(self.path)
        self.assertEqual(len(self.wallet.messages()), 1)
        self.wallet.mark_sent(self.wallet.messages()[0]["id"])
        self.assertEqual(len(self.wallet.messages()), 0)

    def test_invalid_quote(self):
        self.assertEqual(self.wallet.try_open(
            "abc:NVDA", "NVDA", "NVIDIA", "2026-12-01", "LONG",
            {"bid": 101, "ask": 100})[1], "spread_invalido")

    def test_summary_after_ten_closed_positions(self):
        for i in range(10):
            coin = f"stock:S{i}"
            pos, result = self.wallet.try_open(
                coin, f"S{i}", "Teste",
                "2026-12-01", "LONG", self.quote)
            self.assertEqual(result, "aberta")
            quote = (
                {"bid": 104.5, "ask": 104.6} if i < 7
                else {"bid": 95.0, "ask": 95.1}
            )
            closes = self.wallet.update_open_positions(lambda _: quote)
            self.assertEqual(len(closes), 1)
        batch = self.wallet.db.execute(
            "SELECT key, content FROM paper_outbox WHERE key LIKE 'batch:%'"
        ).fetchall()
        self.assertEqual(len(batch), 1)
        self.assertEqual(batch[0]["key"], "batch:1")
        self.assertIn("Positivas: 7", batch[0]["content"])
        self.assertIn("Negativas: 3", batch[0]["content"])
        self.assertIn("Taxa de acerto: 70.0%", batch[0]["content"])
        self.wallet.close()
        self.wallet = PaperWallet(self.path)
        self.assertEqual(self.wallet.queue_ten_trade_report(), True)
        self.assertEqual(self.wallet.db.execute(
            "SELECT COUNT(*) FROM paper_outbox WHERE key LIKE 'batch:%'"
        ).fetchone()[0], 1)

    def test_reserve_and_four_positions(self):
        for i in range(4):
            self.assertEqual(self.wallet.try_open(
                f"abc:{i}", f"ABC{i}", "Test Co.", "2026-12-01", "LONG", self.quote)[1], "aberta")
        self.assertEqual(self.wallet.try_open(
            "abc:fifth", "ABCF", "Test Co.", "2026-12-01", "LONG", self.quote)[1], "limite_posicoes")


if __name__ == "__main__":
    unittest.main()
