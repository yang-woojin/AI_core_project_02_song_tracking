"""여러 아티스트의 카탈로그를 곡 ID로 병합하고 수집 진행 상태를 보존합니다."""

import re
import threading
import unicodedata
from datetime import datetime, timezone

from .domain import artist_role, normalize_song, save_dataset, index_record
from .genius import GeniusClient
from .llm import ServiceError
from .settings import ROOT, read_json, write_json, songs
from .curation import core_policy, core_entry, verified_artist_ids

CATALOG_LOCK = threading.RLock()


def search_key(value):
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", value).casefold())


def artists(include_archived=False):
    seed = {a["id"]: a for a in read_json(ROOT / "neo_soul_artists.json")}
    path = ROOT / "data/processed/artists.json"
    if path.exists():
        for artist in read_json(path):
            seed[artist["id"]] = {**seed.get(artist["id"], {}), **artist}
    policy = core_policy(ROOT)
    verified = verified_artist_ids(ROOT, policy)
    return sorted([a for a in seed.values() if include_archived or (core_entry(a, policy)
                   and (verified is None or a["id"] in verified))], key=lambda a: a["name"].casefold())


def save_artist(artist):
    with CATALOG_LOCK:
        records = {a["id"]: a for a in artists(include_archived=True)}
        old = records.get(artist["id"], {})
        portrait = old.get("representative_image_url") or old.get("image_url") or artist.get("representative_image_url") or artist.get("image_url")
        records[artist["id"]] = {**old, **artist}
        if portrait:
            records[artist["id"]].update(image_url=portrait, representative_image_url=portrait)
        write_json(ROOT / "data/processed/artists.json", list(records.values()))
        return records[artist["id"]]


def artist_songs(catalog, artist_id, role="all"):
    return [s for s in catalog if artist_role(s, artist_id) in ({"primary", "featured"} if role == "all" else {role})]


def find_artists(query):
    key = search_key(query)
    return [a for a in artists() if not key or any(key in search_key(n) for n in [a["name"], *a.get("aliases", [])])]


def find_songs(catalog, query="", artist_id=None, role="all"):
    from .discovery import resolve_people
    from .curation import core_songs
    catalog = core_songs(catalog, ROOT)
    resolved = resolve_people(query, catalog)
    query = resolved["condition"]
    pool = artist_songs(catalog, artist_id, role) if artist_id is not None else list(catalog)
    if artist_id is None and role != "all":
        registered_ids = {a["id"] for a in artists()}
        pool = [s for s in pool if any(artist_role(s, artist_id) == role for artist_id in registered_ids)]
    tokens = [search_key(t) for t in re.sub(r"\s*&\s*", "&", query).split() if search_key(t)]
    result = []
    for song in pool:
        haystack = search_key(" ".join([song["title"], song["album"].get("name") or ""] +
                                     [a["name"] for a in song["primary_artists"] + song["featured_artists"]]))
        if all(token in haystack for token in tokens):
            result.append(song)
    return sorted(result, key=lambda s: (search_key(s["title"]) != search_key(query), s["title"].casefold(), s["song_id"]))


def search_genius_artists(query, settings, client=None, page=1):
    if not query.strip() or len(query) > 150:
        raise ServiceError("아티스트 검색어는 1~150자로 입력하세요.")
    known = find_artists(query)
    canonical = known[0]["name"] if len(known) == 1 else query
    client = client or GeniusClient(settings, ROOT / "data/raw/api")
    hits = client.get("search", q=canonical, page=page, per_page=50).get("hits", [])
    result = {}
    for hit in hits:
        song = hit.get("result") or {}
        refs = [song.get("primary_artist"), *song.get("primary_artists", []), *song.get("featured_artists", [])]
        for ref in refs:
            if isinstance(ref, dict) and ref.get("id") is not None and core_entry(ref, core_policy(ROOT)):
                result[int(ref["id"])] = {"id": int(ref["id"]), "name": ref.get("name", ""),
                                          "image_url": ref.get("image_url"), "source_url": ref.get("url", "")}
    return sorted(result.values(), key=lambda a: (search_key(canonical) not in search_key(a["name"]), a["name"].casefold()))


def register_artist(artist_id, settings, aliases=None, basis="", reference="", client=None, representative_image_url=None):
    if not basis.strip():
        raise ServiceError("Neo Soul 목록에 등록하는 선정 근거를 입력하세요.")
    client = client or GeniusClient(settings, ROOT / "data/raw/api")
    raw = client.get(f"artists/{int(artist_id)}", text_format="plain")["artist"]
    if int(raw["id"]) != int(artist_id):
        raise ServiceError("Genius 아티스트 ID가 일치하지 않습니다.")
    if not core_entry(raw, core_policy(ROOT)):
        raise ServiceError("네오 소울 중심 활동의 선정 근거를 검토한 검색 대상만 등록할 수 있습니다.")
    existing = next((a for a in artists(include_archived=True) if a["id"] == int(artist_id)), {})
    return save_artist({**existing, "id": int(raw["id"]), "name": raw["name"], "image_url": raw.get("image_url"),
                        "representative_image_url": representative_image_url or existing.get("representative_image_url"),
                        "description": (raw.get("description") or {}).get("plain", ""),
                        "source_url": raw.get("url", ""), "aliases": list(dict.fromkeys([*existing.get("aliases", []), *(aliases or [])])),
                        "genre": "Neo Soul", "classification_basis": basis.strip(),
                        "classification_source": reference.strip() or "user-curated"})


def merge_catalog(incoming, directory=None):
    directory = directory or ROOT / "data/processed"
    path = directory / "songs.json"
    with CATALOG_LOCK:
        current = read_json(path) if path.exists() else []
        records = {s["song_id"]: s for s in current}
        added = 0
        for song in incoming:
            old = records.get(song["song_id"], {})
            added += not bool(old)
            roles = {int(r["id"]): r for r in old.get("target_artist_roles", [])}
            roles.update({int(r["id"]): r for r in song.get("target_artist_roles", [])})
            records[song["song_id"]] = {**old, **song, "target_artist_roles": list(roles.values())}
        directory.mkdir(parents=True, exist_ok=True)
        # 기존 데이터의 복구용 스냅샷을 먼저 보존합니다.
        if path.exists():
            write_json(directory / "songs.before-merge.json", current)
        report = save_dataset(list(records.values()), directory)
        return {**report, "added": added, "updated": len(incoming) - added}


def import_artist_page(artist_id, settings, client=None, restart=False):
    client = client or GeniusClient(settings, ROOT / "data/raw/api")
    artist = next((a for a in artists() if a["id"] == int(artist_id)), None)
    if artist is None:
        raise ServiceError("먼저 아티스트를 목록에 등록하세요.")
    page = 1 if restart else artist.get("next_page", 1)
    if page is None:
        return {"complete": True, "added": 0, "imported": [], "message": "곡 목록을 끝까지 확인했습니다."}
    raw_artist = client.get(f"artists/{int(artist_id)}", text_format="plain")["artist"]
    if int(raw_artist["id"]) != int(artist_id):
        raise ServiceError("Genius 아티스트 ID가 일치하지 않습니다.")
    response = client.get(f"artists/{int(artist_id)}/songs", page=page, per_page=50, sort="popularity")
    next_page = response.get("next_page")
    if next_page is not None and (type(next_page) is not int or next_page <= page):
        raise ServiceError("Genius 곡 목록의 다음 페이지가 유효하지 않습니다.")
    incoming = []
    for item in response.get("songs", []):
        song = normalize_song(client.get(f"songs/{int(item['id'])}", text_format="plain")["song"])
        if song["genius_id"] != int(item["id"]):
            raise ServiceError("Genius 곡 상세의 ID가 목록과 일치하지 않습니다.")
        role = artist_role(song, artist_id)
        if role:
            song["target_artist_roles"] = [{"id": int(artist_id), "name": raw_artist["name"], "role": role}]
            incoming.append(song)
    # 보조 카탈로그에 먼저 저장된 같은 녹음 제목을 Genius ID로 중복 추가하지 않습니다.
    path = ROOT / "data/processed/songs.json"
    existing = read_json(path) if path.exists() else []
    external = {(search_key(s["title"]), tuple(sorted(a["id"] for a in s["primary_artists"])))
                for s in existing if s.get("source_type") == "apple_music"}
    incoming = [s for s in incoming if (search_key(s["title"]), tuple(sorted(a["id"] for a in s["primary_artists"]))) not in external]
    report = merge_catalog(incoming)
    save_artist({**artist, "name": raw_artist["name"], "image_url": raw_artist.get("image_url"), "source_url": raw_artist.get("url", ""),
                 "next_page": next_page, "last_page": page, "complete": next_page is None,
                 "synced_at": datetime.now(timezone.utc).isoformat()})
    return {**report, "complete": next_page is None, "page": page, "next_page": next_page, "imported": incoming}


def index_imported(settings, imported):
    from .llm import LLM
    from .store import upsert_records
    if imported:
        return upsert_records(settings, LLM(settings), settings["metadata_collection"], [index_record(s) for s in imported])
    return None


def ensure_song_index(song, settings, llm):
    from .store import collection, upsert_records
    record = index_record(song)
    with collection(settings, llm, settings["metadata_collection"]) as meta:
        found = meta.get(ids=[song["song_id"]], include=["documents"])
    if not found["ids"] or found["documents"][0] != record["document"]:
        upsert_records(settings, llm, settings["metadata_collection"], [record])
