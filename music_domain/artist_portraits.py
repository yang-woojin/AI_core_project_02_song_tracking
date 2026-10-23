"""아티스트 ID에 연결된 대표 사진을 안정적으로 표시합니다."""

import base64
from functools import lru_cache
import hashlib
from urllib.parse import urlparse

from .settings import ROOT, read_json


def portrait_url(value):
    if not isinstance(value, str):
        return ""
    parsed = urlparse(value)
    if parsed.scheme != "https" or parsed.username or parsed.password:
        return ""
    if parsed.hostname in {"images.genius.com", "filepicker-images.genius.com", "upload.wikimedia.org", "thumb.wikimedia.org"}:
        return value
    if parsed.hostname == "s3.amazonaws.com" and parsed.path.startswith("/rapgenius/"):
        return value
    return ""


def portrait_path(artist_id, url):
    return ROOT / "data/artist_portraits" / f"{int(artist_id)}-{hashlib.sha256(url.encode()).hexdigest()}.jpg"


@lru_cache(maxsize=4)
def _manifest(path, stamp):
    try:
        return read_json(path).get("artists", {})
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=32)
def _image(path, stamp):
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def artist_portrait(entry):
    original = entry.get("representative_image_url") or entry.get("image_url") or ""
    path = ROOT / "data/processed/artist_portraits.json"
    try:
        stat = path.stat()
        saved = _manifest(path, (stat.st_mtime_ns, stat.st_size)).get(str(entry.get("id")), {})
        if saved.get("artist_id") == entry.get("id") and saved.get("original_image_url") == original:
            url = portrait_url(saved.get("image_url"))
            if url:
                local = portrait_path(entry["id"], url)
                info = local.stat()
                return _image(local, (info.st_mtime_ns, info.st_size))
    except OSError:
        pass
    return portrait_url(original)
