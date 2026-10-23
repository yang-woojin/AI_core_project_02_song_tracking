"""장르 후보 수집과 사람이 검토한 공개 검색 대상을 분리합니다."""

import re
import unicodedata

from .settings import read_json


def name_key(value):
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", value).casefold())


def core_policy(root):
    path = root / "neo_soul_core.json"
    # Legacy isolated datasets may have no curation file; the application ships one.
    return read_json(path) if path.exists() else None


def verified_artist_ids(root, policy=None):
    """검증 정책을 쓰는 공개 목록은 API 상세·곡 목록 확인을 마친 ID만 허용합니다."""
    policy = core_policy(root) if policy is None else policy
    if not policy or not policy.get("require_genius_verification"):
        return None
    path = root / "data/processed/genius_artist_access.json"
    if not path.exists():
        return set()
    try:
        rows = read_json(path).get("artists", {}).values()
        return {r["id"] for r in rows if type(r.get("id")) is int and r["id"] > 0
                and r.get("verified") is True and r.get("songs_available") is True}
    except (OSError, ValueError, AttributeError, KeyError):
        return set()


def core_entry(artist, policy):
    if policy is None:
        return {"legacy": True}
    for entry in policy["entries"]:
        if artist.get("id") is not None and entry.get("id") == artist["id"]:
            return entry
        if name_key(artist.get("name", "")) in {name_key(n) for n in [entry["name"], *entry.get("names", [])]}:
            # Do not let another artist with the same name replace a verified Genius ID.
            if entry.get("id") and artist.get("id") is not None and entry["id"] != artist["id"]:
                continue
            return entry
    return None


def core_songs(catalog, root):
    policy = core_policy(root)
    if policy is None:
        return catalog
    return [song for song in catalog if any(core_entry(a, policy) for a in
            [*song.get("primary_artists", []), *song.get("featured_artists", [])])]
