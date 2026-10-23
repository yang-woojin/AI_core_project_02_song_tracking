"""공개 Apple 카탈로그로 곡이 적은 아티스트를 보완. 재실행해도 기존 곡 보존."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from music_domain.catalog import artists, artist_songs
from music_domain.settings import songs, write_json, ROOT
from music_domain.music_catalog import import_apple_page
from music_domain.llm import ServiceError


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--artist-id", type=int)
    parser.add_argument("--below", type=int, default=10)
    args = parser.parse_args()
    results = []
    for artist in artists():
        before = len(artist_songs(songs(), artist["id"]))
        if (args.artist_id is not None and artist["id"] != args.artist_id) or (args.artist_id is None and before >= args.below):
            continue
        try:
            result = import_apple_page(artist["id"])
            row = {"artist": artist["name"], "artist_id": artist["id"], "before": before,
                   "added": result["added"], "after": len(artist_songs(songs(), artist["id"])),
                   "provider_complete": result["complete"]}
        except ServiceError as error:
            row = {"artist": artist["name"], "before": before, "error": str(error)}
        results.append(row)
        print(row, flush=True)
        write_json(ROOT / "data/processed/catalog_supplement_report.json", results)


if __name__ == "__main__":
    main()
