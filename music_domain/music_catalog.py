"""Apple 공개 카탈로그를 이용한 출처 보존·중복 방지 보조 수집."""

import hashlib
import json
import re
import threading
import time
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .settings import ROOT, read_json, write_json
from .llm import ServiceError

_lock = threading.RLock()
_last = 0.0


def key(text):
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKD", text).casefold())


class AppleCatalog:
    def get(self, endpoint, **params):
        global _last
        url = "https://itunes.apple.com/" + endpoint + "?" + urlencode({"country": "US", **params})
        path = ROOT / "data/music_catalog_cache" / (hashlib.sha256(url.encode()).hexdigest() + ".json")
        with _lock:
            if path.exists():
                return read_json(path)["results"]
            if getattr(self, "cache_only", False):
                raise ServiceError("저장된 공식 카탈로그 응답이 없습니다.")
            time.sleep(max(0, 3.1 - (time.monotonic() - _last)))
            _last = time.monotonic()
        try:
            with urlopen(Request(url, headers={"User-Agent": "MusicNotes/1.0"}), timeout=20) as response:
                data = json.load(response)
            if not isinstance(data.get("results"), list):
                raise ValueError("invalid results")
            with _lock:
                write_json(path, data)
            return data["results"]
        except (OSError, ValueError) as error:
            raise ServiceError("Apple Music 곡 목록을 지금 조회할 수 없습니다.") from error

    def artist(self, artist):
        names = [artist["name"], re.sub(r"\s*\([^)]*\)", "", artist["name"]), *artist.get("aliases", [])]
        for name in dict.fromkeys(names):
            hits = self.get("search", term=name, entity="musicArtist", limit=50)
            exact = [h for h in hits if key(h.get("artistName", "")) in {key(n) for n in names}]
            soul = [h for h in exact if h.get("primaryGenreName") in {"R&B/Soul", "Soul", "Neo-Soul"}]
            choices = soul or exact
            if len(choices) == 1:
                return choices[0]
        raise ServiceError("Apple Music에서 동일 아티스트의 신원을 확정하지 못했습니다.")


def normalize_track(track, artist, album=None):
    album = album or {}
    from .covers import artwork_url
    cover = artwork_url(album.get("artworkUrl100") or track.get("artworkUrl100"))
    ref = {"id": artist["id"], "name": artist["name"]}
    return {"song_id": f"apple:{int(track['trackId'])}", "genius_id": None,
            "apple_track_id": int(track["trackId"]), "external_artist_id": track["artistId"],
            "title": track["trackName"], "full_title": track["trackName"] + " — " + artist["name"],
            "primary_artists": [ref], "featured_artists": [], "writers": [], "producers": [],
            "album": {"id": f"apple:{track['collectionId']}", "name": track.get("collectionName"),
                      "cover_art_url": cover, "url": album.get("collectionViewUrl") or track.get("collectionViewUrl"),
                      "release_date": (album.get("releaseDate") or "")[:10] or None,
                      "artwork_verified": bool(album.get("wrapperType") == "collection" and album.get("collectionId") == track.get("collectionId") and cover)},
            "release_date": (track.get("releaseDate") or "")[:10] or None, "release_date_components": None,
            "description": "", "image_url": cover, "media": [], "source_type": "apple_music",
            "source_url": track["trackViewUrl"], "collected_at": datetime.now(timezone.utc).isoformat(),
            "target_artist_roles": [{**ref, "role": "primary"}]}


def import_apple_page(artist_id, client=None):
    from .catalog import artists, artist_songs, merge_catalog, save_artist, CATALOG_LOCK
    client = client or AppleCatalog()
    artist = next(a for a in artists() if a["id"] == int(artist_id))
    # Fetch album lists once, then persist an album cursor. No network on revisiting pages.
    state_path = ROOT / "data/music_catalog_state" / f"{artist_id}.json"
    state = read_json(state_path) if state_path.exists() else None
    if state is None:
        match = client.artist(artist)
        items = client.get("lookup", id=match["artistId"], entity="album", limit=200)
        albums = [a for a in items if a.get("wrapperType") == "collection" and a.get("artistId") == match["artistId"]]
        if not albums:
            raise ServiceError("이 아티스트의 Apple Music 앨범 목록이 없습니다.")
        state = {"artist_id": match["artistId"], "albums": albums, "album_cursor": 0, "pending": []}
    # The lock prevents repeated clicks from committing the same cursor twice.
    with CATALOG_LOCK:
        if state_path.exists():
            state = read_json(state_path)
        current_path = ROOT / "data/processed/songs.json"
        current = read_json(current_path) if current_path.exists() else []
        existing = {key(s["title"]) for s in artist_songs(current, artist_id, "primary")}
        ids = {s["song_id"] for s in current}
        incoming = []
        while len(incoming) < 50:
            if not state["pending"]:
                if state["album_cursor"] >= len(state["albums"]):
                    break
                album = state["albums"][state["album_cursor"]]
                tracks = client.get("lookup", id=album["collectionId"], entity="song", limit=200)
                state["pending"] = [normalize_track(t, artist, album) for t in tracks
                                    if t.get("kind") == "song" and t.get("artistId") == state["artist_id"]
                                    and t.get("collectionId") == album["collectionId"] and t.get("trackViewUrl")]
                state["album_cursor"] += 1
            while state["pending"] and len(incoming) < 50:
                song = state["pending"].pop(0)
                # 이전 수집 대기열에도 공식 앨범에서 가져온 고해상도 커버를 적용합니다.
                from .covers import artwork_url
                official = next((a for a in state["albums"] if f"apple:{a['collectionId']}" == song["album"].get("id")), {})
                cover = artwork_url(official.get("artworkUrl100"))
                if cover and song.get("external_artist_id") == state["artist_id"]:
                    song["album"].update(cover_art_url=cover, artwork_verified=True)
                title = key(song["title"])
                if title not in existing and song["song_id"] not in ids:
                    incoming.append(song)
                    existing.add(title)
                    ids.add(song["song_id"])
        from concurrent.futures import ThreadPoolExecutor
        from .covers import cache_artwork
        urls = {s["album"]["cover_art_url"] for s in incoming if s["album"].get("artwork_verified")}
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(cache_artwork, urls))
        report = merge_catalog(incoming)
        write_json(state_path, state)
        complete = state["album_cursor"] >= len(state["albums"]) and not state["pending"]
        latest = next(a for a in artists() if a["id"] == int(artist_id))
        save_artist({**latest, "apple_artist_id": state["artist_id"], "apple_complete": complete})
        return {**report, "imported": incoming, "complete": complete, "provider": "Apple Music / iTunes"}


def import_with_fallback(artist_id, settings, restart=False, genius_import=None, apple_import=None):
    from .catalog import import_artist_page, artists
    from .genius import GeniusError
    genius_import = genius_import or import_artist_page
    apple_import = apple_import or import_apple_page
    artist = next(a for a in artists() if a["id"] == int(artist_id))
    # Low coverage and completed Genius catalogues can immediately use the other provider.
    from .catalog import artist_songs
    path = ROOT / "data/processed/songs.json"
    low_coverage = len(artist_songs(read_json(path) if path.exists() else [], artist_id)) < 10
    apple_result = None
    apple_error = None
    tried_apple = False
    if not artist.get("apple_complete") and (low_coverage or artist.get("complete") or artist.get("apple_artist_id")):
        tried_apple = True
        try:
            result = apple_import(artist_id)
            apple_result = result
            if result["added"]:
                result["complete"] = result["complete"] and artist.get("complete", False)
                return result
        except ServiceError as error:
            apple_error = error
    try:
        result = genius_import(artist_id, {**settings, "max_retries": 0, "request_timeout_seconds": 8}, restart=restart)
        if result["added"]:
            return {**result, "complete": result["complete"] and artist.get("apple_complete", False), "provider": "Genius"}
    except (GeniusError, ServiceError):
        result = None
    try:
        if tried_apple and apple_error:
            raise apple_error
        apple = apple_result if tried_apple else apple_import(artist_id)
        if result:
            apple["imported"] = result["imported"] + apple["imported"]
        apple["complete"] = apple["complete"] and bool(result and result["complete"] or artist.get("complete"))
        return apple
    except ServiceError:
        if result is not None:
            return {**result, "complete": False, "provider": "Genius"}
        raise
