"""Offline regression tests for release dates, time zones and schedule updates."""

from datetime import date
from unittest import TestCase
from unittest.mock import patch

from src import economic_calendar as cal


def calendar(*items):
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            *["BEGIN:VEVENT\r\n" + body + "\r\nEND:VEVENT" for body in items],
            "END:VCALENDAR",
        ]
    )


class CalendarTests(TestCase):
    def setUp(self):
        self.items = {event.key: event for event in cal.events()}

    def test_offline(self):
        with patch.object(cal, "_download_ics") as fetch:
            rows, status = cal.load_events()
        fetch.assert_not_called()
        self.assertIn(cal.SNAPSHOT, status)
        self.assertEqual(len(rows), len(self.items))
        self.assertEqual([e.starts_at for e in rows], sorted(e.starts_at for e in rows))
        self.assertTrue(all(0 <= e.score <= 100 and e.reason and e.note for e in rows))
        self.assertTrue(all(e.url.startswith("https://") for e in rows))
        self.assertEqual(
            {e.category for e in rows}, {"통화정책", "고용", "물가", "성장"}
        )

    def test_fomc_release_day_and_priority(self):
        event = self.items["fomc-2026-12-09"]
        self.assertEqual((event.day, event.time_label), (date(2026, 12, 10), "04:00"))
        self.assertEqual(event.score, 90)
        self.assertFalse(event.estimated)
        self.assertTrue(event.url.endswith("monetary20261209a.htm"))
        self.assertEqual(self.items["fomc-2026-06-17"].time_label, "03:00")

    def test_tentative_fomc_times_and_strategy_exception(self):
        rows = [x for x in self.items.values() if x.key.startswith("fomc-2027")]
        self.assertEqual(len(rows), 7)
        self.assertNotIn("fomc-2027-10-27", self.items)
        self.assertTrue(all(x.estimated and "예상" in x.time_label for x in rows))
        self.assertEqual(rows[0].day, date(2027, 1, 28))
        self.assertEqual(rows[0].time_label, "04:00 예상")
        self.assertEqual(rows[1].day, date(2027, 3, 18))
        self.assertEqual(rows[1].time_label, "03:00 예상")

    def test_korean_midnight_and_coinciding_events(self):
        self.assertEqual(self.items["jolts-2026-10"].day, date(2026, 12, 2))
        self.assertEqual(self.items["jolts-2026-10"].time_label, "00:00")
        self.assertEqual(self.items["minutes-2026-12"].day, date(2026, 12, 31))
        self.assertEqual(self.items["trade-2026-11"].day, date(2026, 12, 17))
        double = [x for x in self.items.values() if x.day == date(2026, 12, 23)]
        self.assertEqual([x.key for x in double], ["pce-2026-11", "gdp-2026-q3-third"])
        self.assertEqual(double[0].starts_at, double[1].starts_at)

    def test_release_month_not_reference_month(self):
        self.assertEqual(self.items["jobs-2026-12"].day, date(2027, 1, 8))
        self.assertEqual(self.items["cpi-2026-12"].day, date(2027, 1, 13))
        self.assertEqual(self.items["cpi-2027-02"].time_label, "22:30")
        self.assertEqual(self.items["cpi-2027-03"].time_label, "21:30")
        self.assertEqual(self.items["ppi-2025-12"].day, date(2026, 1, 30))

    def test_ics_merge_uses_reference_month_and_handles_utc(self):
        ics = calendar(
            "SUMMARY:Consumer Price Index for Decem\r\n ber 2026\r\n"
            "DTSTART;TZID=US-Eastern:20270114T083000",
            "DTSTART:20270109T133000Z\r\nSUMMARY:Employment Situation for December 2026",
            "SUMMARY:Other\r\nDTSTART:20270113T091500Z",
            "SUMMARY:Producer Price Index for December 2026\r\nSTATUS:CANCELLED",
        )
        with patch.object(cal, "_download_ics", return_value=ics):
            rows, status = cal.load_events(refresh=True)
        self.assertIn("3건", status)
        updated = {row.key: row for row in rows}
        self.assertEqual(len(rows), len(self.items) - 1)
        self.assertNotIn("ppi-2026-12", updated)
        self.assertEqual(updated["cpi-2026-12"].day, date(2027, 1, 14))
        self.assertEqual(updated["jobs-2026-12"].time_label, "22:30")
        self.assertEqual(updated["jobs-2026-12"].day, date(2027, 1, 9))
        self.assertEqual(updated["fomc-2027-01-27"], self.items["fomc-2027-01-27"])

    def test_malformed_or_unavailable_feed_preserves_offline_calendar(self):
        for failure in [
            TimeoutError(),
            "HTML 403",
            calendar("SUMMARY:Other"),
            calendar(
                "SUMMARY:Consumer Price Index for December 2026\n"
                "DTSTART:20270148T083000Z"
            ),
        ]:
            with self.subTest(failure=failure):
                with patch.object(cal, "_download_ics", side_effect=[failure]):
                    rows, status = cal.load_events(refresh=True)
                self.assertIn("실패", status)
                self.assertEqual(rows, list(self.items.values()))
