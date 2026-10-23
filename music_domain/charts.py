"""버전 고정 HOT 100 아카이브와 정확한 SQLite 조회. 순위 계산에 LLM을 쓰지 않습니다."""

import hashlib
import calendar
import json
import re
import sqlite3
import time
import unicodedata
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .domain import index_text
from .llm import ServiceError
from .settings import ROOT, read_json, songs, write_json

REPOSITORY = "https://github.com/mhollingshead/billboard-hot-100"
RAW = "https://raw.githubusercontent.com/mhollingshead/billboard-hot-100"
VERSION_WORDS = re.compile(r"\b(live|remix|instrumental|acapella|demo|rework|edit|version|mix)\b", re.I)


def title_key(text):
    text = unicodedata.normalize("NFKD", text).casefold().replace("&", " and ")
    text = re.sub(r"['’‘`´]", "", text)
    return " ".join(re.sub(r"[^\w]+", " ", text).split())


def path_for(settings):
    return ROOT / settings.get("chart_database", "data/charts/hot100.sqlite")


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    return db


def request_bytes(url, limit=80_000_000):
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={"User-Agent": "MusicKnowledgeProject/0.3"}), timeout=45) as response:
                value = response.read(limit + 1)
            if len(value) > limit:
                raise ServiceError("차트 데이터가 허용된 파일 크기를 넘었습니다.")
            return value
        except HTTPError as error:
            if error.code != 429 and error.code < 500:
                raise ServiceError(f"차트 아카이브에 접근하지 못했습니다(HTTP {error.code}).") from None
            retry = error.headers.get("Retry-After", "") if error.headers else ""
            wait = min(int(retry), 60) if retry.isdigit() else 2 ** attempt
        except (URLError, TimeoutError, OSError):
            wait = 2 ** attempt
        if attempt < 2:
            time.sleep(wait)
    raise ServiceError("차트 아카이브 호출에 실패했습니다. 잠시 후 다시 시도하세요.")


def download_archive(refresh=False):
    directory = ROOT / "data/charts/raw"
    directory.mkdir(parents=True, exist_ok=True)
    snapshot_path = directory / "snapshot.json"
    if not refresh and snapshot_path.exists() and all((directory / name).exists() for name in ["all.json", "valid_dates.json"]):
        return directory, read_json(snapshot_path)
    commit = json.loads(request_bytes("https://api.github.com/repos/mhollingshead/billboard-hot-100/commits/main", 1000000))["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ServiceError("차트 아카이브 버전을 확인하지 못했습니다.")
    # 원자적으로 교체하되, 최종 manifest가 같은 버전을 가리킬 때만 캐시 완료로 취급합니다.
    values = {name: request_bytes(f"{RAW}/{commit}/{name}") for name in ["all.json", "valid_dates.json"]}
    # 두 파일 교체 사이에 중단되면 다음 실행에서 혼합 버전을 캐시로 사용하지 않습니다.
    snapshot_path.unlink(missing_ok=True)
    for name, value in values.items():
        temp = directory / (name + ".tmp")
        temp.write_bytes(value)
        temp.replace(directory / name)
    snapshot = {"commit": commit, "repository": REPOSITORY,
                "license_status": "Repository does not specify a license; redistribution review pending."}
    write_json(snapshot_path, snapshot)
    return directory, snapshot


def build_matches(db, catalog, aliases=None):
    pairs = list(db.execute("SELECT DISTINCT title,artist,title_key,artist_key FROM entries"))
    by_title = {}
    for row in pairs:
        by_title.setdefault(row["title_key"], []).append(dict(row))
    overrides = {a["song_id"]: a for a in (aliases or [])}
    report = []
    for song in catalog:
        override = overrides.get(song["song_id"])
        if override:
            if not override.get("reason"):
                raise ServiceError("수동 차트 매칭에는 확인 근거(reason)가 필요합니다.")
            options = [p for p in pairs if p["title"] == override["title"] and p["artist"] == override["artist"]]
            method = "manual"
            if len(options) != 1:
                raise ServiceError("수동 매칭 대상이 아카이브에 없거나 모호합니다.")
        else:
            options = [p for p in by_title.get(title_key(song["title"]), [])
                       if any((" " + title_key(a["name"]) + " ") in (" " + p["artist_key"] + " ") for a in song["primary_artists"])]
            method = "exact_title_and_artist"
        # 동일 정규화 제목/아티스트가 여러 표기라면 임의 합치지 않고 검토 대상으로 둡니다.
        status = "matched" if len(options) == 1 else "ambiguous" if options else "version_unmatched" if VERSION_WORDS.search(song["title"]) else "unmatched"
        chosen = options[0] if status == "matched" else {}
        db.execute("INSERT INTO matches VALUES(?,?,?,?,?,?)",
                   (song["song_id"], status, chosen.get("title"), chosen.get("artist"), method, json.dumps(options, ensure_ascii=False)))
        report.append({"song_id": song["song_id"], "title": song["title"], "status": status,
                       "chart_title": chosen.get("title"), "chart_artist": chosen.get("artist"), "method": method,
                       "candidates": options if status == "ambiguous" else []})
    return report


def import_archive(settings, archive_path, dates_path, snapshot, catalog=None, aliases=None):
    catalog = songs() if catalog is None else catalog
    weeks = read_json(archive_path)
    expected = {date.fromisoformat(d).isoformat() for d in read_json(dates_path)}
    today = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
    expected = {d for d in expected if d <= today}
    target = path_for(settings)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".building.sqlite")
    rows = 0
    seen = set()
    incomplete = []
    with closing(connect(temp)) as db:
        db.executescript("""
        DROP TABLE IF EXISTS charts; DROP TABLE IF EXISTS entries; DROP TABLE IF EXISTS meta; DROP TABLE IF EXISTS matches;
        CREATE TABLE charts(date TEXT PRIMARY KEY,row_count INTEGER,source_url TEXT);
        CREATE TABLE entries(chart_date TEXT,rank INTEGER,title TEXT,artist TEXT,title_key TEXT,artist_key TEXT,
          last_week INTEGER,reported_peak INTEGER,reported_weeks INTEGER,PRIMARY KEY(chart_date,rank));
        CREATE TABLE matches(song_id TEXT PRIMARY KEY,status TEXT,title TEXT,artist TEXT,method TEXT,candidates TEXT);
        CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);
        """)
        for week in weeks:
            stamp = date.fromisoformat(week["date"]).isoformat()
            if stamp > today:
                continue
            if stamp in seen:
                raise ServiceError("아카이브에 중복 차트 날짜가 있습니다.")
            seen.add(stamp)
            entries = week["data"]
            ranks = [r["this_week"] for r in entries]
            if not entries or len(entries) > 100 or len(set(ranks)) != len(ranks) or any(type(r) is not int or not 1 <= r <= 100 for r in ranks):
                raise ServiceError("주간 차트 순위가 유효하지 않습니다.")
            if len(entries) != 100:
                incomplete.append(stamp)
            url = f"{RAW}/{snapshot['commit']}/date/{stamp}.json"
            db.execute("INSERT INTO charts VALUES(?,?,?)", (stamp, len(entries), url))
            values = []
            for r in entries:
                if not isinstance(r["song"], str) or not r["song"].strip() or not isinstance(r["artist"], str) or not r["artist"].strip():
                    raise ServiceError("차트 곡명 또는 아티스트가 누락되었습니다.")
                values.append((stamp, r["this_week"], r["song"], r["artist"], title_key(r["song"]), title_key(r["artist"]),
                               r.get("last_week"), r.get("peak_position"), r.get("weeks_on_chart")))
            db.executemany("INSERT INTO entries VALUES(?,?,?,?,?,?,?,?,?)", values)
            rows += len(values)
        if not seen or seen != expected:
            raise ServiceError("실제 차트 날짜와 valid_dates 목록이 일치하지 않습니다. 기존 DB는 유지됩니다.")
        db.executescript("CREATE INDEX entry_lookup ON entries(title,artist,chart_date); CREATE INDEX date_rank_lookup ON entries(chart_date,rank);")
        matches = build_matches(db, catalog, aliases)
        summary = {**snapshot, "chart_weeks": len(seen), "entry_count": rows,
                   "first_date": min(seen), "last_date": max(seen), "incomplete_dates": incomplete,
                   "missing_expected_dates": sorted(expected - seen),
                   "sha256": hashlib.sha256(Path(archive_path).read_bytes()).hexdigest(),
                   "imported_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(),
                   "matched_songs": sum(r["status"] == "matched" for r in matches), "catalog_count": len(catalog)}
        db.execute("INSERT INTO meta VALUES('summary',?)", (json.dumps(summary, ensure_ascii=False),))
        db.commit()
    temp.replace(target)
    write_json(target.parent / "matches.json", matches)
    write_json(target.parent / "import-report.json", summary)
    return summary


def sync(settings, refresh=False):
    directory, snapshot = download_archive(refresh)
    alias_path = ROOT / "chart_aliases.json"
    aliases = read_json(alias_path).get("matches", []) if alias_path.exists() else []
    return import_archive(settings, directory / "all.json", directory / "valid_dates.json", snapshot, aliases=aliases)


def chart_status(settings):
    path = path_for(settings)
    if not path.exists():
        return None
    with closing(connect(path)) as db:
        row = db.execute("SELECT value FROM meta WHERE key='summary'").fetchone()
        return json.loads(row["value"]) if row else None


def refresh_catalog_matches(settings):
    """새 곡만 늘었을 때 원본을 다시 받지 않고 매칭과 보고서를 갱신합니다."""
    from .catalog import CATALOG_LOCK
    with CATALOG_LOCK:
        summary = chart_status(settings)
        if summary is None:
            return None
        catalog = songs()
        alias_path = ROOT / "chart_aliases.json"
        aliases = read_json(alias_path).get("matches", []) if alias_path.exists() else []
        with closing(connect(path_for(settings))) as db:
            with db:
                db.execute("DELETE FROM matches")
                matches = build_matches(db, catalog, aliases)
                summary.update(catalog_count=len(catalog), matched_songs=sum(m["status"] == "matched" for m in matches))
                db.execute("UPDATE meta SET value=? WHERE key='summary'", (json.dumps(summary, ensure_ascii=False),))
        write_json(path_for(settings).parent / "matches.json", matches)
        write_json(path_for(settings).parent / "import-report.json", summary)
        return summary


def release_date(song):
    value = song.get("release_date")
    try:
        return date.fromisoformat(value) if value else None
    except (ValueError, TypeError):
        return None


def history_statistics(history):
    if not history:
        return None
    peak = min(r["rank"] for r in history)
    peak_dates = [r["chart_date"] for r in history if r["rank"] == peak]
    longest = current = 1
    run = 0
    for i, row in enumerate(history):
        if i:
            consecutive = (date.fromisoformat(row["chart_date"]) - date.fromisoformat(history[i-1]["chart_date"])).days == 7
            current = current + 1 if consecutive else 1
            if not consecutive:
                run += 1
        row["run"] = run
        longest = max(longest, current)
    return {"first_date": history[0]["chart_date"], "entry_rank": history[0]["rank"], "last_date": history[-1]["chart_date"],
            "peak": peak, "peak_dates": peak_dates, "observed_weeks": len(history), "longest_consecutive_weeks": longest,
            "runs": run + 1}


def song_chart_data(song, settings):
    summary = chart_status(settings)
    if summary is None:
        return {"available": False}
    with closing(connect(path_for(settings))) as db:
        match = db.execute("SELECT * FROM matches WHERE song_id=?", (song["song_id"],)).fetchone()
        result = {"available": True, "coverage": summary, "match": dict(match) if match else {"status": "unmatched"}, "history": []}
        if match and match["status"] == "matched":
            result["history"] = [dict(r) for r in db.execute("SELECT * FROM entries WHERE title=? AND artist=? ORDER BY chart_date", (match["title"], match["artist"]))]
        history = result["history"]
        if history:
            result["stats"] = history_statistics(history)
        released = release_date(song)
        if released:
            end = released + timedelta(weeks=settings.get("chart_release_window_weeks", 12))
            result["release_window"] = {"start": released.isoformat(), "end_exclusive": end.isoformat()}
            result["window"] = [dict(r) for r in db.execute("SELECT * FROM charts WHERE date>=? AND date<? ORDER BY date", (released.isoformat(), end.isoformat()))]
            ranks = {r["chart_date"]: r["rank"] for r in history}
            for week in result["window"]:
                week["song_rank"] = ranks.get(week["date"])
                week["top10"] = [dict(r) for r in db.execute("SELECT * FROM entries WHERE chart_date=? AND rank<=10 ORDER BY rank", (week["date"],))]
            result["entry_before_metadata_release"] = bool(history and history[0]["chart_date"] < released.isoformat())
    return result


def is_chart_question(question, history=None):
    direct = bool(re.search(r"billboard|hot[-\s]*100|핫\s*100|빌보드|차트|chart|최고\s*순위|몇\s*위|\d+\s*위|number\s*(one|1)|no\.?\s*1|\bpeak\b|top\s*10|상위\s*10", question, re.I))
    if direct:
        return True
    previous = (history or [])[-1:]
    return bool(previous and is_chart_question(previous[0].get("question", ""))
                and re.search(r"몇\s*주|how many weeks|그때|당시|발매\s*후|12\s*주", question, re.I))


def chart_source(number, title, url, text):
    return {"number": number, "id": f"hot100:{number}", "title": title, "source_url": url,
            "source_type": "billboard_archive", "text": text}


def dates_in_question(question):
    """지원하는 명시적 날짜·한영 연월을 실제 조회 범위로 변환합니다."""
    dates = []
    for pattern in [r"\b(\d{4})-(\d{2})-(\d{2})\b", r"((?:19|20)\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일"]:
        for match in re.finditer(pattern, question):
            dates.append((match.start(), date(*map(int, match.groups())).isoformat()))
    if dates:
        result = [d for _, d in sorted(dates)]
        if len(result) > 2:
            raise ValueError("too many dates")
        return result
    months = []
    for pattern in [r"\b((?:19|20)\d{2})-(\d{1,2})(?![-\d])", r"((?:19|20)\d{2})\s*년\s*(\d{1,2})\s*월"]:
        for match in re.finditer(pattern, question):
            year, month = map(int, match.groups())
            months.append((match.start(), year, month))
    names = {name.casefold(): i for i in range(1, 13) for name in [calendar.month_name[i], calendar.month_abbr[i]]}
    for match in re.finditer(r"\b(" + "|".join(names) + r")\s+((?:19|20)\d{2})\b", question, re.I):
        months.append((match.start(), int(match.group(2)), names[match.group(1).casefold()]))
    if months:
        months.sort()
        if len(months) > 2:
            raise ValueError("too many months")
        _, year, month = months[0]
        start = date(year, month, 1)
        _, year, month = months[-1]
        end = date(year, month, calendar.monthrange(year, month)[1])
        return [start.isoformat(), end.isoformat()]
    year = re.search(r"((?:19|20)\d{2})\s*년|\b(?:in|during)\s+((?:19|20)\d{2})\b", question, re.I)
    if year:
        value = int(year.group(1) or year.group(2))
        return [date(value, 1, 1).isoformat(), date(value, 12, 31).isoformat()]
    return []


def chart_answer(song, question, settings, language="ko"):
    """SQLite 수치를 템플릿으로 표시. 조회되지 않은 통계나 다른 차트를 생성하지 않습니다."""
    en = language == "en"
    label = "Evidence" if en else "근거"
    data = song_chart_data(song, settings)
    result = {"language": language, "sources": [], "evidence": [], "notice": "", "warnings": [], "collection": None, "chart": data}
    def plain(ko, english):
        return {**result, "answer": english if en else ko}
    if re.search(r"billboard\s*200|빌보드\s*200|uk\s*chart|영국\s*차트|hot\s*r\s*&\s*b|r\s*&\s*b\s*차트", question, re.I):
        return plain("현재 연결한 차트는 미국 Billboard HOT 100입니다. 요청한 다른 차트의 순위는 확인할 수 없습니다.",
                     "This feature covers the US Billboard Hot 100 only. The requested other chart is not available.")
    if not data["available"]:
        return plain("차트 데이터가 준비되지 않았습니다. charts-sync 명령으로 아카이브를 먼저 준비하세요.",
                     "Chart data is not ready. Run charts-sync to prepare the archive.")
    coverage = data["coverage"]
    identity = {"id": song["song_id"], "number": 1, "title": song["title"], "source_type": song.get("source_type", "genius_metadata"),
                "source_url": song["source_url"], "text": index_text(song)}
    sources = [identity]
    lines = [f"**{song['title']}** — {', '.join(a['name'] for a in song['primary_artists'])} [{label} 1]"]
    try:
        dated = dates_in_question(question)
    except ValueError:
        return plain("날짜 또는 기간 형식을 확인해 주세요. YYYY-MM-DD나 YYYY년 M월 형식을 사용할 수 있습니다.",
                     "Please check the date or range. Use YYYY-MM-DD or a month such as July 1995.")
    period_request = bool(re.search(r"12\s*주|twelve\s*weeks|12\s*weeks|발매\s*(당시|후|주)|당시|그때|동시기|released|release|top\s*10|상위\s*10", question, re.I))
    requested_weeks = re.search(r"(\d+)\s*(?:주|weeks?)", question, re.I)
    if requested_weeks and int(requested_weeks.group(1)) != settings.get("chart_release_window_weeks", 12) and not dated:
        return plain("기본 발매 구간은 12주입니다. 다른 기간은 시작일과 종료일을 YYYY-MM-DD로 지정해 주세요.",
                     "The default release window is 12 weeks. Specify start and end dates as YYYY-MM-DD for another period.")
    if re.search(r"누가|어떤\s*곡|무슨\s*곡|which song|what song|who", question, re.I) and re.search(r"1\s*위|number\s*(one|1)|no\.?\s*1", question, re.I):
        period_request = True
    if dated:
        try:
            requested = [date.fromisoformat(d) for d in dated[:2]]
        except ValueError:
            return plain("올바른 날짜를 YYYY-MM-DD 형식으로 입력해 주세요.", "Please use a valid date in YYYY-MM-DD format.")
        with closing(connect(path_for(settings))) as db:
            if len(requested) == 2:
                if requested[0] > requested[1]:
                    return plain("조회 시작일은 종료일보다 늦을 수 없습니다.", "The start date must not follow the end date.")
                weeks = [dict(r) for r in db.execute("SELECT * FROM charts WHERE date>=? AND date<=? ORDER BY date", tuple(d.isoformat() for d in requested))]
            else:
                weeks = [dict(r) for r in db.execute("SELECT * FROM charts WHERE date=?", (requested[0].isoformat(),))]
            for week in weeks:
                week["top10"] = [dict(r) for r in db.execute("SELECT * FROM entries WHERE chart_date=? AND rank<=10 ORDER BY rank", (week["date"],))]
                week["song_rank"] = next((r["rank"] for r in data["history"] if r["chart_date"] == week["date"]), None)
        if len(requested) == 1 and not weeks:
            return plain("해당 날짜를 기준일로 하는 주간 차트가 보관 자료에 없습니다. 차트 기준일을 선택해 주세요.",
                         "No archived weekly chart has that exact chart date. Please select an available chart date.")
        period_request = True
    elif period_request:
        weeks = data.get("window", [])
        if not release_date(song):
            return plain("정확한 곡 발매일이 없어 발매 후 12주를 확정할 수 없습니다. 차트 기준일을 YYYY-MM-DD로 지정해 주세요.",
                         "An exact song release date is unavailable. Please specify a chart date as YYYY-MM-DD.")
        if re.search(r"발매한\s*주|발매\s*주|첫\s*주|release week|week.*released|top\s*10|상위\s*10", question, re.I) and not re.search(r"12\s*주|12\s*weeks|twelve\s*weeks", question, re.I):
            weeks = weeks[:1]
    else:
        weeks = []
    if dated and re.search(r"최고|peak|몇\s*주|총.*주|how many weeks|weeks on|차트\s*이력|chart history|performance", question, re.I):
        start, end = dated[0], dated[-1]
        data["history"] = [r for r in data["history"] if start <= r["chart_date"] <= end]
        data["stats"] = history_statistics(data["history"])
        period_request = False
        lines.append(f"조회 기간: {start} ~ {end} (이 기간 안의 기록만 집계)." if not en else f"Requested period: {start} to {end}; statistics use only observations within this period.")
    if period_request:
        if not weeks:
            return plain("조회 기간의 차트가 보관 범위에 없습니다. 차트 미진입을 뜻하지 않습니다.",
                         "No weekly charts are available for this period. This does not prove that the song never charted.")
        if len(weeks) > 60:
            return plain("한 번에 표시할 차트 기간은 60주 이하로 지정해 주세요.", "Please request no more than 60 weekly charts at a time.")
        if not dated:
            span = data["release_window"]
            lines.append((f"조회 기간: 자료의 곡 발매일 {span['start']}부터 12주(종료일 {span['end_exclusive']} 미포함)." if not en else
                          f"Window: 12 weeks from the recorded release date {span['start']} (end {span['end_exclusive']} excluded).") + f" [{label} 1]")
            lines.append("차트 날짜는 주간 차트의 기준일이며 발매일과 다를 수 있습니다." if not en else "Chart dates are weekly chart labels, not release dates.")
        if data["match"]["status"] != "matched":
            lines.append("선택 곡의 정확한 차트 매칭이 확인되지 않아 곡 순위는 미확인으로 표시합니다." if not en else "The selected version has no confirmed exact match; its rank is unverified.")
        show_top10 = bool(re.search(r"top\s*10|상위\s*10|10\s*위", question, re.I))
        table = ["| Chart date | Selected song | No. 1 |" if en else "| 차트 기준일 | 선택 곡 순위 | 1위 곡 |", "|---|---|---|"]
        for week in weeks:
            top = next((r for r in week["top10"] if r["rank"] == 1), None)
            number = len(sources) + 1
            record = {"chart_date": week["date"], "selected_song_rank": week["song_rank"], "row_count": week["row_count"],
                      "top10": [{k: r[k] for k in ["rank", "title", "artist"]} for r in week["top10"]]}
            sources.append(chart_source(number, f"Billboard Hot 100 · {week['date']}", week["source_url"], json.dumps(record, ensure_ascii=False)))
            rank = str(week["song_rank"]) if week["song_rank"] else ("Not found in this week's archive" if en else "이 주 자료에서 확인되지 않음")
            winner = (top["title"] + " — " + top["artist"]) if top else ("Unverified" if en else "미확인")
            table.append(f"| {week['date']} | {rank} | {winner.replace('|', '/')} [{label} {number}] |")
        lines.append("\n".join(table))
        if show_top10:
            for week in weeks:
                number = next(s["number"] for s in sources if s.get("title") == f"Billboard Hot 100 · {week['date']}")
                lines.append(f"**{week['date']} TOP 10** [{label} {number}]\n\n" + "\n".join(f"{r['rank']}. {r['title']} — {r['artist']}" for r in week["top10"]))
        result["chart_weeks"] = weeks
    elif data["history"]:
        stats = data["stats"]
        record = [{k: r[k] for k in ["chart_date", "rank", "title", "artist"]} for r in data["history"]]
        sources.append(chart_source(2, "HOT 100 archive · matched weekly records", f"{REPOSITORY}/blob/{coverage['commit']}/all.json", json.dumps(record, ensure_ascii=False)))
        if en:
            lines += [f"- First observed entry: {stats['first_date']}, No. {stats['entry_rank']}. [Evidence 2]",
                      f"- Best observed rank: No. {stats['peak']} ({', '.join(stats['peak_dates'])}). [Evidence 2]",
                      f"- Observed chart weeks: {stats['observed_weeks']}; longest consecutive run: {stats['longest_consecutive_weeks']} weeks. [Evidence 2]",
                      f"- Last observed chart date: {stats['last_date']}. [Evidence 2]"]
        else:
            lines += [f"- 자료상 최초 진입: {stats['first_date']}, {stats['entry_rank']}위. [근거 2]",
                      f"- 자료상 최고 순위: {stats['peak']}위 ({', '.join(stats['peak_dates'])}). [근거 2]",
                      f"- 관측된 차트 진입: {stats['observed_weeks']}주, 최장 연속 진입: {stats['longest_consecutive_weeks']}주. [근거 2]",
                      f"- 자료상 마지막 진입: {stats['last_date']}. [근거 2]"]
    else:
        reason = data["match"]["status"]
        message = "선택한 버전의 기록은 매칭되지 않았습니다. 원곡의 기록을 대신 연결하지 않습니다." if reason == "version_unmatched" else "선택 곡에 정확히 대응하는 차트 기록이 확인되지 않았습니다. 미진입으로 단정하지 않습니다."
        lines.append(("No exact chart match for this selected version was confirmed. This does not prove it never charted; original-track history is not assigned to another version." if en else message))
    if data.get("entry_before_metadata_release"):
        lines.append("주의: 최초 차트 진입일이 자료의 발매일보다 앞섭니다. 싱글·음반 발매 기록의 차이를 확인해야 합니다." if not en else "The first chart entry predates the recorded release date; single and album release records may differ.")
    lines.append((f"보관 범위: {coverage['first_date']}~{coverage['last_date']}. 제3자 공개 아카이브 기준이며 공식 API 응답이 아닙니다." if not en else
                  f"Archive coverage: {coverage['first_date']}–{coverage['last_date']}. Third-party archive, not an official Billboard API response."))
    if coverage["incomplete_dates"]:
        lines.append("보관 자료 중 일부 주는 100개 항목이 완전하지 않아 누락 가능성이 있습니다." if not en else "Some archived weeks contain fewer than 100 entries; missing records are possible.")
    result.update({"answer": "\n\n".join(lines), "sources": sources, "evidence": sources})
    return result
