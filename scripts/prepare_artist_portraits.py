"""디렉터리와 Genius 아티스트 ID에 연결된 대표 사진을 확인·저장합니다."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
import sys
from urllib.request import Request, urlopen

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from music_domain.settings import ROOT, config, write_json
from music_domain.artist_directory import directory_artists
from music_domain.artist_portraits import portrait_url, portrait_path
from music_domain.genius import GeniusClient, GeniusError


def main():
    settings = config()
    def prepare(entry):
        original = entry.get('representative_image_url') or entry.get('image_url') or ''
        def download(value):
            url = portrait_url(value)
            if not url:
                return None
            path = portrait_path(entry['id'], url)
            if not path.exists():
                try:
                    with urlopen(Request(url, headers={'User-Agent': settings['user_agent']}), timeout=12) as response:
                        raw = response.read(8_000_001)
                    if len(raw) > 8_000_000:
                        return None
                    image = Image.open(BytesIO(raw))
                    image.load()
                    if min(image.size) < 60:
                        return None
                    image = image.convert('RGB')
                    image.thumbnail((600, 600))
                    path.parent.mkdir(parents=True, exist_ok=True)
                    image.save(path, format='JPEG', quality=92)
                except (OSError, ValueError):
                    return None
            return {'artist_id': entry['id'], 'name': entry['name'], 'original_image_url': original,
                    'image_url': url, 'source_url': entry.get('source_url') or entry.get('wiki_url'),
                    'checked_at': datetime.now(timezone.utc).isoformat()}
        record = download(original)
        if not record:
            try:
                artist = GeniusClient({**settings, 'max_retries': 0, 'request_timeout_seconds': 8}, ROOT/'data/raw/api').get(f"artists/{entry['id']}", text_format='plain')['artist']
                if artist['id'] == entry['id']:
                    record = download(artist.get('image_url'))
            except (GeniusError, KeyError, ValueError):
                pass
        print(entry['name'] + ': ' + ('portrait ready' if record else 'unavailable'), flush=True)
        return str(entry['id']), record
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(pool.map(prepare, directory_artists()))
    write_json(ROOT/'data/processed/artist_portraits.json', {'artists': {k:v for k,v in results.items() if v}})
    print({'ready':sum(bool(v) for v in results.values()), 'total':len(results)}, flush=True)


if __name__ == '__main__':
    main()
