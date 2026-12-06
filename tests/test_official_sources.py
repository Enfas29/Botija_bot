import unittest
from datetime import datetime, timedelta, timezone

from official_sources import (
    public_host, feed_entries, classify_title, kind, FeedFinder, recent,
    looks_like_published_results
)


class OfficialSourcesTests(unittest.TestCase):
    def test_public_host(self):
        self.assertTrue(public_host("https://investor.nvidia.com/rss", "www.nvidia.com"))
        self.assertFalse(public_host("https://evil-nvidia.com/rss", "nvidia.com"))
        self.assertFalse(public_host("http://investor.nvidia.com/rss", "nvidia.com"))
        self.assertFalse(public_host("https://127.0.0.1/a"))
        self.assertFalse(public_host("https://localhost/a"))
    def test_sec_categories(self):
        self.assertEqual(kind("10-Q", ""), "Relatório trimestral")
        self.assertEqual(kind("8-K", "2.02,9.01"), "Resultados financeiros divulgados")
    def test_distinguish_release_from_preview(self):
        self.assertTrue(looks_like_published_results("AMD Reports Quarterly Earnings Results"))
        self.assertFalse(looks_like_published_results("AMD To Report Quarterly Earnings"))
        self.assertFalse(looks_like_published_results("AMD Announces Earnings Call Date"))

    def test_rss_recent_and_verified(self):
        pub = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S GMT")
        rss = f"""<rss><channel>
        <item><title>Quarterly revenue news</title>
        <link>https://investor.example.com/quarter</link>
        <pubDate>{pub}</pubDate></item>
        <item><title>Offsite</title>
        <link>https://news.example.org/trick</link>
        <pubDate>{pub}</pubDate></item>
        </channel></rss>"""
        entries = feed_entries(rss.encode("utf-8"), "example.com")
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["title"], "Quarterly revenue news")
    def test_atom_entry(self):
        pub = datetime.now(timezone.utc).isoformat()
        feed = f"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
          <title>Quarterly results</title><link href="https://example.com/news"/>
          <published>{pub}</published>
        </entry></feed>"""
        self.assertEqual(len(feed_entries(feed.encode(), "example.com")), 1)
    def test_feed_finder(self):
        finder = FeedFinder()
        finder.feed('<link rel="alternate" type="application/rss+xml" href="/rss.xml">')
        self.assertEqual(finder.links, ["/rss.xml"])
    def test_title_not_signal(self):
        self.assertEqual(classify_title("Acquisition completed"), "Estratégia / negócio")
    def test_recent(self):
        past = (datetime.now(timezone.utc) - timedelta(hours=12)).isoformat()
        self.assertTrue(recent(past, 24))
        self.assertFalse(recent(past, 2))


if __name__ == "__main__":
    unittest.main()
