import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from music_domain.artist_wikipedia import article_identity, artist_profile, korean_profile
from music_domain.artist_directory import directory_artists
from music_domain.llm import ServiceError


def page(language="en", **updates):
    return {"pageid": 12 if language == "en" else 34, "title": "Verified Singer", "extract": "Verified biography.",
            "fullurl": f"https://{language}.wikipedia.org/wiki/Verified_Singer", "revisions": [{"revid": 56}], **updates}


class ArtistWikipediaTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        patcher = patch("music_domain.artist_wikipedia.ROOT", Path(temporary.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.entry = {"wiki_page_id": 12, "name": "Verified Singer"}

    def test_every_visible_artist_has_verified_article_identity(self):
        for artist in directory_artists():
            page_id, note = article_identity(artist)
            self.assertGreater(page_id, 0)
            if artist.get("id") == 412248:
                self.assertTrue(note)

    def test_korean_article_is_used_via_verified_language_link(self):
        wiki = Mock()
        wiki.get.side_effect = [{"query": {"pages": [page(langlinks=[{"lang": "ko", "title": "확인된 가수"}])]}},
                                {"query": {"pages": [page("ko", extract="한국어 소개입니다.")]}}]
        result = artist_profile(self.entry, {}, wiki)
        self.assertEqual(result["language"], "ko")
        self.assertEqual(result["revision_id"], 56)
        self.assertEqual(korean_profile(result, {}, llm=Mock()), "한국어 소개입니다.")
        self.assertEqual(wiki.get.call_args.kwargs["titles"], "확인된 가수")

    def test_cached_profile_is_available_without_network_after_failure(self):
        wiki = Mock()
        wiki.get.return_value = {"query": {"pages": [page()]}}
        first = artist_profile(self.entry, {}, wiki)
        offline = Mock()
        offline.get.side_effect = ServiceError("Offline")
        self.assertEqual(artist_profile(self.entry, {}, offline), first)
        offline.get.assert_not_called()

    def test_missing_wrong_identity_and_disambiguation_are_rejected(self):
        for value in [page(missing=True), page(pageid=999), page(pageprops={"disambiguation": ""}), page(extract="")]:
            wiki = Mock()
            wiki.get.return_value = {"query": {"pages": [value]}}
            with self.assertRaises(ServiceError):
                artist_profile(self.entry, {}, wiki)

    def test_korean_network_failure_falls_back_to_verified_english(self):
        wiki = Mock()
        wiki.get.side_effect = [{"query": {"pages": [page(langlinks=[{"lang": "ko", "title": "확인된 가수"}])]}}, ServiceError("Offline")]
        self.assertEqual(artist_profile(self.entry, {}, wiki)["language"], "en")

    def test_very_short_korean_stub_uses_richer_english_introduction(self):
        wiki = Mock()
        wiki.get.side_effect = [{"query": {"pages": [page(extract="Detailed verified biography. " * 30, langlinks=[{"lang": "ko", "title": "확인된 가수"}])]}},
                                {"query": {"pages": [page("ko", extract="미국의 가수이다.")]}}]
        profile = artist_profile(self.entry, {}, wiki)
        self.assertEqual(profile["language"], "en")
        self.assertGreater(len(profile["text"]), 250)

    def test_band_note_does_not_leak_into_shared_solo_article_cache(self):
        wiki = Mock()
        wiki.get.return_value = {"query": {"pages": [page(pageid=168308)]}}
        band = artist_profile({"id": 412248}, {}, wiki)
        solo = artist_profile({"wiki_page_id": 168308}, {}, wiki)
        self.assertTrue(band["related_note"])
        self.assertEqual(solo["related_note"], "")
