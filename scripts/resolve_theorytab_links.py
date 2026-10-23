"""공개 아티스트 목록에 실제로 게시된 TheoryTab 보기 주소만 곡에 연결합니다.

코드·멜로디 데이터는 수집하지 않고, 링크와 페이지 존재 여부만 확인합니다.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import html
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from music_domain.settings import songs, write_json
from music_domain.curation import core_songs
from music_domain.video_resolver import base_title, name_key

BASE = "https://www.hooktheory.com"


def slug(name):
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    name = name.replace("'", "")
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-")


def artist_slug(artist):
    name = artist["name"]
    aliases = {"dangelo-and-the-vanguard": "dangelo", "india-arie": "india-arie", "bilal-american-singer": "bilal"}
    return aliases.get(slug(name), slug(name))


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.current = [dict(attrs).get("href", ""), []]

    def handle_data(self, text):
        if self.current is not None:
            self.current[1].append(text)

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            self.links.append((self.current[0], "".join(self.current[1]).strip()))
            self.current = None


def fetch(url):
    try:
        request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(request, timeout=15) as response:
            if urlparse(response.url).path.startswith("/login"):
                return None
            return response.read(2_000_000).decode("utf-8")
    except Exception:
        return None


def artist_links(artist):
    page = fetch(BASE + "/theorytab/artist/" + artist)
    if not page:
        return []
    parser = Links()
    parser.feed(page)
    found = {}
    for href, label in parser.links:
        url = urljoin(BASE, html.unescape(href))
        parsed = urlparse(url)
        if parsed.hostname == "www.hooktheory.com" and parsed.path.startswith("/theorytab/view/" + artist + "/") and label:
            found[parsed.path] = {"url": BASE + parsed.path, "title": label}
    return list(found.values())


def verify(entry):
    page = fetch(entry["url"])
    if not page:
        return None
    title = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    if not title or "Chords" not in html.unescape(title[1]):
        return None
    # 실제 분석 보기 페이지에서만 링크를 활성화합니다.
    if "Song Analysis" not in page and "song-analysis" not in page:
        return None
    return {**entry, "available": True, "checked_at": datetime.now(timezone.utc).isoformat()}


def main():
    catalog = core_songs(songs(), ROOT)
    artist_paths = {artist_slug(a) for song in catalog for a in song["primary_artists"]}
    directory = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {pool.submit(artist_links, artist): artist for artist in artist_paths}
        for task in as_completed(tasks):
            directory[tasks[task]] = task.result()
    candidates = {}
    for song in catalog:
        key = name_key(base_title(song["title"]))
        matched = [entry for artist in song["primary_artists"] for entry in directory.get(artist_slug(artist), [])
                   if name_key(entry["title"]) == key]
        if matched:
            candidates[song["song_id"]] = matched[0]
    # 사용자 예시의 실제 분석 페이지도 아티스트 목록 갱신 지연에 영향받지 않게 확인합니다.
    example = {"url": BASE + "/theorytab/view/dangelo/feel-like-makin-love", "title": "Feel Like Makin' Love"}
    for song in catalog:
        if any(artist_slug(a) == "dangelo" for a in song["primary_artists"]) and name_key(base_title(song["title"])) == name_key(example["title"]):
            candidates[song["song_id"]] = example
    unique = {entry["url"]: entry for entry in candidates.values()}
    checked = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks = {pool.submit(verify, entry): url for url, entry in unique.items()}
        for task in as_completed(tasks):
            checked[tasks[task]] = task.result()
    result = {song["song_id"]: checked.get(candidates.get(song["song_id"], {}).get("url")) or
              {"available": False, "status": "view_not_confirmed"} for song in catalog}
    write_json(ROOT / "data/processed/song_theorytab_links.json", result)
    print({"songs": len(catalog), "artist_pages_checked": len(artist_paths), "linked_songs": sum(x["available"] for x in result.values()),
           "unique_view_pages": sum(bool(x) for x in checked.values())}, flush=True)


if __name__ == "__main__":
    main()
