import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from music_domain.catalog import (merge_catalog, artists, save_artist, find_artists, find_songs,
                                  artist_songs, import_artist_page, register_artist, ensure_song_index)
from music_domain.domain import normalize_song, index_text
from music_domain.genius import GeniusError
from music_domain.llm import ServiceError
from test_domain import raw_song


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        patcher = patch("music_domain.catalog.ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        seed = [{"id": 10, "name": "Primary", "aliases": ["프라이머리"], "genre": "Neo Soul", "classification_basis": "Test curation"}]
        (self.root / "neo_soul_artists.json").write_text(json.dumps(seed), encoding="utf-8")
        self.directory = self.root / "data/processed"

    def test_merge_preserves_old_songs_and_unions_roles_without_duplicates(self):
        old = normalize_song(raw_song(1))
        old["target_artist_roles"] = [{"id": 20, "name": "Guest", "role": "featured"}]
        other = normalize_song(raw_song(2))
        merge_catalog([old, other])
        updated = {**old, "target_artist_roles": [{"id": 10, "name": "Primary", "role": "primary"}]}
        fresh = normalize_song(raw_song(3))
        result = merge_catalog([updated, fresh])
        saved = json.loads((self.directory / "songs.json").read_text(encoding="utf-8"))
        self.assertEqual(result["added"], 1)
        self.assertEqual(result["song_count"], 3)
        self.assertEqual(next(s for s in saved if s["song_id"] == other["song_id"])["description"], other["description"])
        self.assertEqual({r["id"] for r in saved[0]["target_artist_roles"]}, {10, 20})
        self.assertEqual(merge_catalog([updated, fresh])["added"], 0)
        self.assertTrue((self.directory / "songs.before-merge.json").exists())

    def test_artist_alias_and_song_scope_respect_roles(self):
        primary = normalize_song(raw_song(1))
        featured = normalize_song(raw_song(2, primary_id=30, feature_id=10))
        featured["featured_artists"][0]["name"] = "Primary"
        self.assertEqual([a["id"] for a in find_artists("프라이")], [10])
        self.assertEqual([a["id"] for a in find_artists("PRIMARY")], [10])
        self.assertEqual(len(artist_songs([primary, featured], 10)), 2)
        self.assertEqual(artist_songs([primary, featured], 10, "featured"), [featured])
        self.assertEqual(find_songs([primary, featured], "프라이머리", 10, "primary"), [primary])
        self.assertEqual(find_songs([primary, featured], role="primary"), [primary])
        self.assertEqual(find_songs([primary, featured], role="featured"), [featured])

    def test_artist_portrait_survives_api_updates_and_missing_images(self):
        original = save_artist({**artists()[0], "image_url": "https://images.genius.com/first.jpg"})
        for image in ["https://images.genius.com/changed.jpg", None]:
            updated = save_artist({**original, "image_url": image, "representative_image_url": image, "next_page": 2})
            self.assertEqual(updated["image_url"], original["image_url"])
            self.assertEqual(updated["representative_image_url"], original["image_url"])
            self.assertEqual(updated["next_page"], 2)

    def test_registration_retains_directory_portrait_instead_of_genius_image(self):
        client = Mock()
        client.get.return_value = {"artist": {"id": 11, "name": "New", "image_url": "https://images.genius.com/new.jpg"}}
        artist = register_artist(11, {}, basis="Test", client=client,
                                 representative_image_url="https://upload.wikimedia.org/original.jpg")
        self.assertEqual(artist["image_url"], "https://upload.wikimedia.org/original.jpg")

    def test_registration_requires_basis_and_uses_verified_genius_identity(self):
        client = Mock()
        client.get.return_value = {"artist": {"id": 11, "name": "New Artist", "url": "https://genius.com/artists/new"}}
        with self.assertRaises(ServiceError):
            register_artist(11, {}, basis="", client=client)
        client.get.assert_not_called()
        saved = register_artist(11, {}, aliases=["새 가수"], basis="Project selection", client=client)
        self.assertEqual(saved["classification_source"], "user-curated")
        self.assertEqual(len(artists()), 2)
        self.assertEqual([a["id"] for a in find_artists("새 가수")], [11])

    def test_page_import_checks_roles_and_advances_after_success(self):
        def get(endpoint, **params):
            if endpoint == "artists/10":
                return {"artist": {"id": 10, "name": "Primary"}}
            if endpoint == "artists/10/songs":
                return {"songs": [{"id": 1}, {"id": 2}], "next_page": 2}
            return {"song": raw_song(1) if endpoint == "songs/1" else raw_song(2, primary_id=30, feature_id=40)}
        client = Mock()
        client.get.side_effect = get
        result = import_artist_page(10, {}, client=client)
        self.assertEqual(result["added"], 1)
        self.assertEqual(result["next_page"], 2)
        self.assertEqual(artists()[0]["last_page"], 1)
        self.assertNotIn("genre", result["imported"][0])

    def test_partial_request_failure_leaves_catalog_and_cursor_unchanged(self):
        merge_catalog([normalize_song(raw_song(3))])
        before = (self.directory / "songs.json").read_bytes()
        client = Mock()
        client.get.side_effect = [{"artist": {"id": 10, "name": "Primary"}},
                                  {"songs": [{"id": 1}, {"id": 2}], "next_page": 2},
                                  {"song": raw_song(1)}, GeniusError("Temporary failure")]
        with self.assertRaises(GeniusError):
            import_artist_page(10, {}, client=client)
        self.assertEqual((self.directory / "songs.json").read_bytes(), before)
        self.assertNotIn("last_page", artists()[0])

    def test_complete_import_is_noop_and_invalid_next_page_does_not_commit(self):
        save_artist({**artists()[0], "complete": True, "next_page": None})
        client = Mock()
        self.assertTrue(import_artist_page(10, {}, client=client)["complete"])
        client.get.assert_not_called()
        client.get.side_effect = [{"artist": {"id": 10, "name": "Primary"}}, {"songs": [], "next_page": 1}]
        with self.assertRaises(ServiceError):
            import_artist_page(10, {}, client=client, restart=True)

    def test_new_song_is_indexed_lazily_and_existing_document_is_reused(self):
        song = normalize_song(raw_song())
        manager = Mock()
        with patch("music_domain.store.collection") as context, patch("music_domain.store.upsert_records") as upsert:
            context.return_value.__enter__.return_value = manager
            manager.get.return_value = {"ids": [], "documents": []}
            ensure_song_index(song, {"metadata_collection": "test"}, object())
            self.assertEqual(upsert.call_count, 1)
            upsert.reset_mock()
            manager.get.return_value = {"ids": [song["song_id"]], "documents": [index_text(song)]}
            ensure_song_index(song, {"metadata_collection": "test"}, object())
            upsert.assert_not_called()
