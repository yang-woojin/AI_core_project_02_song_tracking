"""곡별 외부 검색과 Genius에 연결된 YouTube 영상. 외부 자료 존재를 추측하지 않습니다."""

import html
import re
from functools import lru_cache
from urllib.parse import urlencode, urlparse, parse_qs

from .settings import ROOT, read_json


def youtube_url(value):
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    if parsed.scheme != "https" or parsed.username or parsed.password:
        return None
    host = (parsed.hostname or "").lower()
    video = None
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if parsed.path == "/watch":
            video = parse_qs(parsed.query).get("v", [None])[0]
        elif parsed.path.startswith(("/shorts/", "/embed/")):
            video = parsed.path.split("/")[2]
    elif host == "youtu.be":
        video = parsed.path.strip("/")
    if video and re.fullmatch(r"[A-Za-z0-9_-]{11}", video):
        return "https://www.youtube.com/watch?" + urlencode({"v": video})
    return None


def video_kind(title):
    if re.search(r"\blive\b|\bunplugged\b|\bconcert\b|라이브|공연", title, re.I):
        return "라이브"
    if re.search(r"\baudio\b|\bvisuali[sz]er\b|\blyric(?:s)?\b|음원", title, re.I):
        return "음원"
    if re.search(r"\bofficial\s+(?:music\s+)?video\b|\bmusic video\b|뮤직비디오", title, re.I):
        return "뮤직비디오"
    return "영상 · 유형 미확인"


@lru_cache(maxsize=8)
def _media_snapshot(path, modified):
    try:
        return read_json(path)
    except (OSError, ValueError):
        return {}


def _song_snapshot(filename, song_id):
    path = ROOT / "data/processed" / filename
    try:
        stat = path.stat()
    except OSError:
        return {}
    return _media_snapshot(str(path), (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)).get(song_id, {})


def song_external_links(song):
    chord = _song_snapshot("song_chord_links.json", song["song_id"])
    chord_url = urlparse(chord.get("url") or "")
    chord_valid = (chord.get("available") is True and chord_url.scheme == "https" and chord_url.hostname == "chordu.com"
                   and not chord_url.username and not chord_url.password and not chord_url.query
                   and bool(re.fullmatch(r"/chords-tabs-[a-z0-9-]+-id_[A-Za-z0-9_-]{11}", chord_url.path)))
    theory = _song_snapshot("song_theorytab_links.json", song["song_id"])
    parsed = urlparse(theory.get("url") or "")
    valid = (theory.get("available") is True and parsed.scheme == "https" and parsed.hostname == "www.hooktheory.com"
             and not parsed.username and not parsed.password and bool(re.fullmatch(r"/theorytab/view/[^/]+/[^/]+", parsed.path)) and not parsed.query)
    links = [{"label": "코드 진행 · TheoryTab" if valid else "코드 진행 · 미확인", "icon": "♫",
              "url": theory["url"] if valid else None, "disabled": not valid,
              "help": (theory.get("title", song["title"]) + " · Hooktheory 곡 분석 보기로 바로 이동합니다. 라이브 항목은 원곡 분석일 수 있습니다.")
              if valid else "Hooktheory에 공개된 이 곡의 분석 보기 페이지를 확인하지 못했습니다."}]
    if chord_valid:
        links[0] = {"label": "코드 진행 · ChordU", "icon": "♫", "url": chord["url"], "disabled": False,
                    "help": chord.get("title", song["title"]) + " · 기본 코드 조회 무료. 자동 분석이며 PDF·MIDI 등 일부 기능은 유료입니다. 연결된 음원/공연에 따라 코드가 다를 수 있습니다."}
    elif not valid:
        links[0]["help"] = "ChordU와 TheoryTab에서 이 곡의 코드 페이지를 확인하지 못했습니다."
    saved = _song_snapshot("song_video_versions.json", song["song_id"])
    for key, label in [("audio", "음원"), ("live", "라이브")]:
        item = saved.get(key) or {}
        url = youtube_url(item.get("url")) if item.get("available") is True else None
        links.append({"label": label, "icon": "▶", "url": url,
                      "help": (item.get("title", "") + " · YouTube 영상 바로 열기. 버전은 제목·채널 기준이며 재생 제한이 있을 수 있습니다.")
                      if url else f"이 곡의 {label} 영상을 확인하지 못했습니다.", "disabled": not bool(url)})
    return links


def song_links_html(song):
    esc = lambda value: html.escape(value, quote=True)
    anchors = []
    for link in song_external_links(song):
        if link.get("disabled") or not link.get("url"):
            continue
        attrs = f'href="{esc(link["url"])}" target="_blank" rel="noopener noreferrer"'
        style = 'display:inline-flex;align-items:center;gap:7px;padding:8px 12px;border:1px solid #a98a60;border-radius:9px;color:#f7e4c8;background:#26231f;text-decoration:none;font-size:0.85rem;'
        anchors.append(f'<a {attrs} title="{esc(link["help"])}" style="{style}"><span aria-hidden="true">{link["icon"]}</span>{esc(link["label"])}</a>')
    if not anchors:
        return ""
    return '<div style="display:flex;flex-wrap:wrap;gap:8px;margin:10px 0;">' + ''.join(anchors) + '</div>'
