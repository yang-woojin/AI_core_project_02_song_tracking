"""HOT 100 전체 항목 조회와 출처를 구분한 Genius 상세 정보 연결."""

import hashlib
import time
from contextlib import closing

from .charts import connect, path_for, title_key, history_statistics, song_chart_data
from .domain import normalize_song
from .genius import GeniusClient, GeniusError
from .settings import ROOT, songs, read_json, write_json


def chart_dates(settings):
    with closing(connect(path_for(settings))) as db:
        return [r[0] for r in db.execute("SELECT date FROM charts ORDER BY date DESC")]


def weekly_entries(settings, stamp):
    with closing(connect(path_for(settings))) as db:
        return [dict(r) for r in db.execute("SELECT * FROM entries WHERE chart_date=? ORDER BY rank", (stamp,))]


def entry_history(settings, entry, start=None, end_exclusive=None):
    with closing(connect(path_for(settings))) as db:
        rows = [dict(r) for r in db.execute(
            """SELECT * FROM entries WHERE title=? AND artist=?
               AND (? IS NULL OR chart_date>=?) AND (? IS NULL OR chart_date<?) ORDER BY chart_date""",
            (entry["title"], entry["artist"], start, start, end_exclusive, end_exclusive))]
    return {"history": rows, "stats": history_statistics(rows)}


def release_period_data(song, settings, weeks):
    """선택 구간의 주간 기록만 집계해 기간 밖 순위가 섞이지 않게 합니다."""
    if weeks not in (12, 6, 3, 1):
        raise ValueError("지원하지 않는 차트 기간입니다.")
    result = song_chart_data(song, {**settings, "chart_release_window_weeks": weeks})
    span = result.get("release_window")
    result["period"] = {"weeks": weeks, **(span or {})}
    if span:
        result["history"] = [r for r in result["history"] if span["start"] <= r["chart_date"] < span["end_exclusive"]]
    else:
        result["history"] = []
    result["stats"] = history_statistics(result["history"])
    return result


def metadata_matches(entry, song):
    # 제목의 버전 표기는 보존하고 아티스트는 단어 경계까지 확인합니다.
    return (title_key(entry["title"]) == title_key(song["title"])
            and any(" " + title_key(a["name"]) + " " in " " + title_key(entry["artist"]) + " "
                    for a in song["primary_artists"]))


def entry_metadata(entry, settings, client=None, catalog=None):
    catalog = songs() if catalog is None else catalog
    local = [s for s in catalog if metadata_matches(entry, s)]
    if len(local) == 1:
        return {"status": "matched", "song": local[0]}
    key = hashlib.sha256((entry["title"] + "\n" + entry["artist"]).encode()).hexdigest()
    cache = ROOT / "data/charts/metadata" / (key + ".json")
    if client is None and cache.exists():
        stored = read_json(cache)
        if stored.get("status") == "matched" or time.time() - stored.get("checked_at", 0) < 86400:
            return stored
    try:
        client = client or GeniusClient(settings, ROOT / "data/raw/api")
        hits = client.get("search", q=f"{entry['title']} {entry['artist']}").get("hits", [])
        candidates = {}
        for hit in hits:
            raw = hit.get("result", {})
            if not raw.get("primary_artist") or not raw.get("title") or raw.get("id") is None:
                continue
            candidate = normalize_song(raw)
            if metadata_matches(entry, candidate):
                candidates[candidate["song_id"]] = candidate
        result = {"status": "ambiguous" if len(candidates) > 1 else "unmatched", "song": None}
        if len(candidates) == 1:
            candidate = next(iter(candidates.values()))
            detail = normalize_song(client.get(f"songs/{candidate['genius_id']}", text_format="plain")["song"])
            if metadata_matches(entry, detail):
                result = {"status": "matched", "song": detail}
        result["checked_at"] = time.time()
        write_json(cache, result)
        return result
    except (GeniusError, ValueError, KeyError, TypeError, OSError):
        # 네트워크 실패는 미매칭으로 캐시하지 않아 다음 요청에서 재시도합니다.
        return {"status": "unavailable", "song": None}
