"""전체 곡의 Genius 앨범 상세와 누락 수록 정보(Apple)를 출처와 함께 준비합니다."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import threading
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from music_domain.settings import config, songs, write_json, read_json
from music_domain.genius import GeniusClient, GeniusError
from music_domain.albums import release_date
from music_domain.llm import digest
from music_domain.video_resolver import name_key


def main():
    settings = config()
    catalog = songs()
    album_ids = sorted({s['album']['id'] for s in catalog if s['album'].get('id')})
    albums = {}
    rate = threading.Lock()
    last = [0.0]
    def fetch_album(number):
        with rate:
            time.sleep(max(0, .55 - (time.monotonic() - last[0])))
            last[0] = time.monotonic()
        try:
            raw = GeniusClient(settings, ROOT/'data/raw/api').get(f'albums/{number}', text_format='plain').get('album', {})
            if raw.get('id') == number:
                return {'name': raw.get('name'), 'release_date': release_date(raw.get('release_date'), raw.get('release_date_components')),
                        'source': 'Genius', 'source_url': raw.get('url', '')}
        except GeniusError:
            pass
        return None
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(fetch_album, number): number for number in album_ids}
        for n, future in enumerate(as_completed(futures), 1):
            albums[futures[future]] = future.result()
            if n % 30 == 0:
                print(f'Genius albums checked {n}/{len(album_ids)}', flush=True)
    output = {}
    for song in catalog:
        album = song['album']
        found = albums.get(album.get('id')) or {}
        output[song['song_id']] = {'name': found.get('name') or album.get('name'), 'release_date': found.get('release_date'),
                                  'source': 'Genius', 'source_url': found.get('source_url') or '',
                                  'original_album_id': album.get('id'), 'original_album_name': album.get('name')}
    def save():
        write_json(ROOT/'data/processed/song_albums.json', {'checked_at': datetime.now(timezone.utc).isoformat(), 'songs': output})
    save()
    apple_last = [0.0]
    def apple(endpoint, **params):
        url = 'https://itunes.apple.com/' + endpoint + '?' + urlencode({'country': 'US', **params})
        path = ROOT/'data/album_catalog_cache'/(digest(url)+'.json')
        if path.exists():
            return read_json(path).get('results', [])
        time.sleep(max(0, 3.1-(time.monotonic()-apple_last[0])))
        apple_last[0] = time.monotonic()
        try:
            with urlopen(Request(url, headers={'User-Agent': 'MusicNotes/1.0'}), timeout=15) as response:
                data = json.load(response)
            write_json(path, data)
            return data.get('results', [])
        except Exception:
            return []
    # 누락 앨범은 곡명·가수를 정확히 대조한 뒤 앨범 ID로 다시 조회합니다.
    pending = {}
    missing = [s for s in catalog if not s['album'].get('name')]
    for n, song in enumerate(missing, 1):
        artist = song['primary_artists'][0]['name']
        hits = apple('search', term=f"{artist} {song['title']}", entity='song', limit=50)
        matched = [h for h in hits if h.get('kind') == 'song' and name_key(h.get('trackName','')) == name_key(song['title'])
                   and name_key(h.get('artistName','')) in {name_key(a['name']) for a in song['primary_artists']}]
        album_choices = {h['collectionId']:h for h in matched if h.get('collectionId')}
        # 여러 수록본이 있으면 임의로 원 수록 앨범을 단정하지 않습니다.
        if len(album_choices) == 1:
            number, track = next(iter(album_choices.items()))
            pending[song['song_id']] = (number, track)
        print(f'Missing album searched {n}/{len(missing)}', flush=True)
    collection_ids = sorted({value[0] for value in pending.values()})
    apple_albums = {}
    for start in range(0, len(collection_ids), 40):
        for item in apple('lookup', id=','.join(str(n) for n in collection_ids[start:start+40]), entity='album'):
            if item.get('wrapperType') == 'collection' and item.get('collectionId'):
                apple_albums[item['collectionId']] = item
    for song_id,(number,track) in pending.items():
        item = apple_albums.get(number)
        if item:
            output[song_id].update(name=item.get('collectionName'), release_date=release_date((item.get('releaseDate') or '')[:10]),
                                   source='Apple Music / iTunes', source_url=item.get('collectionViewUrl') or track.get('collectionViewUrl'),
                                   collection_id=number)
    save()
    print({'songs':len(catalog),'with_album':sum(bool(v['name']) for v in output.values()),
           'with_album_release_date':sum(bool(v['release_date']) for v in output.values())}, flush=True)


if __name__ == '__main__':
    main()
