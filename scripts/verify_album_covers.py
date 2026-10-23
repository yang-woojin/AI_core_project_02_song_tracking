"""공식 Apple 앨범과 수록곡을 대조한 커버만 준비. 가수 사진 대체 없음."""

from collections import defaultdict
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from music_domain.settings import ROOT, songs, read_json, write_json
from music_domain.music_catalog import AppleCatalog, key
from music_domain.covers import artwork_url, cache_artwork
from music_domain.curation import core_songs
from music_domain.albums import album_info
from music_domain.catalog import artists
from music_domain.llm import ServiceError


def artist_key(value):
    return key(value.replace('&', ' and '))


def album_key(value):
    return key(re.sub(r'\s*\((?:19|20)\d{2}\)\s*$', '', value))


def album_matches(album, name):
    year = re.search(r'\(((?:19|20)\d{2})\)\s*$', name)
    return (album_key(album.get('collectionName', '')) == album_key(name)
            and (not year or (album.get('releaseDate') or '').startswith(year[1])))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--offline', action='store_true', help='저장된 공식 카탈로그 응답으로만 대조')
    args = parser.parse_args()
    catalog = core_songs(songs(), ROOT)
    client = AppleCatalog()
    client.cache_only = args.offline
    collections, tracks = {}, defaultdict(dict)
    # 기존 정식 API 응답을 재사용합니다. 앨범 객체와 트랙의 collectionId를 함께 대조합니다.
    def ingest(items):
        for item in items:
            cid = item.get('collectionId')
            if item.get('wrapperType') == 'collection' and cid and item.get('collectionType') == 'Album':
                collections[cid] = item
            if item.get('kind') == 'song' and cid and item.get('trackId'):
                tracks[cid][item['trackId']] = item
    for folder in ['data/music_catalog_cache', 'data/album_catalog_cache']:
        for path in (ROOT/folder).glob('*.json'):
            ingest(read_json(path).get('results', []))
    for path in (ROOT/'data/music_catalog_state').glob('*.json'):
        ingest(read_json(path).get('albums', []))
    # 앨범 단위 검색보다 아티스트의 공식 디스코그래피를 먼저 확인합니다.
    for artist in artists():
        try:
            if artist.get('apple_artist_id'):
                artist_id = artist['apple_artist_id']
            else:
                artist_id = client.artist(artist)['artistId']
            ingest(client.get('lookup', id=artist_id, entity='album', limit=200))
        except ServiceError:
            pass
        print('Official discography checked: ' + artist['name'], flush=True)
    aliases = {a['id']: {artist_key(n) for n in [a['name'], *a.get('aliases', [])]} for a in artists()}
    output = {}
    destination = ROOT/'data/processed/song_album_covers.json'
    def save():
        snapshot = dict(output)
        payload = {'checked_at': datetime.now(timezone.utc).isoformat(), 'songs': snapshot,
                                'verified_count': sum(bool(v.get('verified')) for v in snapshot.values()),
                                'display_ready_count': sum(bool(v.get('display_ready')) for v in snapshot.values()),
                                'scope_count': len(catalog)}
        # Windows에서 화면이 같은 JSON을 읽는 짧은 순간의 파일 잠금을 재시도합니다.
        for attempt in range(6):
            try:
                write_json(destination, payload)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(.05 * 2 ** attempt)
    def record(song, album, track=None):
        url = artwork_url(album.get('artworkUrl100'))
        names = set().union(*(aliases.get(a['id'], {artist_key(a['name'])}) for a in song['primary_artists']))
        # 공동 명의를 추정하지 않고 공식 트랙의 아티스트와 앨범 ID를 대조합니다.
        if not url:
            return
        if song.get('source_type') == 'apple_music':
            if not track or track.get('collectionId') != album.get('collectionId') or track.get('artistId') != song.get('external_artist_id'):
                return
        elif artist_key(album.get('artistName', '')) not in names:
            return
        output[song['song_id']] = {'verified': True, 'url': url, 'album_name': album['collectionName'],
            'collection_id': album['collectionId'], 'track_id': track['trackId'] if track else None,
            'match_method': 'official_track_membership' if track else 'stored_album_and_official_album_identity',
            'source_url': album['collectionViewUrl'], 'copyright': album.get('copyright', ''),
            'source': 'Apple Music / iTunes', 'original_album_id': song['album'].get('id'),
            'original_album_name': song['album'].get('name'), 'artist_ids': sorted(a['id'] for a in song['primary_artists'])}
    for song in catalog:
        if song.get('source_type') == 'apple_music':
            for cid, members in tracks.items():
                track = members.get(song.get('apple_track_id'))
                if track and cid in collections:
                    record(song, collections[cid], track)
                    break
    save()
    groups = defaultdict(list)
    for song in catalog:
        if song['song_id'] not in output:
            name = album_info(song).get('name')
            if name:
                groups[(song['primary_artists'][0]['name'], name)].append(song)
    def verify_group(group):
        (artist_name, album_name), members = group
        names = set().union(*(aliases.get(a['id'], {artist_key(a['name'])}) for a in members[0]['primary_artists']))
        candidates = [a for a in list(collections.values()) if album_matches(a, album_name)
                      and artist_key(a.get('artistName', '')) in names]
        if not candidates:
            try:
                hits = client.get('search', term=f'{artist_name} {album_name}', entity='album', limit=50)
                ingest(hits)
                candidates = [a for a in hits if a.get('collectionType') == 'Album'
                              and album_matches(a, album_name)
                              and artist_key(a.get('artistName', '')) in names]
            except ServiceError:
                candidates = []
        # Genius에 저장된 수록 앨범과 같은 이름·같은 가수의 공식 앨범 커버만 연결합니다.
        # 라이브/리믹스 곡을 다른 스튜디오 음반으로 옮겨 연결하지 않습니다.
        for album in candidates:
            cid = album['collectionId']
            for song in members:
                matches = [t for t in tracks[cid].values() if key(t.get('trackName', '')) == key(song['title'])]
                if song['song_id'] not in output:
                    record(song, album, matches[0] if matches else None)
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = [pool.submit(verify_group, group) for group in sorted(groups.items(), key=lambda p: -len(p[1]))]
        for number, future in enumerate(as_completed(pending), 1):
            future.result()
            if number % 10 == 0:
                save()
                print(f'Album groups {number}/{len(groups)}; verified covers {len(output)}/{len(catalog)}', flush=True)
    urls = sorted({v['url'] for v in output.values()})
    with ThreadPoolExecutor(max_workers=4) as pool:
        ready = dict(zip(urls, pool.map(cache_artwork, urls)))
    for item in output.values():
        item['display_ready'] = ready[item['url']]
    cached = sum(ready.values())
    save()
    print({'verified_songs': len(output), 'total': len(catalog), 'cached_albums': cached, 'album_covers': len(urls)}, flush=True)


if __name__ == '__main__':
    main()
