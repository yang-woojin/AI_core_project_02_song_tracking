"""현재 공개 곡 전체의 음원/라이브 직접 영상 주소를 준비합니다. API 키 불필요."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from music_domain.settings import read_json, write_json, songs
from music_domain.curation import core_songs
from music_domain.video_resolver import base_title, name_key, fetch_json_video_candidates, candidate_matches, confirm_video
from music_domain.llm import digest


def main():
    catalog = core_songs(songs(), ROOT)
    output_path = ROOT / "data/processed/song_video_versions.json"
    prior = read_json(output_path) if output_path.exists() else {}
    groups = {}
    for song in catalog:
        artist = song["primary_artists"][0]["name"]
        title = base_title(song["title"])
        groups.setdefault((artist, title), []).append(song["song_id"])
    cache_dir = ROOT / "data/youtube_search_cache"
    def resolve(artist, title, kind):
        query = f"{artist} {title} " + ("official audio" if kind == "audio" else "live performance")
        path = cache_dir / (digest([query, "metadata-v2"]) + ".json")
        if path.exists():
            candidates = read_json(path)
        else:
            try:
                candidates = fetch_json_video_candidates(query)
                if candidates:
                    write_json(path, candidates)
            except Exception:
                return None
        matches = [c for c in candidates if candidate_matches(c, artist, title, kind)]
        for candidate in matches[:4]:
            confirmed = confirm_video(candidate)
            if confirmed and candidate_matches(confirmed, artist, title, kind):
                return {**confirmed, "kind": kind, "resolver_version": 2, "checked_at": datetime.now(timezone.utc).isoformat()}
        return None
    tasks = {}
    completed = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for (artist, title), ids in groups.items():
            for kind in ["audio", "live"]:
                for i in ids:
                    old = prior.get(i, {}).get(kind)
                    if old and (old.get("resolver_version") != 2 or not candidate_matches(old, artist, title, kind)):
                        prior[i][kind] = None
                existing = next((prior.get(i, {}).get(kind) for i in ids if prior.get(i, {}).get(kind)), None)
                if existing:
                    for i in ids:
                        prior.setdefault(i, {})[kind] = existing
                else:
                    tasks[pool.submit(resolve, artist, title, kind)] = (ids, kind)
        for task in as_completed(tasks):
            ids, kind = tasks[task]
            value = task.result()
            for i in ids:
                prior.setdefault(i, {})[kind] = value
            completed += 1
            if completed % 40 == 0:
                write_json(output_path, prior)
                print(f"Checked {completed}/{len(tasks)} version searches", flush=True)
    write_json(output_path, prior)
    print({"songs": len(catalog), "audio": sum(bool(prior.get(s["song_id"], {}).get("audio")) for s in catalog),
           "live": sum(bool(prior.get(s["song_id"], {}).get("live")) for s in catalog)}, flush=True)


if __name__ == "__main__":
    main()
