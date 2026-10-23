import json
import tempfile
import unittest
from pathlib import Path

from music_domain.domain import artist_role, index_text, normalize_song, save_dataset
from music_domain.genius import GeniusClient, GeniusError


def raw_song(song_id=1, primary_id=10, feature_id=20):
    # 테스트 전용 가상 데이터이며 실제 수집 데이터가 아닙니다.
    return {
        "id": song_id, "title": "Test Song",
        "primary_artist": {"id": primary_id, "name": "Primary"},
        "featured_artists": [{"id": feature_id, "name": "Guest"}],
        "description": {"plain": "Test description"},
        "url": "https://genius.com/test",
    }


class DomainTests(unittest.TestCase):
    def test_genius_description_placeholder_is_missing(self):
        raw = raw_song()
        raw["description"] = {"plain": "?"}
        song = normalize_song(raw)
        self.assertEqual(song["description"], "")
        self.assertIn("곡 설명: 등록 정보 없음", index_text(song))

    def test_feature_membership_uses_id_and_not_name(self):
        song = normalize_song(raw_song())
        self.assertEqual(artist_role(song, 10), "primary")
        self.assertEqual(artist_role(song, 20), "featured")
        self.assertIsNone(artist_role(song, 30))
        self.assertIn("피처링 참여자: Guest", index_text(song))

    def test_joint_primary_and_partial_release_date(self):
        raw = raw_song()
        raw["primary_artists"] = [raw["primary_artist"], {"id": 30, "name": "Co-primary"}]
        raw["release_date_components"] = {"year": 2000, "month": None, "day": None}
        song = normalize_song(raw)
        self.assertEqual(artist_role(song, 30), "primary")
        self.assertIsNone(song["release_date"])
        self.assertEqual(song["release_date_components"]["year"], 2000)

    def test_rebuild_deduplicates_and_does_not_append(self):
        with tempfile.TemporaryDirectory() as tmp:
            song = normalize_song(raw_song())
            first = save_dataset([song, song], Path(tmp), minimum=100)
            second = save_dataset([song], Path(tmp), minimum=100)
            self.assertEqual(first, second)
            self.assertEqual(second["song_count"], 1)
            self.assertFalse(second["minimum_songs_met"])
            records = Path(tmp, "song_meta.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(records), 1)
            self.assertEqual(json.loads(records[0])["id"], "genius:1")

    def test_missing_feature_field_is_not_invented(self):
        raw = raw_song()
        del raw["featured_artists"]
        song = normalize_song(raw)
        self.assertEqual(song["featured_artists"], [])
        self.assertIsNone(artist_role(song, 20))

    def test_pagination_follows_next_page(self):
        client = object.__new__(GeniusClient)
        pages = []

        def get(endpoint, **params):
            pages.append(params["page"])
            if params["page"] == 1:
                return {"songs": [{"id": 1}], "next_page": 3}
            return {"songs": [{"id": 2}], "next_page": None}

        client.get = get
        self.assertEqual(list(client.artist_songs(10)), [{"id": 1}, {"id": 2}])
        self.assertEqual(pages, [1, 3])

    def test_repeated_page_fails_instead_of_looping(self):
        client = object.__new__(GeniusClient)
        client.get = lambda *args, **kwargs: {"songs": [], "next_page": 1}
        with self.assertRaises(GeniusError):
            list(client.artist_songs(10))


if __name__ == "__main__":
    unittest.main()
