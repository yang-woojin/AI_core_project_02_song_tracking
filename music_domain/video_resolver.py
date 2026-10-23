"""공개 영상 후보에서 곡·가수와 음원/라이브 유형이 확인되는 직접 주소만 선별."""

import json
import re
import unicodedata
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .song_links import youtube_url


def name_key(text):
    return re.sub(r"[^a-z0-9가-힣]", "", unicodedata.normalize("NFKD", text).casefold())


def base_title(title):
    title = re.sub(r"\s*[\[(][^\])]*(?:\blive\b|\bconcert\b)[^\])]*[\])]", "", title, flags=re.I)
    title = re.sub(r"\s*[\[(](?:19|20)\d{2}[\])]", "", title)
    return re.sub(r"\s*[-–—]\s*live\b.*$", "", title, flags=re.I).strip()


def text_value(value):
    return value.get("simpleText") or "".join(r.get("text", "") for r in value.get("runs", []))


def fetch_json_video_candidates(query):
    url = "https://www.youtube.com/results?" + urlencode({"search_query": query, "hl": "en"})
    request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"})
    with urlopen(request, timeout=15) as response:
        page = response.read(4_000_000).decode("utf-8")
    match = re.search(r"(?:var ytInitialData = |ytInitialData\s*=\s*)(\{.*?\});", page)
    if not match:
        return []
    output = []
    def walk(value):
        if isinstance(value, dict):
            video = value.get("videoRenderer")
            if video:
                url = youtube_url("https://www.youtube.com/watch?" + urlencode({"v": video.get("videoId", "")}))
                if url:
                    output.append({"url": url, "title": text_value(video.get("title", {})),
                                   "author": text_value(video.get("ownerText", video.get("longBylineText", {}))),
                                   "description": text_value(video.get("descriptionSnippet", {})) + " " + " ".join(
                                       text_value(s.get("snippetText", {})) for s in video.get("detailedMetadataSnippets", [])),
                                   "source": "YouTube public search"})
            else:
                for nested in value.values():
                    walk(nested)
        elif isinstance(value, list):
            for nested in value:
                walk(nested)
    walk(json.loads(match[1]))
    return output


def candidate_kind(candidate):
    title = candidate.get("title", "")
    if re.search(r"\blive\b|\bunplugged\b|\bconcert\b|north sea jazz|tiny desk|라이브|공연", title, re.I):
        return "live"
    if (re.search(r"\baudio\b|\blyrics?\b|\bvisuali[sz]er\b|\b(?:official\s+)?music video\b|\bofficial video\b|음원|뮤직비디오|가사", title, re.I)
            or candidate.get("author", "").endswith(" - Topic")
            or candidate.get("topic_channel")
            or "provided to youtube by" in candidate.get("description", "").lower()):
        return "audio"
    return None


def candidate_matches(candidate, artist, title, kind):
    video_title = candidate.get("title", "")
    if re.search(r"\b(?:cover|tutorial|reaction|karaoke|sped up|slowed|8d)\b", video_title, re.I):
        return False
    def words(value):
        return re.sub(r"[^a-z0-9가-힣]+", " ", unicodedata.normalize("NFKD", value).casefold().replace("’", "").replace("'", "")).strip()
    normalized, expected = words(video_title), words(title)
    pattern = r"(?<![a-z0-9가-힣])" + r"\s*".join(re.escape(w) for w in expected.split()) + r"(?![a-z0-9가-힣])"
    matched = re.search(pattern, normalized)
    if not matched:
        return False
    if name_key(artist) not in name_key(video_title + " " + candidate.get("author", "")):
        return False
    # 'Angel'을 'Angeles'에, 'Gods'를 'More Gods'에 잘못 연결하지 않습니다.
    prefix = normalized[:matched.start()].replace(words(artist), "")
    prefix = re.sub(r"\b(?:feat|ft|featuring)\b.*", "", prefix)
    prefix = re.sub(r"\b(?:live|official|audio|performs?|performing|presents?|hd|\d+)\b", "", prefix)
    if prefix.strip():
        return False
    # 원곡에 없는 리믹스·데모·인스트루멘털 버전을 임의로 연결하지 않습니다.
    for variant in ["remix", "demo", "instrumental", "acoustic"]:
        if re.search(r"\b" + variant + r"\b", video_title, re.I) and not re.search(r"\b" + variant + r"\b", title, re.I):
            return False
    return candidate_kind(candidate) == kind


def confirm_video(candidate):
    endpoint = "https://www.youtube.com/oembed?" + urlencode({"url": candidate["url"], "format": "json"})
    try:
        with urlopen(Request(endpoint, headers={"User-Agent": "MusicNotes/1.0"}), timeout=8) as response:
            data = json.load(response)
        return {**candidate, "topic_channel": bool(candidate.get("topic_channel") or candidate.get("author", "").endswith(" - Topic")),
                "title": data["title"], "author": data.get("author_name", ""), "available": True}
    except Exception:
        return None
