import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from music_domain.music_catalog import import_apple_page, import_with_fallback, normalize_track, AppleCatalog
from music_domain.catalog import merge_catalog
from music_domain.domain import normalize_song
from music_domain.documents import self_document
from music_domain.genius import GeniusError
from music_domain.llm import ServiceError
from music_domain.presentation import album_cover
from test_domain import raw_song


class MusicCatalogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        cache_patch = patch('music_domain.covers.cache_artwork', return_value=True)
        cache_patch.start()
        self.addCleanup(cache_patch.stop)
        self.root = Path(temp.name)
        for module in ['catalog', 'music_catalog', 'settings']:
            p = patch('music_domain.' + module + '.ROOT', self.root)
            p.start()
            self.addCleanup(p.stop)
        self.artist = {'id': 10, 'name': 'Primary'}
        (self.root / 'neo_soul_artists.json').write_text(json.dumps([self.artist]), encoding='utf-8')
        self.album = {'collectionId': 80, 'artistId': 900, 'collectionName': 'Album', 'wrapperType': 'collection',
                      'releaseDate': '2001-01-01T00:00:00Z', 'collectionViewUrl': 'https://music.apple.com/us/album/80'}
        self.tracks = [{'kind': 'song', 'artistId': 900, 'collectionId': 80, 'trackId': i,
                        'trackName': 'Song ' + str(i), 'collectionName': 'Album', 'releaseDate': '2001-02-01T00:00:00Z',
                        'trackViewUrl': f'https://music.apple.com/us/album/80?i={i}',
                        'artworkUrl100': 'https://is1-ssl.mzstatic.com/image/100x100.jpg'} for i in range(1, 72)]
        self.client = Mock()
        self.client.artist.return_value = {'artistId': 900}
        self.client.get.side_effect = lambda endpoint, **p: [self.album] if p['entity'] == 'album' else [self.album, *self.tracks]

    def test_two_pages_add_unique_tracks_preserve_genius_and_real_sources(self):
        old = normalize_song(raw_song())
        old['title'] = 'Song 1'
        merge_catalog([old])
        first = import_apple_page(10, self.client)
        second = import_apple_page(10, self.client)
        third = import_apple_page(10, self.client)
        self.assertEqual((first['added'], second['added'], third['added']), (50, 20, 0))
        self.assertFalse(first['complete'])
        self.assertTrue(second['complete'])
        saved = json.loads((self.root / 'data/processed/songs.json').read_text(encoding='utf-8'))
        self.assertEqual(len(saved), 71)
        self.assertEqual(next(s for s in saved if s['song_id'] == old['song_id']), {**old, 'target_artist_roles': []})
        track = first['imported'][0]
        self.assertEqual(track['writers'], [])
        self.assertIsNone(track['genius_id'])
        self.assertEqual(track['album']['release_date'], '2001-01-01')
        self.assertEqual(track['release_date'], '2001-02-01')
        self.assertTrue(track['album']['artwork_verified'])
        self.assertEqual(album_cover(track), '')  # 다운로드를 대체한 단위 테스트에서는 외부 URL로 표시하지 않음
        self.assertEqual(self_document(track)['source_type'], 'apple_api_document')
        self.assertEqual(self.client.get.call_count, 2)

    def test_same_title_live_and_other_artists_not_conflated(self):
        self.tracks += [{**self.tracks[0], 'trackId': 100, 'trackName': 'Song 1 (Live)'},
                        {**self.tracks[0], 'trackId': 101, 'artistId': 999, 'trackName': 'Wrong Artist'}]
        first = import_apple_page(10, self.client)
        second = import_apple_page(10, self.client)
        titles = [s['title'] for s in first['imported'] + second['imported']]
        self.assertIn('Song 1 (Live)', titles)
        self.assertNotIn('Wrong Artist', titles)

    def test_failed_provider_does_not_advance_cursor_or_change_songs(self):
        self.client.get.side_effect = [[self.album], ServiceError('offline')]
        with self.assertRaises(ServiceError):
            import_apple_page(10, self.client)
        self.assertFalse((self.root / 'data/processed/songs.json').exists())
        self.assertFalse((self.root / 'data/music_catalog_state/10.json').exists())

    def test_genius_failure_automatically_uses_other_provider(self):
        # Ten prior songs ensure Genius is attempted first.
        merge_catalog([{**normalize_song(raw_song(i)), 'title': str(i)} for i in range(1, 11)])
        genius = Mock(side_effect=GeniusError('offline'))
        result = import_with_fallback(10, {}, genius_import=genius,
                                      apple_import=lambda i: import_apple_page(i, self.client))
        self.assertEqual(result['added'], 50)
        self.assertEqual(result['provider'], 'Apple Music / iTunes')
        genius.assert_called_once()

    def test_low_coverage_uses_alternative_without_waiting_for_genius(self):
        genius = Mock(side_effect=AssertionError('should not call'))
        result = import_with_fallback(10, {}, genius_import=genius,
                                      apple_import=lambda i: import_apple_page(i, self.client))
        self.assertEqual(result['added'], 50)
        genius.assert_not_called()

    def test_ambiguous_artist_is_rejected(self):
        client = AppleCatalog()
        with patch.object(client, 'get', return_value=[{'artistId': i, 'artistName': 'Primary',
                                                       'primaryGenreName': 'R&B/Soul'} for i in [1, 2]]):
            with self.assertRaises(ServiceError):
                client.artist(self.artist)


if __name__ == '__main__':
    unittest.main()
