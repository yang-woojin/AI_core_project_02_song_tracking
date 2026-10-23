import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image

from music_domain.covers import artwork_url, image_path, verified_cover
from music_domain.settings import write_json


class OfficialCoverTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        p = patch('music_domain.covers.ROOT', self.root)
        p.start()
        self.addCleanup(p.stop)
        self.song = {'song_id': 'genius:1', 'primary_artists': [{'id': 10, 'name': 'Singer'}],
                     'album': {'id': 20, 'name': 'Album', 'cover_art_url': 'https://images.genius.com/unverified.jpg'},
                     'image_url': 'https://images.genius.com/artist-photo.jpg'}
        self.url = 'https://is1-ssl.mzstatic.com/image/600x600bb.jpg'

    def manifest(self, **changes):
        record = {'verified': True, 'url': self.url, 'original_album_id': 20,
                  'original_album_name': 'Album', 'artist_ids': [10], **changes}
        write_json(self.root/'data/processed/song_album_covers.json', {'songs': {'genius:1': record}})

    def test_artist_photo_or_unverified_genius_art_is_never_used(self):
        self.assertEqual(verified_cover(self.song), '')

    def test_verified_cover_is_high_resolution_and_waits_for_prepared_image(self):
        self.manifest(url=self.url.replace('600x600', '100x100'))
        self.assertEqual(artwork_url(self.url.replace('600x600', '100x100')), self.url)
        self.assertEqual(verified_cover(self.song), '')

    def test_wrong_album_edition_or_artist_cannot_reuse_a_cached_cover(self):
        for fields in [{'original_album_id': 21}, {'original_album_name': 'Other Edition'}, {'artist_ids': [11]}]:
            self.manifest(**fields)
            self.assertEqual(verified_cover(self.song), '')

    def test_local_verified_image_works_without_remote_image_requests(self):
        self.manifest()
        path = image_path(self.url)
        path.parent.mkdir(parents=True)
        Image.new('RGB', (600, 600)).save(path, format='JPEG')
        self.assertTrue(verified_cover(self.song).startswith('data:image/jpeg;base64,/9j/'))

    def test_untrusted_hosts_are_rejected_even_if_manifest_claims_verified(self):
        self.manifest(url='https://is1-ssl.mzstatic.com.evil.test/photo.jpg')
        self.assertEqual(verified_cover(self.song), '')
        self.assertEqual(artwork_url('http://is1-ssl.mzstatic.com/photo.jpg'), '')


if __name__ == '__main__':
    unittest.main()
