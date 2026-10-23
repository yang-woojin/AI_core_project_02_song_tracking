import unittest
from unittest.mock import Mock, patch

from music_domain.discovery import resolve_people, structured_people_search
from music_domain.domain import index_text
from music_domain.service import discover
from music_domain.settings import songs


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.catalog = songs()

    def search(self, text):
        llm = Mock()
        with patch("music_domain.service.songs", return_value=self.catalog), patch("music_domain.service.collection") as store:
            result = discover(text, {}, llm=llm)
        llm.embed.assert_not_called()
        llm.chat_json.assert_not_called()
        store.assert_not_called()
        return result

    def test_premier_aliases_return_same_complete_ordered_songs(self):
        expected = [m["song"]["song_id"] for m in self.search("DJ Premier")]
        self.assertGreaterEqual(len(expected), 10)
        for name in ["dj 프리미어", "디제이 프리미어", "디제이 premier", "디제이프리미어", "DJ프리미어", "DJ PREMIER", "premier", "프리미어", "prem", "프리"]:
            with self.subTest(name=name):
                self.assertEqual([m["song"]["song_id"] for m in self.search(name)], expected)

    def test_badu_aliases_keep_primary_feature_and_writer_credits(self):
        expected = [s["song_id"] for s in sorted(self.catalog, key=lambda s: (s["title"].casefold(), s["song_id"]))
                    if any(a["name"] == "Erykah Badu" for field in ["primary_artists", "featured_artists", "writers", "producers"] for a in s[field])]
        self.assertTrue({"genius:5605844", "genius:40510", "genius:9239"}.issubset(expected))
        for name in ["erykah badu", "에리카 바두", "에리카바두", "에리카 badu", "erykah 바두", "badu", "바두", "erykah", "에리카"]:
            result = self.search(name)
            self.assertEqual([m["song"]["song_id"] for m in result], expected)
            for match in result:
                self.assertTrue(match["quotes"])
                self.assertTrue(all(q in index_text(match["song"]) for q in match["quotes"]))

    def test_role_conditions_are_preserved_across_languages(self):
        for queries, count in [(["DJ Premier producer", "디제이 프리미어가 프로듀싱한 곡", "dj 프리미어 프로듀서", "프리미어 프로듀서"], 7),
                               (["Erykah Badu featuring", "에리카 바두 피처링 곡", "에리카 badu가 피처링으로 참여한 곡", "badu featuring", "바두가 피처링으로 참여한 곡"], 2)]:
            sets = [[m["song"]["song_id"] for m in self.search(q)] for q in queries]
            self.assertGreaterEqual(len(sets[0]), count)
            self.assertTrue(all(result == sets[0] for result in sets))

    def test_extra_year_album_negation_and_multiple_roles_use_full_condition(self):
        for condition in ["에리카 바두 2000년 이전 곡", "dj 프리미어 피처링 제외", "디제이 프리미어 프로듀서 또는 작곡가", "에리카 바두 Brown Sugar 앨범"]:
            resolved = resolve_people(condition, self.catalog)
            self.assertTrue(resolved["people"])
            self.assertIsNone(structured_people_search(resolved, self.catalog))
            self.assertTrue("Erykah Badu" in resolved["condition"] or "DJ Premier" in resolved["condition"])

    def test_partial_and_longer_names_are_not_guessed(self):
        for text in ["DJ Premierish", "프리미어리", "dj", "b", "바"]:
            self.assertEqual(resolve_people(text, self.catalog)["people"], {})

    def test_ambiguous_name_fragment_is_not_assigned_to_one_person(self):
        song = self.catalog[0]
        catalog = [{**song, "producers": [{"id": 1, "name": "DJ Premier"}, {"id": 2, "name": "Premier Other"}]}]
        self.assertEqual(resolve_people("premier", catalog)["people"], {})
        resolved = resolve_people("DJ Premier", catalog)
        self.assertEqual(list(resolved["people"].values()), ["DJ Premier"])

    def test_description_mentions_do_not_count_as_participation(self):
        song = next(s for s in self.catalog if s["song_id"] == "genius:32841")
        fake = {**song, "description": "Erykah Badu DJ Premier", "primary_artists": [], "featured_artists": [], "writers": [], "producers": []}
        resolved = resolve_people("에리카 바두", self.catalog)
        self.assertEqual(structured_people_search(resolved, [fake]), [])
