import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse, parse_qs

from music_domain.song_links import song_external_links, song_links_html, youtube_url, video_kind
from music_domain.settings import write_json
from music_domain.video_resolver import candidate_matches, base_title


class SongLinksTests(unittest.TestCase):
    def test_only_two_youtube_versions_and_no_search_fallback(self):
        song = {"song_id": "genius:1", "title": "On & On / 라이브?", "primary_artists": [{"name": "Erykah Badu"}]}
        with tempfile.TemporaryDirectory() as temporary, patch("music_domain.song_links.ROOT", Path(temporary)):
            links = song_external_links(song)
            self.assertEqual(song_links_html(song), "")
        self.assertEqual(len(links), 3)
        self.assertTrue(links[0]["disabled"])
        self.assertEqual([v["label"] for v in links[1:]], ["음원", "라이브"])
        self.assertTrue(all(v["disabled"] and v["url"] is None for v in links[1:]))

    def test_confirmed_versions_open_watch_page_and_missing_version_is_hidden(self):
        song = {"song_id": "genius:1", "title": "Song", "primary_artists": []}
        with tempfile.TemporaryDirectory() as temporary, patch("music_domain.song_links.ROOT", Path(temporary)):
            path = Path(temporary) / "data/processed/song_video_versions.json"
            write_json(path, {"genius:1": {"live": {"url": "https://youtu.be/abcdefghijk", "available": True, "title": "Song (Live at Festival)"}}})
            links = song_external_links(song)
            self.assertTrue(links[1]["disabled"])
            self.assertEqual(links[2]["url"], "https://www.youtube.com/watch?v=abcdefghijk")
            self.assertNotIn("youtube.com/results", song_links_html(song))
            rendered = song_links_html(song)
            self.assertNotIn('aria-disabled', rendered)
            self.assertNotIn('미확인', rendered)
            self.assertEqual(rendered.count('<a '), 1)
            self.assertIn('>라이브</a>', rendered)

    def test_theorytab_only_links_verified_view_pages_and_rejects_search(self):
        song = {"song_id": "genius:1", "title": "Feel Like Makin’ Love", "primary_artists": []}
        with tempfile.TemporaryDirectory() as temporary, patch("music_domain.song_links.ROOT", Path(temporary)):
            path = Path(temporary) / "data/processed/song_theorytab_links.json"
            direct = "https://www.hooktheory.com/theorytab/view/dangelo/feel-like-makin-love"
            write_json(path, {"genius:1": {"available": True, "url": direct}})
            self.assertEqual(song_external_links(song)[0]["url"], direct)
            write_json(path, {"genius:1": {"available": True, "url": "https://www.hooktheory.com/theorytab/advanced-search?song=test"}})
            self.assertIsNone(song_external_links(song)[0]["url"])
            self.assertNotIn("advanced-search", song_links_html(song))

    def test_chordu_is_preferred_over_theorytab_with_direct_song_page(self):
        song = {"song_id": "genius:1", "title": "Africa", "primary_artists": []}
        with tempfile.TemporaryDirectory() as temporary, patch("music_domain.song_links.ROOT", Path(temporary)):
            directory = Path(temporary) / "data/processed"
            write_json(directory / "song_theorytab_links.json", {"genius:1": {"available": True, "url": "https://www.hooktheory.com/theorytab/view/dangelo/africa"}})
            direct = "https://chordu.com/chords-tabs-africa-id_P6qz5iiM68c"
            write_json(directory / "song_chord_links.json", {"genius:1": {"available": True, "url": direct, "title": "Africa Chords"}})
            link = song_external_links(song)[0]
            self.assertEqual(link["url"], direct)
            self.assertEqual(link["label"], "코드 진행 · ChordU")
            self.assertIn("무료", link["help"])

    def test_invalid_chordu_target_falls_back_to_verified_theorytab(self):
        song = {"song_id": "genius:1", "title": "Song", "primary_artists": []}
        with tempfile.TemporaryDirectory() as temporary, patch("music_domain.song_links.ROOT", Path(temporary)):
            directory = Path(temporary) / "data/processed"
            fallback = "https://www.hooktheory.com/theorytab/view/artist/song"
            write_json(directory / "song_theorytab_links.json", {"genius:1": {"available": True, "url": fallback}})
            for url in ["https://chordu.com.evil.test/chords-tabs-song-id_abcdefghijk", "https://chordu.com/search?q=song"]:
                write_json(directory / "song_chord_links.json", {"genius:1": {"available": True, "url": url}})
                self.assertEqual(song_external_links(song)[0]["url"], fallback)

    def test_wrong_artist_covers_and_wrong_versions_are_rejected(self):
        topic = {"title": "Feel Like Makin' Love", "author": "D'Angelo - Topic"}
        self.assertTrue(candidate_matches(topic, "D’Angelo", "Feel Like Makin’ Love", "audio"))
        self.assertFalse(candidate_matches(topic, "Roberta Flack", "Feel Like Makin’ Love", "audio"))
        self.assertFalse(candidate_matches({**topic, "title": topic["title"] + " (Live Cover)"}, "D'Angelo", topic["title"], "live"))
        self.assertFalse(candidate_matches({**topic, "title": topic["title"] + " Remix"}, "D'Angelo", topic["title"], "audio"))
        self.assertFalse(candidate_matches({"title": "The Game Live in Los Angeles", "author": "The Game"}, "The Game", "Angel", "live"))
        self.assertFalse(candidate_matches({"title": "Maxwell - More Gods (Audio)", "author": "Maxwell"}, "Maxwell", "Gods", "audio"))
        self.assertTrue(candidate_matches({"title": "Feel Like Makin' Love", "author": "D'Angelo", "description": "Provided to YouTube by Universal Music Group"}, "D'Angelo", "Feel Like Makin' Love", "audio"))
        self.assertEqual(base_title("Feel Like Makin’ Love (Live At The Cirkus, Stockholm, Sweden, July 8, 2000)"), "Feel Like Makin’ Love")

    def test_url_validation_and_rendering_do_not_allow_injected_html(self):
        for url in ["javascript:alert(1)", "https://youtube.com.evil.test/watch?v=abcdefghijk", "https://evil.test/abcdefghijk", "https://user@youtube.com/watch?v=abcdefghijk"]:
            self.assertIsNone(youtube_url(url))
        song = {"song_id": "genius:1", "title": '<script>alert("x")</script>', "primary_artists": []}
        with tempfile.TemporaryDirectory() as temporary, patch("music_domain.song_links.ROOT", Path(temporary)):
            self.assertNotIn("<script>", song_links_html(song))
        self.assertEqual(video_kind("Song (Official Audio)"), "음원")
        self.assertEqual(video_kind("Song"), "영상 · 유형 미확인")


if __name__ == "__main__":
    unittest.main()
