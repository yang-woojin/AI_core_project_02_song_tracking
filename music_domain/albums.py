"""곡 발매일과 구분한 수록 앨범·앨범 발매일의 로컬 조회."""

from datetime import date
from functools import lru_cache
import re

from .settings import ROOT, read_json


def release_date(value, components=None):
    if isinstance(value, str) and re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value):
        parts = [int(p) for p in value.split("-")]
        try:
            date(parts[0], parts[1] if len(parts) > 1 else 1, parts[2] if len(parts) > 2 else 1)
            return value
        except ValueError:
            pass
    parts = components or {}
    if type(parts.get("year")) is int:
        value = str(parts["year"])
        if type(parts.get("month")) is int:
            value += f"-{parts['month']:02d}"
            if type(parts.get("day")) is int:
                value += f"-{parts['day']:02d}"
        return release_date(value) if re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value) else None
    return None


@lru_cache(maxsize=2)
def _snapshot(path, signature):
    try:
        return read_json(path).get("songs", {})
    except (OSError, ValueError):
        return {}


def album_info(song):
    original = song.get("album") or {}
    info = {"name": original.get("name"), "release_date": release_date(original.get("release_date"), original.get("release_date_components")),
            "source_url": original.get("url") or "", "source": "Apple Music / iTunes" if song.get("source_type") == "apple_music" else "Genius"}
    path = ROOT / "data/processed/song_albums.json"
    try:
        stat = path.stat()
        saved = _snapshot(str(path), (stat.st_mtime_ns, stat.st_size)).get(song.get("song_id", ""), {})
        if saved and saved.get("original_album_id") == original.get("id") and saved.get("original_album_name") == original.get("name"):
            info.update(saved)
    except OSError:
        pass
    # 곡 자체의 release_date는 앨범 날짜의 대체 값으로 사용하지 않습니다.
    return info
