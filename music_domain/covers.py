"""공식 음원 카탈로그에서 수록 관계까지 확인한 앨범 커버만 표시."""

import base64
from functools import lru_cache
import hashlib
from io import BytesIO
import re
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .settings import ROOT, read_json, write_json


def artwork_url(value):
    if not isinstance(value, str):
        return ""
    parsed = urlparse(value)
    if parsed.scheme != "https" or not re.fullmatch(r"is\d+(?:-ssl)?\.mzstatic\.com", parsed.hostname or ""):
        return ""
    return re.sub(r"/\d+x\d+bb\.(jpg|png)$", r"/600x600bb.\1", value)


def image_path(url):
    return ROOT / "data/album_cover_cache" / (hashlib.sha256(url.encode()).hexdigest() + ".jpg")


def cache_artwork(url):
    """검증된 CDN 사진을 로컬 JPEG로 저장. 불완전한 다운로드는 사용하지 않음."""
    from PIL import Image
    url = artwork_url(url)
    if not url:
        return False
    path = image_path(url)
    if path.exists():
        return True
    try:
        with urlopen(Request(url, headers={"User-Agent": "MusicNotes/1.0"}), timeout=15) as response:
            raw = response.read(8_000_001)
        if len(raw) > 8_000_000:
            return False
        image = Image.open(BytesIO(raw))
        image.load()
        if min(image.size) < 200:
            return False
        image = image.convert("RGB")
        image.thumbnail((600, 600))
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        image.save(temp, format="JPEG", quality=90)
        temp.replace(path)
        return True
    except (OSError, ValueError):
        return False


@lru_cache(maxsize=4)
def _manifest(path, stamp):
    try:
        return read_json(path).get("songs", {})
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=256)
def _data_url(path, stamp):
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def verified_cover(song):
    album = song.get("album") or {}
    path = ROOT / "data/processed/song_album_covers.json"
    info = {}
    try:
        stat = path.stat()
        record = _manifest(path, (stat.st_mtime_ns, stat.st_size)).get(song.get("song_id"), {})
        if (record.get("original_album_id") == album.get("id")
                and record.get("original_album_name") == album.get("name")
                and record.get("artist_ids") == sorted(a["id"] for a in song.get("primary_artists", []))):
            info = record
    except OSError:
        pass
    if not info.get("verified"):
        # 신규 Apple 수집은 앨범 ID와 소속 트랙 ID를 대조할 때 검증 정보를 부여합니다.
        if song.get("source_type") == "apple_music" and album.get("artwork_verified"):
            info = {"verified": True, "url": album.get("cover_art_url")}
        else:
            return ""
    url = artwork_url(info.get("url"))
    if not url:
        return ""
    cached = image_path(url)
    try:
        stat = cached.stat()
        return _data_url(cached, (stat.st_mtime_ns, stat.st_size))
    except OSError:
        # 내려받지 못한 외부 URL을 그대로 표시해 깨진 이미지가 나오지 않게 합니다.
        return ""
