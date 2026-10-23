import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from music_domain.charts import chart_answer, dates_in_question, import_archive, song_chart_data
from music_domain.domain import normalize_song
from music_domain.llm import ServiceError
from test_domain import raw_song


class ChartTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.settings = {"chart_database": str(self.root / "chart.sqlite"), "chart_release_window_weeks": 12}
        raw = raw_song()
        raw.update(title="Brown Sugar", release_date="1995-07-03")
        raw["primary_artist"]["name"] = "D’Angelo"
        self.song = normalize_song(raw)
        self.live = {**self.song, "song_id": "genius:2", "title": "Brown Sugar (Live)"}
        self.weeks = []
        for stamp, rank in [("1995-07-01", 77), ("1995-07-08", 27), ("1995-07-15", None), ("1995-07-22", 40)]:
            entries = [{"this_week": i, "song": "Brown Sugar" if i == rank else f"Other {i}",
                        "artist": "D'Angelo" if i == rank else "Other artist", "peak_position": 1,
                        "weeks_on_chart": 999} for i in range(1, 101)]
            self.weeks.append({"date": stamp, "data": entries})
        self.archive = self.root / "all.json"
        self.dates = self.root / "dates.json"
        self.import_data()

    def import_data(self, aliases=None):
        self.archive.write_text(json.dumps(self.weeks), encoding="utf-8")
        self.dates.write_text(json.dumps([w["date"] for w in self.weeks]), encoding="utf-8")
        return import_archive(self.settings, self.archive, self.dates, {"commit": "a" * 40},
                              catalog=[self.song, self.live], aliases=aliases)

    def test_observed_statistics_ignore_reported_totals_and_split_reentry(self):
        data = song_chart_data(self.song, self.settings)
        self.assertEqual(data["stats"]["peak"], 27)
        self.assertEqual(data["stats"]["observed_weeks"], 3)
        self.assertEqual(data["stats"]["longest_consecutive_weeks"], 2)
        self.assertEqual([r["run"] for r in data["history"]], [0, 0, 1])
        self.assertTrue(data["entry_before_metadata_release"])
        self.assertEqual([w["song_rank"] for w in data["window"]], [27, None, 40])

    def test_live_version_does_not_inherit_original_history(self):
        data = song_chart_data(self.live, self.settings)
        self.assertEqual(data["match"]["status"], "version_unmatched")
        self.assertEqual(data["history"], [])
        self.assertIn("does not prove", chart_answer(self.live, "chart history", self.settings, "en")["answer"])

    def test_period_statistics_and_english_sources(self):
        answer = chart_answer(self.song, "Peak in July 1995?", self.settings, "en")
        self.assertIn("No. 27", answer["answer"])
        self.assertIn("Observed chart weeks: 3", answer["answer"])
        self.assertIn("Evidence 2", answer["answer"])
        outside = chart_answer(self.song, "Peak in August 1995?", self.settings, "en")
        self.assertNotIn("No. 27", outside["answer"])

    def test_release_window_and_top_ten_use_weekly_sources(self):
        result = chart_answer(self.song, "발매 후 12주 차트와 1위 곡", self.settings)
        self.assertEqual(len(result["chart_weeks"]), 3)
        self.assertEqual(len(result["sources"]), 4)
        top = chart_answer(self.song, "release week top 10", self.settings, "en")
        self.assertEqual(len(top["chart_weeks"]), 1)
        self.assertIn("1995-07-08 TOP 10", top["answer"])

    def test_dates_and_unsupported_ranges_are_explicit(self):
        self.assertEqual(dates_in_question("1995년 7월 차트"), ["1995-07-01", "1995-07-31"])
        self.assertEqual(dates_in_question("July 1995 charts"), ["1995-07-01", "1995-07-31"])
        for question, fragment in [("chart 1995-02-30", "Please check"),
                                   ("chart 1995-07-02", "exact chart date"),
                                   ("chart 6 weeks after release", "Specify start"),
                                   ("Billboard 200 peak", "Hot 100 only")]:
            self.assertIn(fragment, chart_answer(self.song, question, self.settings, "en")["answer"])

    def test_reimport_idempotent_and_invalid_import_preserves_database(self):
        self.assertEqual(self.import_data()["entry_count"], 400)
        self.weeks[0]["data"][1]["this_week"] = 1
        with self.assertRaises(ServiceError):
            self.import_data()
        self.assertEqual(song_chart_data(self.song, self.settings)["stats"]["observed_weeks"], 3)

    def test_incomplete_week_reported_and_manual_match_requires_evidence(self):
        self.weeks[0]["data"].pop()
        self.assertEqual(self.import_data()["incomplete_dates"], ["1995-07-01"])
        with self.assertRaises(ServiceError):
            self.import_data(aliases=[{"song_id": self.song["song_id"], "title": "Brown Sugar", "artist": "D'Angelo"}])

    def test_chart_route_skips_document_search_and_generation(self):
        from music_domain.service import ask
        with patch("music_domain.service.song_by_id", return_value=self.song), \
             patch("music_domain.service.meaningful_question", return_value=True), \
             patch("music_domain.service.prepare_documents") as prepare, \
             patch("music_domain.service.build_graph") as graph:
            result = ask(self.song["song_id"], "What was its Billboard peak?", self.settings, llm=object())
        self.assertIn("No. 27", result["answer"])
        prepare.assert_not_called()
        graph.assert_not_called()
