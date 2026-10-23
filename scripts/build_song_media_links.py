"""Genius 로컬 캐시에서 영상 링크를 추출하고 공개 oEmbed로 제목·응답 여부를 확인합니다."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from music_domain.song_links import youtube_url
from music_domain.settings import read_json, write_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="YouTube公開oEmbedで動画タイトルを取得")
    args = parser.parse_args()
    catalog = read_json(ROOT / "data/processed/songs.json")
    ids = {s["genius_id"]: s["song_id"] for s in catalog if s.get("genius_id") is not None}
    found = {}
    for path in (ROOT / "data/raw/api").glob("*.json"):
        try:
            song = read_json(path).get("response", {}).get("song", {})
            if song.get("id") not in ids:
                continue
            urls = [youtube_url(m.get("url")) for m in song.get("media", []) if m.get("provider") == "youtube"]
            found.setdefault(ids[song["id"]], set()).update(u for u in urls if u)
        except (OSError, ValueError, AttributeError):
            continue
    def check(url):
        result = {"url": url, "source": "Genius media", "available": None}
        if args.check:
            endpoint = "https://www.youtube.com/oembed?" + urlencode({"url": url, "format": "json"})
            try:
                with urlopen(Request(endpoint, headers={"User-Agent": "MusicNotes/1.0"}), timeout=8) as response:
                    data = json.load(response)
                result.update(title=data["title"], author=data.get("author_name", ""), available=True)
            except Exception:
                # 조회 실패를 영상 삭제로 단정하지 않습니다. 재생 확인 전에는 검색 링크만 제공합니다.
                result.update(available=False, status="oembed_unconfirmed")
        return result
    urls = sorted({url for values in found.values() for url in values})
    with ThreadPoolExecutor(max_workers=8) as pool:
        details = dict(zip(urls, pool.map(check, urls)))
    output = {song_id: {"videos": [details[url] for url in sorted(values)]} for song_id, values in found.items()}
    write_json(ROOT / "data/processed/song_media_links.json", output)
    print(json.dumps({"songs": len(catalog), "with_genius_video": sum(bool(v) for v in found.values()), "unique_videos": len(urls),
                      "confirmed_videos": sum(d["available"] is True for d in details.values())}))


if __name__ == "__main__":
    main()
