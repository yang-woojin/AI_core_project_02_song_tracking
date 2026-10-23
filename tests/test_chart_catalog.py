import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from music_domain.chart_catalog import entry_metadata, metadata_matches, weekly_entries, entry_history, release_period_data
from music_domain.charts_ui import cover_card
from music_domain.domain import normalize_song
from music_domain.genius import GeniusError
from test_domain import raw_song
import test_charts


class ChartCatalogTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root_patch = patch("music_domain.chart_catalog.ROOT", Path(self.directory.name))
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)
        self.entry = {"title": "Test Song", "artist": "Primary Featuring Guest", "rank": 1}

    def test_metadata_search_fetches_verified_detail_and_caches(self):
        raw = raw_song()
        raw["album"] = {"name": "Test Album", "cover_art_url": "https://images.genius.com/test.jpg"}
        client = Mock()
        client.get.side_effect = [{"hits": [{"result": raw}]}, {"song": raw}]
        result = entry_metadata(self.entry, {}, client=client, catalog=[])
        self.assertEqual(result["status"], "matched")
        self.assertEqual(result["song"]["album"]["name"], "Test Album")
        with patch("music_domain.chart_catalog.GeniusClient") as constructor:
            self.assertEqual(entry_metadata(self.entry, {}, catalog=[])["status"], "matched")
            constructor.assert_not_called()

    def test_versions_and_artist_substrings_are_not_matched(self):
        song = normalize_song(raw_song())
        self.assertFalse(metadata_matches({**self.entry, "title": "Test Song (Live)"}, song))
        self.assertFalse(metadata_matches({**self.entry, "artist": "Primaryother"}, song))

    def test_multiple_candidates_do_not_choose_first(self):
        client = Mock()
        client.get.return_value = {"hits": [{"result": raw_song(1)}, {"result": raw_song(2)}]}
        self.assertEqual(entry_metadata(self.entry, {}, client=client, catalog=[])["status"], "ambiguous")
        self.assertEqual(client.get.call_count, 1)

    def test_metadata_network_failure_keeps_chart_available(self):
        client = Mock()
        client.get.side_effect = GeniusError("Failed")
        self.assertEqual(entry_metadata(self.entry, {}, client=client, catalog=[])["status"], "unavailable")

    def test_artwork_and_html_are_validated(self):
        song = normalize_song(raw_song())
        song["album"]["cover_art_url"] = "javascript:alert(1)"
        card = cover_card({**self.entry, "title": "<script>bad</script>"}, song)
        self.assertNotIn("<script>", card)
        self.assertNotIn("javascript:", card)
        self.assertIn('alt="기본 음악 이미지"', card)
        self.assertIn('src="data:image/svg+xml;', card)

    def test_entire_week_and_non_catalog_history_are_available(self):
        fixture = test_charts.ChartTests()
        fixture.setUp()
        try:
            entries = weekly_entries(fixture.settings, "1995-07-08")
            self.assertEqual(len(entries), 100)
            self.assertEqual(entries[-1]["rank"], 100)
            other = next(e for e in entries if e["title"] == "Other 100")
            self.assertEqual(entry_history(fixture.settings, other)["stats"]["observed_weeks"], 4)
        finally:
            fixture.doCleanups()

    def test_cards_reach_rank_100_and_search_without_tables(self):
        from streamlit.testing.v1 import AppTest
        def screen():
            from music_domain.settings import config, songs
            from music_domain.charts import song_chart_data
            from music_domain.charts_ui import render_week_cards
            settings = config()
            song = next(s for s in songs() if s["song_id"] == "genius:32841")
            render_week_cards(song, song_chart_data(song, settings), settings)
        with patch("music_domain.charts_ui.entry_metadata", return_value={"status": "unmatched", "song": None}):
            app = AppTest.from_function(screen).run()
            self.assertFalse(app.exception)
            self.assertEqual(app.selectbox[0].options, ["발매 후 12주", "발매 후 6주", "발매 후 3주", "발매 후 1주"])
            for weeks in [12, 6, 3, 1]:
                app.selectbox[0].set_value(f"발매 후 {weeks}주").run()
                self.assertFalse(app.exception)
                self.assertEqual(len(app.selectbox[1].options), weeks)
            self.assertEqual(app.selectbox[1].options, ["1995-07-08"])
            app.selectbox[2].set_value(9).run()
            self.assertTrue(any(b.label == "100위 · 상세 보기" for b in app.button))
            self.assertEqual(len(app.dataframe), 0)
            app.text_input[0].set_value("TLC").run()
            self.assertFalse(app.exception)
            self.assertEqual([b.label for b in app.button], ["1위 · 상세 보기", "39위 · 상세 보기"])

    def test_period_filters_real_rank_statistics_and_detail_history(self):
        from music_domain.settings import config, songs
        settings = config()
        song = next(s for s in songs() if s["song_id"] == "genius:32841")
        for weeks, peak, last, rank in [(12, 27, "1995-09-23", 31), (6, 32, "1995-08-12", 32),
                                         (3, 42, "1995-07-22", 42), (1, 66, "1995-07-08", 66)]:
            with self.subTest(weeks=weeks):
                data = release_period_data(song, settings, weeks)
                self.assertEqual(data["stats"]["peak"], peak)
                self.assertEqual(data["stats"]["observed_weeks"], weeks)
                self.assertEqual(data["stats"]["longest_consecutive_weeks"], weeks)
                self.assertEqual(data["window"][-1]["date"], last)
                self.assertEqual(data["window"][-1]["song_rank"], rank)
                self.assertEqual(len(data["history"]), weeks)
                span = data["period"]
                record = entry_history(settings, data["history"][0], span["start"], span["end_exclusive"])
                self.assertEqual(record["stats"], data["stats"])
                self.assertTrue(all(span["start"] <= r["chart_date"] < span["end_exclusive"] for r in record["history"]))

    def test_period_switch_updates_visible_summary_and_actual_week(self):
        from streamlit.testing.v1 import AppTest
        def screen():
            from music_domain.settings import config, songs
            from music_domain.charts_ui import select_release_period, render_period_summary, render_week_cards
            settings = config()
            song = next(s for s in songs() if s["song_id"] == "genius:32841")
            data = select_release_period(song, settings)
            render_period_summary(data)
            render_week_cards(song, data, settings)
        with patch("music_domain.charts_ui.entry_metadata", return_value={"status": "unmatched", "song": None}):
            app = AppTest.from_function(screen).run()
            for weeks, peak, stamp in [(12, 27, "1995-09-23"), (6, 32, "1995-08-12"),
                                       (3, 42, "1995-07-22"), (1, 66, "1995-07-08")]:
                app.selectbox[0].set_value(f"발매 후 {weeks}주").run()
                self.assertFalse(app.exception)
                self.assertEqual([m.value for m in app.metric], [f"{peak}위", f"{weeks}주", f"{weeks}주"])
                self.assertEqual(app.selectbox[1].value, stamp)
                self.assertEqual(len(app.selectbox[1].options), weeks)
