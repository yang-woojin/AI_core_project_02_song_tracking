"""python -m music_domain 명령 진입점."""

import argparse
import json
import os
import sys
from pathlib import Path

from .domain import artist_role, normalize_song, save_dataset
from .genius import GeniusClient, GeniusError

from .settings import ROOT, load_environment, read_json


def collect(client, artist_ids):
    songs = {}
    artists = []
    for artist_id in dict.fromkeys(artist_ids):
        artist = client.get(f"artists/{artist_id}", text_format="plain")["artist"]
        artists.append({"id": artist_id, "name": artist["name"]})
        print(f"수집 중: {artist['name']} (주 아티스트 및 피처링 참여곡)")
        for item in client.artist_songs(artist_id):
            song_id = int(item["id"])
            if song_id not in songs:
                raw = client.get(f"songs/{song_id}", text_format="plain")["song"]
                songs[song_id] = normalize_song(raw)
    accepted = []
    for song in songs.values():
        roles = []
        for artist in artists:
            role = artist_role(song, artist["id"])
            if role:
                roles.append({**artist, "role": role})
        if roles:
            song["target_artist_roles"] = roles
            accepted.append(song)
    return accepted


def import_songs(path):
    payload = read_json(path)
    if isinstance(payload, list):
        values = payload
    elif "response" in payload:
        response = payload["response"]
        values = [response["song"]] if "song" in response else response["songs"]
    else:
        values = payload["songs"]
    songs = []
    for value in values:
        # 상세 API 원본 또는 이 도구가 만든 정규화 JSON 지원
        if "song_id" in value and "genius_id" in value:
            required = {"title", "primary_artists", "featured_artists", "writers", "producers",
                        "album", "release_date", "release_date_components", "description",
                        "source_type", "source_url"}
            if not required.issubset(value):
                raise ValueError("정규화된 곡 데이터에 필수 필드가 누락되었습니다.")
            expected = (f"apple:{int(value['apple_track_id'])}" if value.get("source_type") == "apple_music"
                        else f"genius:{int(value['genius_id'])}")
            if value["song_id"] != expected:
                raise ValueError("song_id와 genius_id가 일치하지 않습니다.")
            songs.append(value)
        else:
            songs.append(normalize_song(value))
    return songs


def index(config):
    from .llm import LLM
    from .store import index_metadata
    print(json.dumps(index_metadata(config, LLM(config)), ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description="Genius 음악 도메인 준비")
    sub = parser.add_subparsers(dest="command", required=True)
    search = sub.add_parser("search", help="아티스트 ID 후보 검색")
    search.add_argument("name")
    collector = sub.add_parser("collect", help="주 아티스트 및 피처링 참여곡 수집")
    collector.add_argument("--artist-id", type=int, nargs="+", required=True)
    importer = sub.add_parser("import", help="기존 Genius JSON 가져오기")
    importer.add_argument("path", type=Path)
    doc = sub.add_parser("documents", help="질문에서 검색어 추출 → 문서 선별·수집 → 청킹·색인")
    doc.add_argument("--song-id", required=True, help="songs.json의 song_id, 예: genius:1234")
    doc.add_argument("--question", required=True)
    ask_parser = sub.add_parser("ask", help="근거 검색과 LangGraph 답변 생성")
    ask_parser.add_argument("--song-id", required=True)
    ask_parser.add_argument("--question", required=True)
    ask_parser.add_argument("--skip-collect", action="store_true", help="기존 색인만 사용")
    discovery = sub.add_parser("discover", help="자연어 조건에 맞는 곡 탐색")
    discovery.add_argument("condition")
    sub.add_parser("graph", help="LangGraph 구조를 Mermaid로 출력")
    sub.add_parser("localize", help="등록된 모든 곡 설명을 한국어로 번역하고 캐시")
    chart_sync = sub.add_parser("charts-sync", help="HOT 100 아카이브를 SQLite에 적재하고 곡 매칭")
    chart_sync.add_argument("--refresh", action="store_true", help="최신 공개 아카이브 버전을 새로 다운로드")
    chart_query = sub.add_parser("charts", help="선택 곡 HOT 100 이력 또는 발매 기간 조회")
    chart_query.add_argument("--song-id", required=True)
    chart_query.add_argument("--question", default="빌보드 HOT 100 차트 이력을 알려줘")
    sub.add_parser("validate", help="준비된 데이터 품질 확인")
    sub.add_parser("status", help="설정 및 색인 상태 확인")
    sub.add_parser("verify-index", help="메타데이터 색인을 두 번 실행해 중복 여부 검증")
    sub.add_parser("index", help="OpenAI 임베딩으로 ChromaDB 색인")
    args = parser.parse_args()
    load_environment()
    from .settings import config as load_config
    config = load_config()
    try:
        if args.command == "search":
            client = GeniusClient(config, ROOT / "data/raw/api")
            hits = client.get("search", q=args.name)["hits"]
            candidates = {}
            for hit in hits:
                result = hit.get("result", {})
                for artist in result.get("primary_artists", []) + [result.get("primary_artist", {})]:
                    if artist.get("id") is not None:
                        candidates[artist["id"]] = {
                            "id": artist["id"], "name": artist.get("name"), "url": artist.get("url")
                        }
            print(json.dumps(list(candidates.values()), ensure_ascii=False, indent=2))
            print("검색된 곡의 아티스트 후보입니다. 이름과 URL을 확인한 뒤 ID를 선택하세요.")
        elif args.command == "charts-sync":
            from .charts import sync
            print(json.dumps(sync(config, refresh=args.refresh), ensure_ascii=False, indent=2))
        elif args.command == "charts":
            from .charts import chart_answer
            from .service import song_by_id
            from .questions import question_language
            print(chart_answer(song_by_id(args.song_id), args.question, config, question_language(args.question))["answer"])
        elif args.command == "localize":
            from .localization import translate_descriptions
            from .settings import songs
            from .llm import LLM
            print(json.dumps(translate_descriptions(songs(), config, LLM(config)), ensure_ascii=False, indent=2))
        elif args.command == "graph":
            from .pipeline import build_graph
            print(build_graph(config, None).get_graph().draw_mermaid())
        elif args.command == "ask":
            from .service import ask
            from .settings import write_json
            from .llm import digest
            result = ask(args.song_id, args.question, config, progress=print, collect=not args.skip_collect)
            write_json(ROOT / "data/verification" / (digest([args.song_id, args.question]) + ".json"), result)
            print(result["answer"])
            print(json.dumps({"sources": [{k: s[k] for k in ["number", "title", "source_url", "source_type"]}
                                         for s in result["sources"]], "notice": result["notice"],
                              "warnings": result["warnings"], "elapsed_seconds": result["elapsed_seconds"]}, ensure_ascii=False, indent=2))
        elif args.command == "discover":
            from .service import discover
            matches = discover(args.condition, config)
            print(json.dumps([{"song_id": m["song"]["song_id"], "title": m["song"]["title"],
                               "reason": m["reason"], "quotes": m["quotes"]} for m in matches], ensure_ascii=False, indent=2))
        elif args.command == "documents":
            from .documents import prepare_documents
            from .llm import LLM, ServiceError
            from .settings import songs
            song = next((s for s in songs() if s["song_id"] == args.song_id), None)
            if song is None:
                raise ServiceError("데이터셋에서 해당 곡 ID를 찾을 수 없습니다.")
            result = prepare_documents(song, args.question, config, LLM(config), progress=print)
            print(json.dumps({k: result[k] for k in ["song_id", "queries", "selected_ids", "rejected_ids",
                                                    "chunk_count", "cache_hit", "warnings"]}, ensure_ascii=False, indent=2))
        elif args.command == "status":
            from .store import counts
            from .llm import connection, ServiceError
            try:
                connection(config)
                configured = True
            except ServiceError:
                configured = False
            print(json.dumps({"llm_provider": config["llm_provider"], "llm_key_configured": configured,
                              "collections": counts(config)}, ensure_ascii=False, indent=2))
        elif args.command == "verify-index":
            from .llm import LLM, ServiceError
            from .store import index_metadata
            from .settings import write_json
            llm = LLM(config)
            first = index_metadata(config, llm)
            second = index_metadata(config, llm)
            if first != second:
                raise ServiceError("재색인 전후 결과가 다릅니다.")
            write_json(ROOT / "data/processed/reindex_report.json",
                       {"first": first, "second": second, "idempotent": True})
            print(json.dumps({"count": second["collection_count"], "idempotent": True}, ensure_ascii=False))
        elif args.command == "index":
            index(config)
        else:
            if args.command == "collect":
                songs = collect(GeniusClient(config, ROOT / "data/raw/api"), args.artist_id)
            elif args.command == "import":
                songs = import_songs(args.path)
            else:
                path = ROOT / "data/processed/songs.json"
                if not path.exists():
                    raise ValueError("수집된 데이터가 없습니다. collect 또는 import 명령을 실행하세요.")
                songs = import_songs(path)
            if args.command in {"collect", "import"}:
                from .catalog import merge_catalog
                report = merge_catalog(songs)
            else:
                report = save_dataset(songs, ROOT / "data/processed", config["minimum_songs"])
            print(json.dumps(report, ensure_ascii=False, indent=2))
            if not report["minimum_songs_met"]:
                print("안내: 명세서 기준 100건을 아직 충족하지 못했습니다. 대상 아티스트를 추가하세요.")
            if args.command == "validate" and (not report["minimum_songs_met"] or report["missing_source_ids"]):
                return 1
    except (GeniusError, ValueError, KeyError, TypeError, OSError) as error:
        # 원본 예외/요청 헤더에는 키와 내부 정보가 포함될 수 있어 출력하지 않습니다.
        if isinstance(error, (GeniusError, ValueError)) and not isinstance(error, json.JSONDecodeError):
            print(f"안내: {error}", file=sys.stderr)
        else:
            print("안내: 입력 파일 형식, 경로 또는 API 응답을 확인하세요.", file=sys.stderr)
        return 1
    except Exception as error:
        from .llm import ServiceError
        message = str(error) if isinstance(error, ServiceError) else "처리에 실패했습니다. API 설정과 패키지 설치 상태를 확인하세요."
        print(f"안내: {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
