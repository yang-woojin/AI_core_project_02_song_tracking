"""공개 선정 아티스트의 Genius 실제 ID·정보·곡 목록 접근을 확인합니다."""

from datetime import datetime, timezone
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from music_domain.settings import config, read_json, write_json
from music_domain.genius import GeniusClient, GeniusError
from music_domain.catalog import artists, save_artist, search_key


def main():
    settings = config()
    client = GeniusClient(settings, ROOT / "data/raw/api")
    policy = read_json(ROOT / "neo_soul_core.json")
    registered = artists(include_archived=True)
    directory = read_json(ROOT / "neo_soul_directory.json")
    cached = {}
    for path in (ROOT / "data/raw/api").glob("*.json"):
        try:
            response = read_json(path).get("response", {})
            refs = [response.get("artist")]
            song = response.get("song") or {}
            refs.extend(song.get("primary_artists", []) + song.get("featured_artists", []) + song.get("writer_artists", []) + song.get("producer_artists", []))
            for ref in refs:
                if isinstance(ref, dict) and ref.get("id") and ref.get("name"):
                    cached.setdefault(search_key(ref["name"]), set()).add(int(ref["id"]))
        except (OSError, ValueError, AttributeError):
            continue
    verified, failed = {}, []
    for entry in policy["entries"]:
        canonical = re.sub(r"\s*\([^)]*\)$", "", entry["name"]).strip()
        names = {search_key(n) for n in [entry["name"], canonical, *entry.get("names", [])]}
        candidates = []
        def add(value):
            if type(value) is int and value > 0 and value not in candidates:
                candidates.append(value)
        add(entry.get("id"))
        for artist in registered:
            if search_key(artist["name"]) in names:
                add(artist["id"])
        for row in directory["entries"]:
            if search_key(row["name"]) in names:
                add(row.get("genius_id")); add(row.get("genius_numeric_id"))
        for name in names:
            for value in sorted(cached.get(name, set())):
                add(value)
        try:
            if not candidates:
                for query in dict.fromkeys([canonical, *entry.get("names", [])]):
                    result = client.get("search", q=query, per_page=50, page=1)
                    for hit in result.get("hits", []):
                        song = hit.get("result") or {}
                        for ref in [song.get("primary_artist"), *song.get("primary_artists", []), *song.get("featured_artists", [])]:
                            if isinstance(ref, dict) and search_key(ref.get("name", "")) in names:
                                add(ref.get("id"))
            chosen = None
            for number in candidates:
                raw = client.get(f"artists/{number}", text_format="plain").get("artist", {})
                if raw.get("id") != number or search_key(raw.get("name", "")) not in names:
                    continue
                listing = client.get(f"artists/{number}/songs", per_page=1, page=1, sort="popularity")
                if isinstance(listing.get("songs"), list) and listing["songs"]:
                    chosen = raw
                    break
            if not chosen:
                failed.append(entry["name"])
                print(ascii({"artist": entry["name"], "status": "unconfirmed"}), flush=True)
                continue
            number = chosen["id"]
            entry["id"] = number
            entry["names"] = list(dict.fromkeys([*entry.get("names", []), entry["name"], chosen["name"]]))
            verified[str(number)] = {"id": number, "name": chosen["name"], "verified": True, "songs_available": True,
                                     "checked_at": datetime.now(timezone.utc).isoformat()}
            previous = next((a for a in registered if a["id"] == number), {})
            save_artist({**previous, "id": number, "name": chosen["name"],
                         "aliases": list(dict.fromkeys([*previous.get("aliases", []), *entry.get("aliases", []), *entry.get("names", [])])),
                         "image_url": chosen.get("image_url"), "source_url": chosen.get("url", ""),
                         "description": (chosen.get("description") or {}).get("plain", ""), "genre": "Neo Soul",
                         "classification_basis": entry["basis"], "classification_source": entry["sources"][0]})
            print(ascii({"artist": chosen["name"], "id": number, "status": "verified"}), flush=True)
        except GeniusError:
            failed.append(entry["name"])
            print(ascii({"artist": entry["name"], "status": "api_unavailable"}), flush=True)
    write_json(ROOT / "data/processed/genius_artist_access.json", {"checked_at": datetime.now(timezone.utc).isoformat(), "artists": verified, "unconfirmed": failed})
    policy["require_genius_verification"] = True
    write_json(ROOT / "neo_soul_core.json", policy)
    print({"verified": len(verified), "unconfirmed": len(failed)}, flush=True)


if __name__ == "__main__":
    main()
