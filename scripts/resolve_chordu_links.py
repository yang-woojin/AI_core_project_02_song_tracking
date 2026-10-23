"""Genius/검증 영상에 해당하는 ChordU 무료 코드 페이지 링크만 확인합니다.

코드·가사·악보 원문은 저장하지 않습니다.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import html
from pathlib import Path
import re
import sys
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from music_domain.settings import read_json, write_json, songs
from music_domain.curation import core_songs
from music_domain.song_links import youtube_url
from music_domain.video_resolver import base_title, name_key
from scripts.resolve_theorytab_links import slug


def main():
    catalog = core_songs(songs(), ROOT)
    ids = {s["genius_id"]: s["song_id"] for s in catalog if s.get("genius_id") is not None}
    versions_path = ROOT / "data/processed/song_video_versions.json"
    versions = read_json(versions_path) if versions_path.exists() else {}
    candidates = {s["song_id"]: [] for s in catalog}
    def add(song_id, value):
        url = youtube_url(value)
        if url:
            video_id = parse_qs(urlparse(url).query)["v"][0]
            if video_id not in candidates[song_id]:
                candidates[song_id].append(video_id)
    for song in catalog:
        entry = versions.get(song["song_id"], {})
        for kind in ["audio", "live"]:
            add(song["song_id"], (entry.get(kind) or {}).get("url"))
        for media in song.get("media", []):
            add(song["song_id"], media.get("url"))
    for path in (ROOT / "data/raw/api").glob("*.json"):
        try:
            raw = read_json(path).get("response", {}).get("song", {})
            if raw.get("id") in ids:
                for media in raw.get("media", []):
                    if media.get("provider") == "youtube":
                        add(ids[raw["id"]], media.get("url"))
        except (OSError, ValueError, AttributeError):
            continue
    def verify(song, video_id):
        url = f"https://chordu.com/chords-tabs-{slug(base_title(song['title'])) or 'song'}-id_{video_id}"
        try:
            with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=12) as response:
                if urlparse(response.url).hostname not in {"chordu.com", "www.chordu.com"}:
                    return None
                page = response.read(2_000_000).decode("utf-8")
            match = re.search(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
            title = html.unescape(match[1]) if match else ""
            if not title.endswith("ChordU") or "Chords used:" not in page:
                return None
            # 유튜브 ID에 연계된 페이지인지와 곡 제목을 모두 확인합니다.
            if video_id not in page or name_key(base_title(song["title"])) not in name_key(title):
                return None
            return {"available": True, "provider": "ChordU", "url": url, "title": title,
                    "video_id": video_id, "checked_at": datetime.now(timezone.utc).isoformat(),
                    "note": "기본 코드 조회 무료 · 자동 분석 · 일부 기능 유료"}
        except Exception:
            return None
    def resolve(song):
        for video_id in candidates[song["song_id"]]:
            found = verify(song, video_id)
            if found:
                return found
        return {"available": False, "status": "chord_page_not_confirmed"}
    output = {}
    destination = ROOT / "data/processed/song_chord_links.json"
    with ThreadPoolExecutor(max_workers=4) as pool:
        tasks = {pool.submit(resolve, song): song["song_id"] for song in catalog}
        for task in as_completed(tasks):
            output[tasks[task]] = task.result()
            if len(output) % 50 == 0:
                write_json(destination, output)
                print(f"Checked {len(output)}/{len(catalog)} songs", flush=True)
    write_json(destination, output)
    print({"songs": len(catalog), "chordu_links": sum(x["available"] for x in output.values())}, flush=True)


if __name__ == "__main__":
    main()
