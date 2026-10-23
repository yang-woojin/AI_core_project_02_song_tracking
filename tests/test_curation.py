import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from music_domain.curation import core_entry, core_policy, core_songs
from music_domain.artist_directory import directory_artists
from music_domain.catalog import artists, save_artist, register_artist
from music_domain.settings import ROOT
from music_domain.llm import ServiceError


class CurationTests(unittest.TestCase):
    def test_public_directory_and_autocomplete_payload_exclude_broad_genre_candidates(self):
        selected = directory_artists()
        policy = core_policy(ROOT)
        self.assertEqual(len(selected), len(policy["entries"]))
        for name in ["Adele", "Adam Levine", "Heize", "Alicia Keys", "Amy Winehouse", "아델", "헤이즈"]:
            with self.subTest(name=name):
                self.assertEqual(directory_artists(name), [])
        for name in ["D’Angelo", "바두", "맥스웰", "질 스콧", "뮤지크 소울차일드", "빌랄"]:
            self.assertTrue(directory_artists(name), name)
        self.assertTrue(all(a["classification_basis"] and a["curation_sources"] for a in selected))

    def test_unknown_and_wrong_verified_id_do_not_pass_name_match(self):
        policy = core_policy(ROOT)
        self.assertIsNone(core_entry({"id": 123, "name": "Maxwell"}, policy))
        self.assertIsNone(core_entry({"name": "Unknown Neo Soul", "genre": "Neo Soul"}, policy))

    def test_song_scope_preserves_core_features_but_not_unrelated_archived_songs(self):
        core = {"song_id": "core", "primary_artists": [{"id": 2270, "name": "D’Angelo"}], "featured_artists": []}
        collaboration = {"song_id": "collaboration", "primary_artists": [{"name": "Other"}], "featured_artists": [{"id": 909, "name": "Erykah Badu"}]}
        unrelated = {"song_id": "other", "primary_artists": [{"name": "Adele"}], "featured_artists": []}
        self.assertEqual(core_songs([core, collaboration, unrelated], ROOT), [core, collaboration])

    def test_saving_visible_artist_preserves_archived_registry_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "neo_soul_core.json").write_text(json.dumps({"entries": [{"name": "Core"}]}))
            (root / "neo_soul_artists.json").write_text(json.dumps([{"id": 1, "name": "Core"}, {"id": 2, "name": "Archived"}]))
            with patch("music_domain.catalog.ROOT", root):
                self.assertEqual([a["id"] for a in artists()], [1])
                save_artist({"id": 1, "name": "Core", "next_page": 2})
                self.assertEqual({a["id"] for a in artists(include_archived=True)}, {1, 2})

    def test_manual_genius_registration_cannot_bypass_reviewed_list(self):
        from unittest.mock import Mock
        client = Mock()
        client.get.return_value = {"artist": {"id": 123, "name": "Adele"}}
        with patch("music_domain.catalog.save_artist") as save:
            with self.assertRaises(ServiceError):
                register_artist(123, {}, basis="Neo Soul tag", client=client)
            save.assert_not_called()
