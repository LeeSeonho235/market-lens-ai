"""실제 계좌 정보나 외부 요청 없이 종목별 영향과 개인정보 표시 범위를 검증한다."""

import unittest

from src.alerts.stock_report import impact_lines, summary_line

FED = {"kind": "금리", "title": "Federal Reserve issues FOMC statement"}
CHIP = {
    "kind": "반도체 수출 규제",
    "title": "US tightens export controls on NVIDIA AI chips",
    "tickers": ["NVDA"],
}


class StockReportTest(unittest.TestCase):
    def test_group_masks_both_labels_and_membership_order(self):
        a = impact_lines(FED, ("TSLA", "AMD"), ("AAPL",))
        b = impact_lines(FED, ("AAPL",), ("AMD", "TSLA"))
        self.assertEqual(a, b)
        self.assertEqual(len(a), 3)
        self.assertNotRegex(" ".join(a), r"보유|관심")
        self.assertTrue(all("간접 영향" in line for line in a))

    def test_direct_mention_precedes_related_peer_and_skips_other_industries(self):
        a = impact_lines(CHIP, ("AMD",), ("TSLA", "nvda"), private=True)
        self.assertEqual(len(a), 2)
        self.assertIn("관심 NVDA · 직접 언급", a[0])
        self.assertIn("보유 AMD · 간접 영향", a[1])
        self.assertIn("적용되면", a[1])
        self.assertEqual(impact_lines(CHIP, (), ("TSLA",)), [])

    def test_watchlist_deduplication_and_private_precedence(self):
        lines = impact_lines(FED, (" tsla",), ("AAPL", "TSLA", "tsla"), private=True)
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("보유 TSLA"))
        self.assertIn("할부", lines[0])
        self.assertIn("아이폰", lines[1])
        self.assertEqual(impact_lines(FED, (), ()), [])
        self.assertEqual(impact_lines(FED, ("TSLA",), (), limit=0), [])

    def test_earnings_confirm_actual_title_instead_of_blind_ticker_matching(self):
        card = {
            "title": "Microsoft reports second quarter results",
            "kind": "실적",
            "tickers": ["NVDA", "MSFT"],
            "summary": "NVIDIA is mentioned here only.",
        }
        lines = impact_lines(card, ("NVDA",), ("MSFT",))
        self.assertEqual(len(lines), 1)
        self.assertIn("애저", lines[0])
        self.assertIn("MSFT", summary_line(card))
        self.assertNotIn("NVDA", summary_line(card))

    def test_product_mentions_do_not_become_company_announcements(self):
        a = impact_lines({"title": "iPhone 공개", "kind": "공개·출시"}, ("AAPL",), ())
        self.assertIn("제품 언급", a[0])
        self.assertNotIn("직접 언급", a[0])

    def test_known_and_custom_company_symbols(self):
        a = impact_lines({"title": "테슬라 실적 발표", "kind": "실적"}, ("TSLA",), ())
        self.assertIn("인도량", a[0])
        b = impact_lines(
            {"title": "AVGO reports earnings", "kind": "실적"}, (), ("avgo",)
        )
        self.assertIn("AVGO", b[0])
        c = impact_lines(
            {"title": "AMD reports quarterly results", "kind": "실적"}, (), ("AMD",)
        )
        self.assertIn("PC", c[0])

    def test_no_unrelated_or_fake_tickers(self):
        for title in (
            "OpenAI API outage",
            "Appleton releases its Q2 results",
            "A company report https://example.org/NVDA",
            "아무개 <span id='AAPL'>보고서</span>",
            "AMDTest article",
        ):
            with self.subTest(title=title):
                self.assertEqual(
                    impact_lines({"title": title}, ("NVDA", "AAPL", "AMD"), ()), []
                )
        self.assertEqual(impact_lines({}, ("TSLA",), ()), [])
        self.assertEqual(
            impact_lines({"title": "금리 무관"}, ("TSLA\n보유 100",), ()), []
        )

    def test_forward_looking_titles_are_not_reported_as_decisions(self):
        for title in (
            "연준 금리 인하 전망",
            "Fed expected to cut rates",
            "Fed might raise rates",
        ):
            card = {"kind": "금리", "title": title}
            self.assertIn("실제 발표 여부", summary_line(card))
            self.assertEqual(impact_lines(card, ("MSFT",), ()), [])
        self.assertNotRegex(summary_line(FED), "인상|인하|동결")
        self.assertIn("동결", summary_line({"kind": "금리", "title": "연준 금리 동결"}))

    def test_no_unconfirmed_direction_or_price_claim(self):
        symbols = ("NVDA", "AMD", "TSLA", "MSFT", "AAPL")
        lines = impact_lines(FED, (), symbols, limit=5)
        self.assertEqual(len(lines), 5)
        for line in lines:
            self.assertLessEqual(len(line), 100)
            self.assertNotRegex(line, r"주가|목표가|매수|매도|%|금리\s*(?:인상|인하)")

    def test_rate_direction_requires_unambiguous_evidence(self):
        text = "The Committee decided to lower the target range for the federal funds rate."
        self.assertIn(
            "금리 인하", summary_line(dict(FED, summary=text, provider="fed"))
        )
        self.assertNotIn(
            "금리 인하", summary_line(dict(FED, summary=text, provider="sky"))
        )
        self.assertNotIn(
            "금리 인하", summary_line(dict(FED, title="연준 금리 인하·금리 인상 분석"))
        )
        self.assertNotIn(
            "금리 동결", summary_line(dict(FED, title="연준 금리를 동결하지 않았다"))
        )
        self.assertIn("규제 강화", summary_line(CHIP))

    def test_official_rate_scenarios_require_decision_text(self):
        def effects(verb, provider="fed"):
            card = dict(
                FED,
                provider=provider,
                summary=f"The Committee decided to {verb} the target range for the federal funds rate.",
            )
            return " ".join(impact_lines(card, ("TSLA",), ("NVDA",)))

        self.assertIn("부담이 줄어", effects("lower"))
        self.assertIn("구매가 지연", effects("raise"))
        self.assertIn("GPU 주문을 늦출", effects("raise"))
        for neutral in (
            effects("maintain"),
            effects("lower", "sky"),
            effects("not lower"),
        ):
            self.assertNotRegex(neutral, "부담이 줄어|구매가 지연")

    def test_ambiguous_symbols_require_explicit_marker(self):
        a = impact_lines({"title": "A story on AI"}, ("A", "ON", "AI"), ())
        self.assertEqual(a, [])
        self.assertIn(
            "AI · 직접 언급", impact_lines({"title": "$AI results"}, (), ("AI",))[0]
        )

    def test_unclassified_snippet_is_bounded_and_plain(self):
        card = {
            "title": "Company update",
            "summary": "<b>출시</b>\nhttps://a.io/ " + "글" * 120,
        }
        text = summary_line(card)
        self.assertIn("출시", text)
        self.assertNotRegex(text, r"<|>|https?://|\n")
        self.assertLessEqual(len(text), 100)


if __name__ == "__main__":
    unittest.main()
