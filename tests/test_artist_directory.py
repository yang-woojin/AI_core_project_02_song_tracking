import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from music_domain.artist_directory import sync_directory, directory_artists, connect_directory_artist
from music_domain.llm import ServiceError


class ArtistDirectoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        for module in ["music_domain.artist_directory", "music_domain.catalog"]:
            patcher = patch(module + ".ROOT", self.root)
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.root / "neo_soul_artists.json").write_text(json.dumps([{"id": 10, "name": "Primary", "aliases": ["프라이머리"]}]), encoding="utf-8")

    def request(self, **params):
        if params.get("list") == "categorymembers":
            category = params["cmtitle"]
            if category == "Category:Neo soul singers":
                if params.get("cmcontinue"):
                    return {"query": {"categorymembers": [{"pageid": 2, "ns": 0, "title": "Second (singer)"}]}}
                return {"continue": {"cmcontinue": "next"}, "query": {"categorymembers": [
                    {"pageid": 1, "ns": 0, "title": "Primary"}, {"pageid": 90, "ns": 14, "title": "Category:American neo soul singers"}]}}
            if category == "Category:Neo soul groups":
                return {"query": {"categorymembers": [{"pageid": 3, "ns": 0, "title": "Group"}]}}
            return {"query": {"categorymembers": [{"pageid": 1, "ns": 0, "title": "Primary"}, {"pageid": 4, "ns": 0, "title": "Fourth"}]}}
        return {"query": {"pages": [{"pageid": int(i), "pageprops": {"wikibase_item": "Q" + i},
                                     "langlinks": [{"lang": "ko", "title": "한글" + i}], "fullurl": "https://en.wikipedia.org/wiki/" + i}
                                    for i in params["pageids"].split("|")]}}

    def test_all_pages_subcategories_and_groups_are_deduplicated(self):
        result = sync_directory({}, request=self.request)
        self.assertEqual(result["artist_count"], 4)
        self.assertEqual(result["category_count"], 3)
        snapshot = json.loads((self.root / "neo_soul_directory.json").read_text(encoding="utf-8"))
        self.assertEqual(len(snapshot["entries"]), 4)
        self.assertIn("Second", [a["name"] for a in snapshot["entries"]])
        self.assertTrue(all(a["aliases"] and a["classification_source"] for a in snapshot["entries"]))

    def test_registered_identity_and_aliases_are_kept(self):
        sync_directory({}, request=self.request)
        self.assertEqual(len(directory_artists()), 4)
        primary = directory_artists("프라이머리")[0]
        self.assertEqual(primary["id"], 10)
        self.assertIn("한글1", primary["aliases"])
        self.assertEqual(directory_artists("SECOND")[0]["name"], "Second")

    def test_directory_refresh_keeps_original_portrait_and_backfills_missing(self):
        def pictured(**params):
            result = self.request(**params)
            for page in result.get("query", {}).get("pages", []):
                page["thumbnail"] = {"source": "https://upload.wikimedia.org/first.jpg"}
            return result
        sync_directory({}, request=pictured)
        def changed(**params):
            result = self.request(**params)
            for page in result.get("query", {}).get("pages", []):
                page["thumbnail"] = {"source": "https://upload.wikimedia.org/changed.jpg"}
            return result
        sync_directory({}, request=changed)
        self.assertTrue(all(a["image_url"] == "https://upload.wikimedia.org/first.jpg" for a in directory_artists()))
        self.assertEqual(directory_artists("Second")[0]["representative_image_url"], "https://upload.wikimedia.org/first.jpg")

    def test_empty_or_partial_refresh_preserves_previous_snapshot(self):
        sync_directory({}, request=self.request)
        path = self.root / "neo_soul_directory.json"
        before = path.read_bytes()
        with self.assertRaises(ServiceError):
            sync_directory({}, request=lambda **p: {"query": {"categorymembers": []}})
        self.assertEqual(path.read_bytes(), before)
        def broken(**params):
            return self.request(**params) if params.get("list") else {"query": {"pages": []}}
        with self.assertRaises(ServiceError):
            sync_directory({}, request=broken)
        self.assertEqual(path.read_bytes(), before)

    def test_repeated_continuation_is_rejected(self):
        with self.assertRaises(ServiceError):
            sync_directory({}, request=lambda **p: {"query": {"categorymembers": []}, "continue": {"cmcontinue": "same"}})

    def test_category_refresh_cannot_expand_curated_public_search(self):
        (self.root / "neo_soul_core.json").write_text(json.dumps({"entries": [
            {"name": "Primary", "basis": "Reviewed central activity", "sources": ["https://example.org/review"]}
        ]}), encoding="utf-8")
        sync_directory({}, request=self.request)
        self.assertEqual([a["name"] for a in directory_artists()], ["Primary"])
        self.assertEqual(directory_artists("Second"), [])

    def test_numeric_id_and_korean_wikidata_alias_are_collected(self):
        def entities(ids):
            return {i: {"labels": {"ko": {"value": "별칭" + i}}, "claims": {"P6351": [
                {"rank": "normal", "mainsnak": {"datavalue": {"value": "123"}}}]}} for i in ids}
        sync_directory({}, request=self.request, entity_request=entities)
        row = directory_artists("별칭Q2")[0]
        self.assertEqual(row["genius_numeric_id"], 123)
        with patch("music_domain.artist_directory.register_artist", return_value={"id": 123, "name": "Second"}) as register, \
             patch("music_domain.artist_directory.search_genius_artists") as search:
            linked = connect_directory_artist(row, {})
        self.assertEqual(linked["id"], 123)
        register.assert_called_once()
        search.assert_not_called()

    def test_unrelated_genius_search_hit_is_not_assigned(self):
        sync_directory({}, request=self.request)
        row = directory_artists("Second")[0]
        with patch("music_domain.artist_directory.search_genius_artists", return_value=[{"id": 999, "name": "Second Other"}]), \
             patch("music_domain.artist_directory.register_artist") as register:
            with self.assertRaises(ServiceError):
                connect_directory_artist(row, {})
            register.assert_not_called()

    def test_matching_artist_can_be_found_after_first_search_page(self):
        sync_directory({}, request=self.request)
        row = directory_artists("Second")[0]
        with patch("music_domain.artist_directory.search_genius_artists", side_effect=[
            [{"id": 999, "name": "Second Other"}], [{"id": 12, "name": "Second"}]
        ]) as search, patch("music_domain.artist_directory.register_artist", return_value={"id": 12, "name": "Second"}):
            self.assertEqual(connect_directory_artist(row, {})["id"], 12)
            self.assertEqual(search.call_args_list[1].kwargs["page"], 2)

    def test_verified_policy_hides_unlinked_or_unverified_artists_everywhere(self):
        sync_directory({}, request=self.request)
        (self.root / "neo_soul_core.json").write_text(json.dumps({"require_genius_verification": True, "entries": [
            {"id": 10, "name": "Primary", "basis": "Reviewed", "sources": ["https://example.org"]},
            {"id": 20, "name": "Second", "basis": "Reviewed", "sources": ["https://example.org"]}
        ]}), encoding="utf-8")
        directory = self.root / "data/processed"
        directory.mkdir(parents=True)
        (directory / "genius_artist_access.json").write_text(json.dumps({"artists": {
            "10": {"id": 10, "verified": True, "songs_available": True},
            "20": {"id": 20, "verified": True, "songs_available": False}
        }}), encoding="utf-8")
        self.assertEqual([a["id"] for a in directory_artists()], [10])
        self.assertEqual(directory_artists("Second"), [])
        with self.assertRaises(ServiceError), patch("music_domain.artist_directory.search_genius_artists") as search:
            connect_directory_artist({"id": 20, "name": "Second"}, {})
        search.assert_not_called()

    def test_wikipedia_disambiguation_uses_verified_id_without_name_search(self):
        from music_domain.settings import write_json
        write_json(self.root / "neo_soul_core.json", {"require_genius_verification": True, "entries": [
            {"id": 177, "name": "Bilal (American singer)", "names": ["Bilal"], "basis": "Reviewed", "sources": ["https://example.org"]}
        ]})
        write_json(self.root / "neo_soul_artists.json", [{"id": 177, "name": "Bilal", "aliases": ["빌랄"]}])
        write_json(self.root / "neo_soul_directory.json", {"entries": [{"wiki_page_id": 1, "name": "Bilal (American singer)", "wiki_title": "Bilal (American singer)", "aliases": ["빌랄"]}]})
        write_json(self.root / "data/processed/genius_artist_access.json", {"artists": {
            "177": {"id": 177, "verified": True, "songs_available": True}
        }})
        entry = directory_artists("빌랄")[0]
        self.assertEqual((entry["name"], entry["id"]), ("Bilal", 177))
        self.assertEqual(entry["wiki_title"], "Bilal (American singer)")
        with patch("music_domain.artist_directory.search_genius_artists") as search:
            self.assertEqual(connect_directory_artist(entry, {})["id"], 177)
            search.assert_not_called()
