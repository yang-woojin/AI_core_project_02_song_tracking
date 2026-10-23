import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from music_domain.albums import album_info, release_date
from music_domain.settings import write_json


class AlbumTests(unittest.TestCase):
    def test_song_release_date_is_not_used_as_album_release_date(self):
        song = {'song_id': 'genius:1', 'release_date': '1997-02-15', 'album': {'id': 2, 'name': 'Album'}}
        with tempfile.TemporaryDirectory() as folder, patch('music_domain.albums.ROOT', Path(folder)):
            self.assertIsNone(album_info(song)['release_date'])

    def test_missing_album_can_be_enriched_without_changing_song_release(self):
        song = {'song_id': 'genius:1', 'release_date': None, 'album': {'id': None, 'name': None}}
        with tempfile.TemporaryDirectory() as folder, patch('music_domain.albums.ROOT', Path(folder)):
            write_json(Path(folder)/'data/processed/song_albums.json', {'songs': {'genius:1': {
                'original_album_id': None, 'original_album_name': None, 'name': 'Greater Than One',
                'release_date': '2012-08-28', 'source': 'Apple Music / iTunes', 'source_url': 'https://music.apple.com/us/album/551522981'
            }}})
            info = album_info(song)
        self.assertEqual((info['name'], info['release_date']), ('Greater Than One', '2012-08-28'))
        self.assertIsNone(song['release_date'])
        self.assertIsNone(song['album']['name'])

    def test_old_snapshot_cannot_replace_changed_album_edition(self):
        song = {'song_id': 'genius:1', 'album': {'id': 20, 'name': 'Deluxe Edition'}}
        with tempfile.TemporaryDirectory() as folder, patch('music_domain.albums.ROOT', Path(folder)):
            write_json(Path(folder)/'data/processed/song_albums.json', {'songs': {'genius:1': {
                'original_album_id': 10, 'original_album_name': 'Original Album', 'name': 'Original Album', 'release_date': '1995-01-01'
            }}})
            info = album_info(song)
        self.assertEqual(info['name'], 'Deluxe Edition')
        self.assertIsNone(info['release_date'])

    def test_date_precision_is_preserved_and_impossible_dates_are_rejected(self):
        self.assertEqual(release_date(None, {'year': 1995}), '1995')
        self.assertEqual(release_date(None, {'year': 1995, 'month': 7}), '1995-07')
        self.assertIsNone(release_date('1995-02-30'))
        self.assertIsNone(release_date(None, {'year': 1995, 'month': 13}))


if __name__ == '__main__':
    unittest.main()
