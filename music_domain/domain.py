"""곡 한 건을 하나의 도메인 항목과 검색 텍스트로 구성합니다."""

import json
from datetime import datetime, timezone
from pathlib import Path


def artist_refs(values):
    unique = {}
    for value in values or []:
        if isinstance(value, dict) and value.get("id") is not None:
            unique[int(value["id"])] = {"id": int(value["id"]), "name": value.get("name", "")}
    return list(unique.values())


def normalize_song(raw):
    if not raw.get("title") or raw.get("id") is None:
        raise ValueError("곡에는 Genius id와 title이 필요합니다.")
    primary = artist_refs(raw.get("primary_artists"))
    primary = artist_refs(primary + [raw["primary_artist"]]) if raw.get("primary_artist") else primary
    if not primary:
        raise ValueError(f"곡 {raw['id']}에 주 아티스트 정보가 없습니다.")
    description = raw.get("description") or {}
    if isinstance(description, dict):
        description = description.get("plain", "")
    else:
        description = ""  # HTML/DOM을 검증 없이 본문으로 사용하지 않음
    description = description.strip()
    if description in {"?", "N/A"}:
        description = ""
    date_parts = raw.get("release_date_components")
    album = raw.get("album") or {}
    return {
        "song_id": f"genius:{int(raw['id'])}",
        "genius_id": int(raw["id"]),
        "title": raw["title"],
        "full_title": raw.get("full_title") or raw["title"],
        "primary_artists": primary,
        "featured_artists": artist_refs(raw.get("featured_artists")),
        "writers": artist_refs(raw.get("writer_artists")),
        "producers": artist_refs(raw.get("producer_artists")),
        "album": {"id": album.get("id"), "name": album.get("name"), "cover_art_url": album.get("cover_art_url"),
                  "release_date": album.get("release_date"), "release_date_components": album.get("release_date_components"),
                  "url": album.get("url")},
        "release_date": raw.get("release_date"),
        "release_date_components": date_parts,
        "description": description,
        "image_url": raw.get("song_art_image_url"),
        "media": [{"provider": "youtube", "url": m["url"]} for m in (raw.get("media") or [])
                  if isinstance(m, dict) and m.get("provider") == "youtube" and isinstance(m.get("url"), str)],
        "source_type": "genius_metadata",
        "source_url": raw.get("url") or "",
        "collected_at": datetime.now(timezone.utc).isoformat(),
    }


def artist_role(song, artist_id):
    artist_id = int(artist_id)
    if any(a["id"] == artist_id for a in song["primary_artists"]):
        return "primary"
    if any(a["id"] == artist_id for a in song["featured_artists"]):
        return "featured"
    return None


def index_text(song):
    def names(field):
        return ", ".join(a["name"] for a in song[field]) or "등록 정보 없음"

    return "\n".join([
        f"곡명: {song['title']}",
        f"주 아티스트: {names('primary_artists')}",
        f"피처링 참여자: {names('featured_artists')}",
        f"앨범: {song['album'].get('name') or '등록 정보 없음'}",
        f"발매일: {song.get('release_date') or song.get('release_date_components') or '등록 정보 없음'}",
        f"작사·작곡 참여자: {names('writers')}",
        f"프로듀서: {names('producers')}",
        f"곡 설명: {song['description'] or '등록 정보 없음'}",
    ])


def index_record(song):
    return {
        "id": song["song_id"],
        "document": index_text(song),
        "metadata": {
            "song_id": song["song_id"], "title": song["title"],
            "source_type": song["source_type"], "source_url": song["source_url"],
            "primary_artists_json": json.dumps(song["primary_artists"], ensure_ascii=False),
            "featured_artists_json": json.dumps(song["featured_artists"], ensure_ascii=False),
        },
    }


def save_dataset(songs, directory=Path("data/processed"), minimum=100):
    from .settings import write_json
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    songs = sorted({song["song_id"]: song for song in songs}.values(), key=lambda s: s["song_id"])
    report = {
        "song_count": len(songs),
        "minimum_songs": minimum,
        "minimum_songs_met": len(songs) >= minimum,
        "songs_with_featured_artists": sum(bool(s["featured_artists"]) for s in songs),
        "songs_with_description": sum(bool(s["description"]) for s in songs),
        "songs_with_source_url": sum(bool(s["source_url"]) for s in songs),
        "songs_with_release_date": sum(bool(s["release_date"] or s["release_date_components"]) for s in songs),
        "missing_source_ids": [s["song_id"] for s in songs if not s["source_url"]],
    }
    for name, value in [("songs.json", songs), ("quality_report.json", report)]:
        write_json(directory / name, value)
    temporary = directory / "song_meta.jsonl.tmp"
    temporary.write_text(
        "".join(json.dumps(index_record(s), ensure_ascii=False) + "\n" for s in songs), encoding="utf-8"
    )
    temporary.replace(directory / "song_meta.jsonl")
    return report
