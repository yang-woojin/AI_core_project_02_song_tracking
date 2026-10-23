"""로컬 상태와 검증 로그로 제출 문서를 생성합니다. 외부 API를 호출하지 않습니다."""

from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from music_domain import prompts
from music_domain.artist_directory import directory_artists
from music_domain.artist_wikipedia import article_identity
from music_domain.curation import core_songs
from music_domain.domain import index_record, index_text
from music_domain.localization import translation_path
from music_domain.settings import config, read_json, songs
from music_domain.store import database

OUT = ROOT / "제출산출물"
EVIDENCE = OUT / "증빙"
DATE = "2026-10-23"
PROJECT = "ai_pjt_02_song tracking"


def write(name, value):
    path = OUT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value.strip() + "\n", encoding="utf-8")


def table(headers, rows):
    escape = lambda v: str(v).replace("|", " / ").replace("\n", " ")
    return "\n".join(["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)] +
                     ["| " + " | ".join(escape(v) for v in row) + " |" for row in rows])


def snapshot():
    cfg = config()
    raw = songs()
    active = core_songs(raw, ROOT)
    selected = directory_artists()
    with database(cfg) as db:
        meta = db.get_collection(cfg["metadata_collection"])
        stored = meta.get(include=["documents"])
        actual = dict(zip(stored["ids"], stored["documents"]))
        docs = db.get_collection(cfg["documents_collection"])
        document_types = Counter(m.get("source_type", "unknown") for m in docs.get(include=["metadatas"])["metadatas"])
        counts = {"song_meta": meta.count(), "music_docs": docs.count()}
    pylog = (ROOT / "docs/submission-python-tests.log").read_text(encoding="utf-8-sig")
    jslog = (ROOT / "docs/submission-js-tests.log").read_text(encoding="utf-8-sig")
    deps = (ROOT / "docs/submission-dependencies.log").read_text(encoding="utf-8-sig")
    tests = [(name, case, "ok") for name, case in re.findall(r"^(test_\w+) \(([^)]+)\) \.\.\.", pylog, re.M)]
    result = re.search(r"Ran (\d+) tests in ([\d.]+)s", pylog)
    if not result or "\nOK" not in pylog or "FAILED" in pylog or "skipped=" in pylog:
        raise RuntimeError("Python 검증 로그가 전체 통과 상태가 아닙니다.")
    if int(result[1]) != len(tests):
        raise RuntimeError("테스트 상세 목록과 집계가 일치하지 않습니다.")
    js_pass = int(re.search(r"pass (\d+)", jslog)[1])
    if not re.search(r"fail 0\b", jslog) or "No broken requirements found." not in deps:
        raise RuntimeError("JavaScript 또는 의존성 검사가 통과하지 않았습니다.")
    for src, target in [("submission-python-tests.log", "python-tests.log"),
                        ("submission-js-tests.log", "javascript-tests.log"),
                        ("submission-dependencies.log", "dependencies.log")]:
        shutil.copyfile(ROOT / "docs" / src, EVIDENCE / target)
    profiles = []
    for artist in selected:
        pid, note = article_identity(artist)
        path = ROOT / "data/artist_wikipedia" / f"en-{pid}-v2.json"
        profile = read_json(path) if path.exists() else {}
        translated = profile.get("language") == "ko" or (bool(profile) and translation_path(profile["text"], cfg).exists())
        profiles.append({"artist": artist["name"], "page_id": pid, "cached": bool(profile),
                         "korean_available": bool(translated), "source_url": profile.get("source_url", ""), "shared_article": bool(note)})
    charts = {}
    chart_path = ROOT / cfg["chart_database"]
    if chart_path.exists():
        with sqlite3.connect(chart_path.as_uri() + "?mode=ro", uri=True) as db:
            row = db.execute("SELECT value FROM meta WHERE key='summary'").fetchone()
            charts = json.loads(row[0]) if row else {}
            charts["current_match_status"] = dict(db.execute("SELECT status,COUNT(*) FROM matches GROUP BY status"))
    return {
        "project": PROJECT, "checked_at": datetime.now(timezone(timedelta(hours=9))).isoformat(),
        "python": sys.version.split()[0], "python_tests": int(result[1]), "python_seconds": float(result[2]),
        "javascript_tests": js_pass, "tests": [{"name": name, "case": case, "status": status} for name, case, status in tests],
        "test_modules": dict(sorted(Counter(case.split(".")[0] for _, case, _ in tests).items())),
        "raw_songs": len(raw), "raw_unique_ids": len({s["song_id"] for s in raw}), "public_songs": len(active),
        "raw_with_description": sum(bool(s["description"]) for s in raw),
        "public_with_description": sum(bool(s["description"]) for s in active),
        "raw_with_source": sum(bool(s["source_url"]) for s in raw),
        "public_with_source": sum(bool(s["source_url"]) for s in active),
        "raw_featured": sum(bool(s["featured_artists"]) for s in raw),
        "public_featured": sum(bool(s["featured_artists"]) for s in active),
        "collections": counts, "document_source_types": dict(document_types),
        "raw_index_text_matches": sum(actual.get(s["song_id"]) == index_record(s)["document"] for s in raw),
        "public_index_text_matches": sum(actual.get(s["song_id"]) == index_record(s)["document"] for s in active),
        "artists": [a["name"] for a in selected], "artist_profiles": profiles, "charts": charts,
        "official_self_checklist": "received_existing_workbooks_preserved_by_user", "peer_review": "not_verified",
        "external_llm_rerun": False, "historical_live_evidence_dates": ["2026-10-21", "2026-10-22"],
    }


FUNCTIONS = [
    ("F2001", "필수", "항목 메타데이터 적재", "Genius 곡 ID로 항목을 구분하고 제목·참여진·앨범·발매일·설명·출처를 단일 텍스트화", "구현·검증", "domain.py, catalog.py / test_domain, test_catalog"),
    ("F2002", "필수", "메타데이터 색인(RAG 1)", "song_meta에 고정 ID로 임베딩 upsert, 저장 수·원문 일치·중복 방지 확인", "구현·검증", "store.py / test_rag_preparation"),
    ("F2003", "필수", "검색어 추출(프롬프트 1)", "음악 조사 전문가 역할, JSON 검색어 최대 3개, 선택 곡+주 아티스트 검색어 보장", "구현·검증", "prompts.QUERY, documents.search_queries"),
    ("F2004", "필수", "외부 문서 수집(프롬프트 2)", "위키 후보 제목·요약 선별 후 본문/URL/판본 수집. 선택 곡 Genius 자체 문서를 항상 포함", "구현·검증", "documents.prepare_documents / test_rag_preparation"),
    ("F2005", "필수", "외부 문서 색인(RAG 2)", "1000자/200자 중복으로 청킹, music_docs에 별도 적재, 항목별 ID 격리", "구현·검증", "documents.chunks / config.json"),
    ("F2006", "필수", "근거 검색 및 병합", "메타데이터 필수 포함, 곡 ID로 외부 청크 범위 제한, 본문 중복 제거, Top-k 설정", "구현·검증", "pipeline.retrieve / test_answers"),
    ("F2007", "필수", "근거 기반 답변(프롬프트 3)", "LangGraph retrieve→generate, 근거 없는 주장 제외, 출처별 날짜 분리", "구현·검증", "pipeline.py, prompts.ANSWER / test_answers"),
    ("F2008", "필수", "근거 표시", "주장별 검증된 근거 번호, 실제 인용한 문서의 제목·원문·출처만 표시", "구현·검증", "pipeline.render_answer, app.render_result"),
    ("F2009", "필수", "항목 선택 및 질의응답", "곡 목록/결과 카드에서 대화 이동, 곡 ID별 세션 대화 분리", "구현·검증", "app.py, catalog_ui.py / test_app"),
    ("F2010", "필수", "도메인 특화 기능", "주·피처링·작사/작곡·프로듀서 역할을 구분하는 협업 가이드와 근거 제공", "구현·검증", "service.COLLABORATION_QUESTION / 역사 실행 기록"),
    ("F2011", "필수", "조건 기반 항목 탐색", "이름/역할은 구조화 전수 대조, 복합 조건은 임베딩+모델 선별 후 원문 인용 검증", "구현·검증", "discovery.py, service.discover / test_discovery"),
    ("F2012", "필수", "진행 상태 및 안내", "생각중.../Thinking..., 키·색인·결과 없음 안내, 내부 예외 비노출", "구현·검증", "questions.py, app.py / test_app"),
    ("F2013", "심화", "프론트엔드 직접 구현", "HTML/CSS/JS 자동완성 및 스타일은 구현. 독립 프론트엔드·서버 API 분리와 전체 채팅 UI 재구현은 없음", "부분 요소만 구현 / 완료 아님", "artist_search.py, assets/ / Streamlit 통합"),
    ("F2014", "심화", "MMR 검색 적용", "현재 유사도 검색+정확 본문 중복 제거. MMR 및 유사도/MMR 비교는 미구현", "미선택·미구현", "pipeline.retrieve"),
    ("F2015", "심화", "RAG 사용 전후 품질 비교", "동일 5개 이상 질문의 비RAG/RAG 답변 쌍 및 사람 평가를 수집하지 않음", "미선택·미검증", "기존 RAG 답변만으로 완료 처리하지 않음"),
    ("F2016", "심화", "여러 문서 출처 결합", "Genius 자체 자료와 위키 문서를 구분하지만, PDF 등 독립된 다른 종류 문서의 추가 색인·효과 비교는 없음", "부분 관련 구현 / 심화 완료 아님", "documents.self_document / 차트 SQLite는 별도 경로"),
]


def build_requirements(s):
    active = s["public_songs"]
    artist_list = "\n".join(f"{i}. {name}" for i, name in enumerate(s["artists"], 1))
    functions = table(["번호", "구분", "요구사항명", "현재 구현·수용 기준", "상태", "구현/검증 근거"], FUNCTIONS)
    nonfunctional = table(["번호", "요구사항", "판정", "근거와 한계"], [
        ("NF2001", "응답 시간", "대표 실행 기록 있음 / 부하 검증 미수행", "2026-10-21 실제 기록: 협업 2.3초, 확인 불가 3.15초. 현재 전체 곡 SLA나 동시 사용자 성능을 보장하지 않음"),
        ("NF2002", "수집 캐시", "구현·검증", "API 응답·문서 파이프라인·임베딩·번역·아티스트 소개 캐시. 부분 실패는 완료 캐시로 확정하지 않음"),
        ("NF2003", "API 키 관리", "제출 범위 점검", "환경변수/.env 사용, 실제 키는 소스 ZIP에 넣지 않음. 과거 Git 이력의 비밀값 유출 감사는 수행하지 않음"),
        ("NF2004", "내부 정보 비노출", "구현·검증", "ServiceError 안내 및 showErrorDetails=none, 프롬프트 전문은 UI에 표시하지 않음"),
        ("NF2005", "모듈 분리", "구현·검증", "수집·도메인·저장소·문서·그래프·서비스·UI를 모듈로 분리"),
        ("NF2006", "외부 API 예절", "일부 미충족", "Genius·위키백과의 제한 재시도와 식별 헤더, Apple 3.1초 호출 간격은 구현. Apple 보조 수집 및 일부 이미지 다운로드는 제한 재시도가 없어 전체 경로 기준 미충족. 실제 장시간 장애 시험 미수행"),
        ("NF2007", "출처와 이용 조건", "기록 / 일부 권한 확인 필요", "위키 원문·판본·번역 여부 기록. Genius 저장·재배포 허용과 차트 원본 라이선스는 최종 확인 필요. 원본 데이터는 ZIP 제외"),
    ])
    write("01_요구사항정의서.md", f"""
# 요구사항 정의서

프로젝트: **{PROJECT} — Neo Soul Music Notes**  
작성 기준일: {DATE} (한국 시간)  
기준 문서: 프로젝트 루트 `AI코어프로젝트_2회차_요구사항정의서.pdf` 7–19, 21–23쪽.

## 1. 목적과 사용 흐름

네오 소울 중심 아티스트의 곡과 협업 관계를 찾고, Genius 메타데이터와 위키백과 문서에 근거해 답하는 음악 지식 서비스다.
홈 아티스트 검색 → 곡 목록 → 곡과 대화 → 답변·근거 확인 흐름을 제공한다.
조건 탐색에서는 인물·피처링·프로듀서·앨범·연도 조건에 맞는 곡을 찾는다.

## 2. 도메인 선택 조건 충족 근거

| 명세서 조건 | 현재 확인 결과 | 제한 |
|---|---|---|
| 항목 약 100건 이상 | 곡을 항목으로 정의. 전체 저장 {s['raw_songs']}곡, 공개 검색 범위 {active}곡, 공개 범위 출처 URL {s['public_with_source']}곡 | 아티스트 수가 아니라 고유 Genius 곡 ID 수. 라이브·리믹스 등 별도 버전 포함 |
| 외부 설명 문서 출처 | 곡별 질문에서 위키백과 검색·선별·본문 수집. music_docs {s['collections']['music_docs']}청크. 아티스트 소개는 19개 명의/18개 문서 연결 | 모든 곡에 독립된 위키 문서가 있는 것은 아님. 소개 팝업 캐시는 RAG 색인과 구분 |
| 출처·이용 조건 기록 | 곡 source_url, 문서 URL·revision_id·license·수집 시각, README 이용 조건 | Genius·차트 재배포 허용 최종 확인 미완료 |
| 근거가 필요한 질문 | 역할 구분·발매 기록·실제 차트 순위 등 검증 가능한 질문 | 곡과 동명 음반의 정보, 미등록 역할을 추측하지 않음 |
| 위험 도메인 여부 | 음악 정보 도메인으로 건강·금융 의사결정 면책은 해당 없음 | 자료가 없으면 확인 불가 안내 |

### 근거가 필요한 대표 질문

1. Brown Sugar의 프로듀서와 작사·작곡 참여자는 누구인가?
2. Be Here에서 D’Angelo는 주 아티스트·피처링·작사/작곡 중 어떤 역할인가?
3. Brown Sugar의 곡 발매 기록은 Genius와 위키백과에서 어떻게 다른가?
4. Method Man이 피처링으로 참여한 곡은 무엇인가?
5. 이 곡의 HOT 100 최고 순위와 실제 관측 진입 주수는 얼마인가?

차트 질문은 숫자 환각을 줄이기 위해 LLM 생성 대신 출처가 연결된 SQLite 조회로 응답한다.

## 3. 아티스트 선정 기준과 데이터 범위

`neo_soul_core.json`의 대표 활동/대표 음반과 출처를 검토한 18개 아티스트 + D’Angelo 공동 밴드 명의 1개만 공개한다.
단순 장르 태그·협업·일부 곡의 영향만으로 포함하지 않는다. 과거 대표 활동도 포함하는 편집적 선정이며 세계 전체 목록은 아니다.
Vanguard는 별개 가수로 집계하지 않는다. 원본 후보 168개나 저장된 보관 데이터와 공개 검색 대상을 혼동하지 않는다.

{artist_list}

## 4. 기능 요구사항

{functions}

F2001–F2012는 필수 구현으로 보고한다. F2013–F2016은 표의 미완료 상태를 유지하며 임의로 심화 완료로 승격하지 않는다.
추가 기능을 넣었다는 사실은 공식 심화 과제 전체를 충족했다는 뜻이 아니다.

## 5. 비기능 요구사항

{nonfunctional}

## 6. 프로젝트 추가 요구사항

| 자체 번호 | 기능 | 수용 기준 | 주요 파일 |
|---|---|---|---|
| X01 | 한영 검색·별칭·부분 이름 | 바두/badu 등은 같은 인물 결과, 모호한 조각은 임의 연결하지 않음 | discovery.py, artist_aliases.json |
| X02 | 홈 자동완성 | 빈 입력에 검토 명단 19개, 입력 시 축소, 지우면 복원, 방향키/클릭 선택 | artist_search.py, assets/artist_search.js |
| X03 | 한영 응답·입력 검사 | 한글 생각중.../영문 Thinking..., 자모·자음 나열 차단 | questions.py |
| X04 | 네오 소울 디자인 | 확대된 LP 무한 회전, 대화 화면만 선택 앨범 커버, 탐색은 공통 블러 배경 | presentation.py, assets/ |
| X05 | 대표 이미지 고정 | Genius 연결·수집·분류 갱신에도 저장된 대표 이미지 유지 | catalog.py, artist_directory.py |
| X06 | 내부 위키백과 소개 | 19개 명의의 소개 팝업, 한국어/번역·원문·판본·저장일 표시 | artist_wikipedia*.py |
| X07 | HOT 100 | 발매 후 12/6/3/1주, 실제 구간 집계, 커버 카드·곡 상세, 선택 곡 확인 주만 표시 | charts.py, chart_catalog.py, charts_ui.py |

## 7. 제출 범위와 제외 사항

문서·현재 구현 코드·자동 테스트·선별한 실행 증빙을 제출한다. 실제 키, 가상환경, Chroma DB, API 원본과 차트 원본은 소스 압축본에서 제외한다.
공식 셀프 체크리스트는 아직 받지 않았다는 사용자 확인에 따라 이번 작성에서 제외한다.
사람의 상호 점검, 미선택 심화 과제, 장시간 부하, 외부 데이터 재배포 허가까지 완료했다고 기재하지 않는다.

검증 결과는 [03_검증결과.md](03_검증결과.md), 구현 파일 목록은 [04_구현소스코드.md](04_구현소스코드.md)를 참조한다.
""")


def build_rag(s):
    prompt_blocks = "\n\n".join(f"### {i}. {title}\n\n입력: {inputs}  \n출력: {outputs}\n\n```text\n{value}\n```" for i, title, inputs, outputs, value in [
        (1, "검색어 추출 — QUERY", "선택 곡 + 질문", "queries 문자열 배열", prompts.QUERY),
        (2, "후보 문서 선별 — SELECT", "선택 곡 + 질문 + 후보 ID/제목/요약", "selected_ids + reason", prompts.SELECT),
        (3, "근거 기반 답변 — ANSWER", "선택 곡 + 질문 + 최근 대화 + 번호가 붙은 근거 + 응답 언어", "claims(text/evidence_ids) + unconfirmed", prompts.ANSWER),
    ])
    sample = {**next(v for v in songs() if v["song_id"] == "genius:32841"),
              "description": "[설명 원문은 로컬 자료에 보존하며 제출 문서에서는 생략]"}
    write("02_RAG파이프라인설계문서.md", f"""
# RAG 파이프라인 설계문서

프로젝트: **{PROJECT}** · 기준일: {DATE}. 이 문서의 프롬프트는 현재 `music_domain/prompts.py` 원문이다.

## 1. 구성과 책임

```mermaid
flowchart TD
    A[Genius 곡 상세 JSON] --> B[정규화 및 항목 텍스트]
    B --> M[(song_meta)]
    U[선택 곡과 질문] --> V[입력·언어 검사]
    V --> C[프롬프트1: 검색어 추출]
    C --> D[위키 제목·요약 후보 검색]
    D --> E[프롬프트2: 후보 선별]
    E --> F[본문·URL·판본 수집]
    S[Genius 선택 곡 자체 문서: 항상 포함] --> G[청킹·임베딩]
    F --> G
    G --> W[(music_docs)]
    M --> R[LangGraph retrieve]
    W --> R
    R --> N[LangGraph generate / 프롬프트3]
    N --> P[근거 번호·주장 검증]
    P --> UI[답변과 실제 인용한 근거]
    V --> Q[차트 질문: SQLite 출처 기반 조회]
    Q --> UI
```

문서 준비는 그래프 실행 전에 수행한다. 실제 LangGraph 업무 노드는 `retrieve`와 `generate` 두 개다.
차트 조회, 입력 차단, 단순 인물 조건 검색, 아티스트 소개 팝업은 목적에 맞는 별도 경로다.
이를 모든 요청이 동일한 RAG 경로를 거친다고 설명하지 않는다.

## 2. 수집·정규화·항목 텍스트

`GeniusClient`가 토큰을 서버 환경에서 읽고 아티스트·곡 상세를 수집한다.
ID 기준으로 공동 주 아티스트와 피처링을 보존하고, 곡 ID로 병합한다.
모르는 월/일이나 미등록 역할은 채우지 않는다. 곡 한 개가 메타데이터 문서 한 개다.

```text
{index_text(sample)}
```

이 예시는 로컬 저장 자료의 텍스트 구조이며 설명 원문은 제출 문서에서 생략했다. 가사 전문 수집은 구현하지 않았다.
전체 저장 {s['raw_songs']}건 중 공개 범위는 {s['public_songs']}건이며, 아티스트 선정 범위는 UI·조건 탐색에도 적용한다.

## 3. 두 컬렉션과 메타데이터

| 구분 | song_meta | music_docs |
|---|---|---|
| 역할 | 곡 기본 속성, 선택 곡의 필수 근거, 조건 탐색 | 해당 곡 관련 설명·배경 문서 |
| 저장 단위 | 곡당 1문서 | 본문 청크 |
| ID | genius:곡ID | 곡ID:문서ID:청킹버전:청크순번 |
| 현재 저장 수 | {s['collections']['song_meta']} | {s['collections']['music_docs']} |
| 필수 메타데이터 | song_id, title, source_url, source_type, 주/피처링 JSON | song_id, document_id, title, source_url, source_type, chunk_index, search_query, collected_at, license, revision_id, is_self, version |
| 격리 | 선택 ID로 get | where song_id=선택 곡 |

임베딩 모델은 `text-embedding-3-small`, 생성 모델은 GMS `gpt-4.1-mini`다.
두 컬렉션 모두 같은 임베딩 모델을 사용하고 모델/호출 주소 메타데이터가 다르면 섞지 않는다.
보관 데이터의 색인을 삭제하지 않으므로 메타데이터 저장 수와 공개 곡 수는 다를 수 있다.

## 4. 문서 수집과 캐시

1. 프롬프트 1로 JSON 검색어를 받고 곡 제목+주 아티스트 검색어를 강제로 포함한다.
2. en/ko 위키 검색 결과에서 후보 ID·제목·요약을 모아 문서 ID로 중복 제거한다.
3. 프롬프트 2가 최대 4개를 선택한다. 반환 ID가 실제 후보인지 검사한다.
4. 선정한 문서만 본문을 받고 URL·판본·라이선스를 보존한다.
5. `self_document(song)`의 Genius 자체 API 문서는 선별·길이 규칙에 관계없이 넣는다.
6. 실패가 없는 완료 결과만 파이프라인 캐시로 확정한다. 부분 실패는 경고 후 다음 시도에서 복구한다.

파이프라인 캐시 키에는 곡·질문·엔드포인트·모델·검색 언어·검색 수 설정·버전이 포함된다.
Wikipedia HTTP 응답 캐시는 URL로, 임베딩은 엔드포인트+모델+텍스트 해시로, 번역은 모델+원문 해시로 저장한다.
아티스트 소개 캐시는 문서 ID 기준이며 **소개 팝업을 열었다고 music_docs에 색인되지는 않는다**.

## 5. 청킹 전략과 값 선정 이유

| 설정 | 현재 값 | 이유와 검증 |
|---|---|---|
| chunk_size | 1000자 | 짧은 음악 설명과 문단 맥락을 유지하면서 입력 길이를 제한하는 시작값 |
| chunk_overlap | 200자 | 경계에 걸친 참여진·제작 배경 문장의 단절을 줄이기 위한 20% 중복 |
| embedding_batch_size | 32 | 임베딩 호출을 묶어 처리. 호출 권한·길이 안전 검사는 별도 수행 |
| top_k | 5 | 곡 기본 근거 1개와 외부 설명 여러 개를 함께 볼 수 있는 시작값 |
| 후보 검색 수 | max(top_k×3, 10) | 중복 제거 후에도 충분한 근거가 남도록 후보를 여유 있게 검색 |
| max_search_queries | 3 | 선택 곡 검색어와 질문 관련 검색어를 분리하되 외부 호출 수 제한 |
| max_selected_documents | 4 | 후보 제목·요약 단계에서 불필요한 본문 수집 제한 |

`RecursiveCharacterTextSplitter`를 사용한다. 위 값은 코드 상수가 아니라 `config.json`에서 바꾼다.
청킹 버전은 문서와 크기/중복 설정의 해시다. 새 청크 저장이 성공한 뒤 그 곡의 이전 버전만 정리한다.
여러 곡이 같은 위키 문서를 써도 곡 ID를 포함해 서로 덮어쓰지 않는다.

### 실제 설정 비교 기록과 한계

2026-10-21 실제 Brown Sugar 질문 기록(`data/verification/live-document-checks.json`)에서:

- 1000/200: 12청크, 500/100: 25청크, 기본값 복원 후 12청크.
- Top-k 2와 5에서 근거 수가 각각 2개와 5개로 바뀌었다.
- 동일 질문 재수집 캐시 재사용과 재색인 ID 일치를 확인했다.

이 비교는 **과거 대표 1건의 실행 결과**다. 현재 전 곡에서 재실행한 품질 최적화 실험이나 통계적 우월성 검증은 아니다.

## 6. retrieve와 generate

`retrieve`: song_meta에서 선택 곡을 get하여 첫 근거로 유지한다. music_docs는 같은 곡 ID 범위 안에서 질문 벡터와 유사도 검색한다.
공백 정규화 본문의 해시로 중복 제거 후 Top-k까지 번호를 붙인다. MMR은 적용하지 않았다.

`generate`: 최근 대화 최대 6턴과 번호 근거를 프롬프트 3에 전달한다. 주장의 evidence_ids가 실제 근거 번호인지 검사한다.
없는 번호·빈 인용·형식 오류의 주장은 버리고, 실제 인용한 근거만 제목·원문·본문과 함께 표시한다.
사용한 근거가 없으면 그 사실을 안내한다. 인용 유효성 검사 자체가 자연어 사실 검증을 완전히 보장하지는 않는다.

발매일 질문은 곡/음반 혼동과 날짜 합성을 방지하기 위해 출처별 원문 기록을 별도로 추출한다.
차트 질문은 원본 주간 순위로 계산한 SQLite 결과와 출처를 사용하며 생성 모델로 숫자를 만들지 않는다.

## 7. 필수 프롬프트 3개

{prompt_blocks}

## 8. 조건 탐색과 도메인 특화 기능

조건 탐색의 추가 `DISCOVER` 프롬프트는 후보 ID·조건 근거·원문 인용을 JSON으로 반환한다.
서버는 실제 후보 ID와 후보 텍스트 안에 존재하는 인용만 수용한다.
이름/단일 역할은 누락을 줄이기 위해 모델을 거치지 않고 메타데이터 전수 대조를 사용한다.
복합 조건은 임베딩 후보(최대 40개) 또는 해당 인물의 전체 참여 후보를 대상으로 모델 선별하며, 반환은 최대 8개다.

협업 가이드는 음악 도메인에서 혼동하기 쉬운 주/피처링·작사/작곡·프로듀서를 구분하기 위해 설계했다.
확인되지 않은 역할·감정·제작 의도를 채우지 않고 실제 참여진 행과 위키 문서만 근거로 사용한다.

## 9. 추가 구현과 한계

HTML/CSS/JS 자동완성은 Streamlit v2 컴포넌트로 통합되어 있다. 별도 프론트엔드 서버 API 구현은 아니다.
HOT 100 저장·조회는 SQLite이며 Vector DB 기반 다중 문서 RAG의 심화 완료 근거로 사용하지 않는다.
위키 없는 곡·설명 없는 곡은 답변 범위가 제한된다. 곡/음반의 동명, 버전, 상충 날짜는 추가 사람이 검토할 수 있다.
RAG 없는 답변과 동일 질문 5개 이상을 비교하는 F2015는 미수행이다.
""")


def historical_evidence():
    doc = read_json(ROOT / "data/verification/live-document-checks.json")
    service = read_json(ROOT / "data/verification/live-service-checks.json")
    value = {
        "scope": "2026-10-21/22의 기존 실제 API 실행 기록 발췌. 오늘 새 LLM 실행이 아님.",
        "song_id": doc["song_id"], "queries": doc["queries"],
        "selected_ids": doc["selected_ids"], "rejected_ids": doc["rejected_ids"],
        "document_titles": doc["document_titles"], "cache_reused": doc["cache_reused"],
        "reindex_ids_match": doc["reindex_ids_match"], "chunks_default": doc["chunks_default"],
        "chunks_500_100": doc["chunks_500_100"], "top_k_2": doc["top_k_2"], "top_k_5": doc["top_k_5"],
    }
    for name in ["unknown", "collaboration", "featuring", "no_match"]:
        item = service.get(name)
        if item:
            value[name] = {k: item[k] for k in ["song_id", "question", "condition", "answer", "elapsed_seconds", "notice"] if k in item}
            if "matches" in item:
                value[name]["matching_song_ids"] = [v["song_id"] for v in item["matches"]]
    write("증빙/과거실행검증요약.json", json.dumps(value, ensure_ascii=False, indent=2))


def build_validation(s):
    requirements = table(["요구사항", "판정", "확인 대상 및 증빙"], [
        (row[0], row[4], row[5]) for row in FUNCTIONS
    ])
    scopes = {
        "test_albums": "수록 앨범·앨범 발매일·출처 구분·동명이인/다른 앨범 거절",
        "test_covers": "공식 카탈로그 커버·앨범/아티스트 ID 대조·기본 음표 이미지",
        "test_music_catalog": "Apple 보조 수집·다음 50곡·동일 제목 중복·라이브 버전·실패 보존",
        "test_song_links": "직접 영상·코드 진행 링크·검색 페이지 제외·비활성 버튼 비표시",
        "test_answers": "근거 ID·실제 인용·문서 범위·확인 불가·날짜 상충·그래프 구조",
        "test_app": "대화 분리·결과 이동·키/색인 없음·내부 위키 팝업·배경 전환",
        "test_artist_directory": "전체 페이지·중복·동명이인·실패 보존·대표 이미지·선정 범위",
        "test_artist_wikipedia": "19개 문서 연결·언어 링크·오프라인 캐시·한국어 짧은 문서·공동 명의",
        "test_catalog": "곡 병합·피처링·수집 커서·실패 보존·대표 이미지·지연 색인",
        "test_chart_catalog": "100위 카드·곡 상세·기간 집계·날짜·메타데이터 정확 매칭",
        "test_chart_week_visibility": "확인 순위 주만 노출·미확인 전부 제외·혼합 기록 표시",
        "test_charts": "제목/아티스트 매칭·라이브 구분·재진입·통계·질문 라우팅",
        "test_curation": "주 장르 검토 목록·제외 아티스트·오래된 데이터 재노출 방지",
        "test_discovery": "한영·혼용·부분 이름 동일 결과·역할·모호성·복합 조건",
        "test_domain": "정규화·공동 주 아티스트·날짜 누락·곡 ID·출처·최소 수",
        "test_localization": "한국어 번역 캐시·원문 보존·부적절한 결과 거절",
        "test_questions": "한영 판별·자모/자음 차단·의미 검사·약어 허용",
        "test_rag_preparation": "실제 임시 Chroma upsert·중복 방지·청킹 변경·캐시·필수 검색어",
    }
    tests = table(["테스트 모듈", "건수", "결과", "검증 범위"], [
        (name, count, "통과", scopes.get(name, "현재 테스트 소스 참조")) for name, count in s["test_modules"].items()
    ])
    snapshots = table(["지표", "현재 값", "해석"], [
        ("전체 곡 / 고유 ID", f"{s['raw_songs']} / {s['raw_unique_ids']}", "원본 보관 데이터 포함"),
        ("공개 곡 / 출처 URL", f"{s['public_songs']} / {s['public_with_source']}", "검토한 아티스트의 주·피처링 참여곡"),
        ("설명 있는 곡: 전체 / 공개", f"{s['raw_with_description']} / {s['public_with_description']}", "설명 없는 항목은 안내 문구 사용"),
        ("피처링 필드 있는 곡: 전체 / 공개", f"{s['raw_featured']} / {s['public_featured']}", "대상 아티스트 본인의 역할 수와 다른 지표"),
        ("song_meta / music_docs", f"{s['collections']['song_meta']} / {s['collections']['music_docs']}", "서로 다른 저장 단위"),
        ("현재 텍스트=저장 텍스트: 전체 / 공개", f"{s['raw_index_text_matches']} / {s['public_index_text_matches']}", "DB get 결과와 index_record 문서를 직접 대조"),
        ("문서 청크 출처", json.dumps(s["document_source_types"], ensure_ascii=False), "Genius 자체 자료는 메타데이터와 동일 출처"),
        ("아티스트 소개 캐시 / 한국어 가능", f"{sum(p['cached'] for p in s['artist_profiles'])} / {sum(p['korean_available'] for p in s['artist_profiles'])}", "19개 명의, 고유 문서는 18개"),
        ("HOT 100 주간 / 순위 행", f"{s['charts'].get('chart_weeks')} / {s['charts'].get('entry_count')}", "제3자 아카이브의 현재 로컬 적재 값"),
        ("HOT 100 정확 매칭", s["charts"].get("matched_songs"), "보관 전체 곡 기준. 미매칭은 미진입 증거가 아님"),
    ])
    write("03_검증결과.md", f"""
# 검증 결과

프로젝트: **{PROJECT}** · 점검일: {DATE}  
현재 실행 환경: Windows / Python {s['python']} / 프로젝트 `.venv`.

## 1. 검증 범위와 결과 요약

- 오늘 다시 실행한 Python 자동 테스트: **{s['python_tests']}개 통과**, {s['python_seconds']}초.
- JavaScript 자동완성 테스트: **{s['javascript_tests']}개 통과**. 합계 **{s['python_tests'] + s['javascript_tests']}개**.
- `python -m pip check`: **No broken requirements found.**
- 현재 데이터·Chroma 저장 텍스트·차트 DB·위키 소개 캐시를 직접 조회했다. 외부 API/LLM을 오늘 새로 호출하지 않았다.
- 실제 GMS·위키 답변과 청킹/Top-k 비교는 2026-10-21/22의 기존 실행 증거를 인용한다. 이를 오늘 재실행한 결과와 구분한다.
- 자동 테스트의 LLM/API는 대부분 테스트용 대체 구현이다. 임시 Chroma 저장·검색은 실제 라이브러리를 사용한다.
- 실제 교육생과의 상호 점검은 미수행이다. 공식 셀프 체크리스트는 미수령으로 사용자 요청에 따라 작성에서 제외했다.

## 2. 요구사항 대조표

{requirements}

상세 기준과 비기능 요구사항은 [01_요구사항정의서.md](01_요구사항정의서.md)를 함께 본다.
필수 구현의 대표 검증 결과이며, 모든 자연어 질문의 정답률이나 모든 곡의 외부 문서 확보를 보장하지 않는다.

## 3. 현재 데이터와 색인 대조

{snapshots}

증빙: [현재상태.json](증빙/현재상태.json). 이 파일의 `checked_at`이 이번 데이터 집계 시각이다.
과거 `data/processed/index_report.json`은 292건 시점의 기록이므로 현재 {s['raw_songs']}건 증거로 재사용하지 않고 DB를 직접 대조했다.
공개 범위 {s['public_songs']}곡과 보관 메타데이터 {s['raw_songs']}건이 다른 이유는 미선정 아티스트 데이터를 삭제하지 않고 검색에서 제외하기 때문이다.

## 4. 자동 테스트 결과표

{tests}

| 추가 검사 | 결과 | 증빙 |
|---|---|---|
| JS 단일 글자·한영 별칭·초기 전체 명단·삭제 복원·없는 검색어·결과 수 제한 없음 | {s['javascript_tests']}개 통과 | [javascript-tests.log](증빙/javascript-tests.log) |
| 의존성 무결성 | 통과 | [dependencies.log](증빙/dependencies.log) |
| 실제 키 문자열과 제외 파일의 소스 압축본 포함 여부 | 소스 묶음 생성 시 자동 검사 | [소스파일목록.json](증빙/소스파일목록.json) |

Python 테스트별 이름·클래스·결과는 [python-tests.log](증빙/python-tests.log)와 현재상태 JSON에 모두 포함했다.
Streamlit의 테스트 실행 문맥 경고는 로그에 남아 있으나 최종 테스트 판정은 OK다.

## 5. 명세서 4장에 따른 시나리오 검증

| 명세서 항목 | 수행 내용 | 결과 / 제한 |
|---|---|---|
| 4.1 데이터와 색인 | 현재 {s['raw_songs']}개 ID와 저장 문서 직접 대조; 임시 DB 재색인 중복 테스트 | 현재 전체 텍스트 일치. 실제 205건 두 번 재색인은 과거 실행 기록 |
| 4.2 검색어·선별·수집 | Brown Sugar 질문 3검색어, 7후보→3선별/4제외 | 과거 실제 API 실행; 선택 곡 자체 문서 별도 포함 |
| 4.2 캐시·청킹 변경 | 같은 질문 캐시 재사용, 1000/200→12청크, 500/100→25청크 | 과거 실제 기록 및 현재 단위 테스트 |
| 4.3 근거 수 비교 | Top-k 2/5에서 근거 목록 2/5 확인 | 과거 대표 1건, 품질 최적값 확정 아님 |
| 4.3 그래프·주장 근거 | retrieve/generate 두 업무 노드; 유효 인용만 표시 | 현재 그래프·자동 테스트 |
| 4.3 확인 불가 | 녹음실 온도 질문→확인 불가·근거 없음 | 과거 실제 GMS 결과 + 현재 자동 테스트 |
| 4.4 UI·특화 기능 | 곡별 대화·협업 가이드·조건 결과→대화 이동 | AppTest 및 기존 브라우저 캡처 |
| 4.4 안내 | 키/색인 누락·검색 없음·언어별 대기/무의미 입력 | 현재 자동 테스트 |
| 4.5 심화 | F2013 일부 컴포넌트만; F2014/15 미선택; F2016 완료 선언하지 않음 | 공식 심화 전체 통과로 기재하지 않음 |
| 4.6 RAG 전후 비교 | 동일 5개 질문에 대한 비RAG/RAG 쌍 비교 | 미수행 |
| 4.7 비기능 | 캐시·환경변수·모듈 분리·예외 안내 점검 | 장시간 부하·재배포 권한 최종 확인은 미완료 |

실제 API 실행 요약은 [과거실행검증요약.json](증빙/과거실행검증요약.json)에 별도 보관했다.
예: Be Here의 주 아티스트 Raphael Saadiq, D’Angelo 피처링·작사/작곡, 프로듀서 Raphael Saadiq를 역할별로 제시했다.
구조화된 출처를 넘어 추가 역할·제작 의도를 단정하지 않았다.

## 6. 실행 화면 증빙

아래는 2026-10-21/22에 실제 브라우저에서 저장한 화면이다. 캡처 당시 곡/색인 수는 현재 집계와 다를 수 있다.

### 홈 자동완성과 선정 범위

![19개 명의 기본 자동완성](../docs/screenshots/home-all-artist-suggestions.png)

### 항목 선택·앨범 배경·곡 정보

![곡 상세](../docs/screenshots/neo-soul-song-detail.png)

### 답변 및 실제 인용 근거 / 한영 답변

![영어 답변과 근거](../docs/screenshots/english-answer.png)

### 무의미 입력 안내

![한영 무의미 입력 차단](../docs/screenshots/invalid-input-ko-en.png)

### 조건 탐색

![부분 이름 조건 탐색](../docs/screenshots/discovery-partial-badu.png)

### 외부 자료의 내부 조회

![Bilal 위키백과 팝업](../docs/screenshots/artist-wikipedia-dialog.png)

### 차트 구간별 실제 데이터

![HOT 100 기간 집계](../docs/screenshots/hot100-period-data.png)

### 대화 종료 후 공통 탐색 배경

![네오 소울 공통 블러 배경](../docs/screenshots/neo-soul-explore-background.png)

## 7. 상호 체크리스트 — 점검용 항목과 현재 상태

**실제 점검자·일시·주고받은 결과가 제공되지 않아 모든 사람 점검 결과는 미확인이다.** 아래는 점검을 받을 항목이지 완료 확인서가 아니다.
자동 테스트 통과를 옆 교육생의 확인으로 대체하지 않는다.

| 번호 | 교육생에게 확인받을 항목 | 재현 방법 | 현재 상호 점검 결과 |
|---|---|---|---|
| P01 | 데이터·색인 100건 이상 | 상태/스냅샷과 ID 수 확인 | 미수행 |
| P02 | 재색인 중복 방지 | index 2회 전후 수 비교 | 미수행 |
| P03 | 검색어·선별 문서·제외 문서 | documents 명령 기록 확인 | 미수행 |
| P04 | 청킹·Top-k 설정 변경 | 같은 곡/질문에서 결과 비교 | 미수행 |
| P05 | 주장 번호와 실제 근거 일치 | 답변/근거 패널의 제목·링크 대조 | 미수행 |
| P06 | 모르는 내용 확인 불가 | 근거 없는 질문 입력 | 미수행 |
| P07 | 곡별 대화 분리 | 2곡 전환 후 복귀 | 미수행 |
| P08 | 협업 역할 구분 | Be Here 협업 가이드 확인 | 미수행 |
| P09 | 자연어 조건 탐색·대화 연결 | Method Man 피처링 검색→카드 선택 | 미수행 |
| P10 | 키/색인/검색 없음 안내 | 별도 복제 환경에서 설정 누락 확인 | 미수행 |
| P11 | 신규 기능 | 19개 자동완성·고정 사진·위키 팝업·주간 확인 기록 | 미수행 |

후속 기록에 필요한 정보: 점검자, 점검일, 대상 버전, 실제 결과, 발견 문제, 수정 후 재확인.
이번 문서는 상호 점검을 요청하거나 실제 다른 사람에게 메시지를 보내지 않았다.

## 8. 남은 확인 사항

공식 셀프 체크리스트는 미수령으로 제외했다. 수령 뒤 제공 양식에 맞춰 별도 제출해야 한다.
실제 상호 점검, Genius·차트의 재배포 이용 조건 최종 확인, 더 많은 질문의 사람 정확성 평가,
미선택 심화 및 장시간 부하 시험은 수행 완료로 표시하지 않는다.
""")


def build_readme(s):
    sources = """| 자료 | 사용 범위 | 출처·이용 조건 및 제출 처리 |
|---|---|---|
| Genius | 곡/아티스트·앨범·참여진·설명·이미지 주소 | [API 문서](https://docs.genius.com/), [이용 약관](https://genius.com/static/terms), [API 조건](https://genius.com/static/api-terms). 토큰 발급이 재배포 허가를 의미하지 않음. 약관 페이지 자동 확인 실패로 원문 저장/재배포 조건 최종 확인은 미완료. API 원본·DB·캐시와 실제 키는 압축본 제외. 가사 전문 스크래핑 없음 |
| 위키백과 | 곡 관련 문서, 아티스트 소개 | [Wikimedia 이용 조건](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use). 문서 URL·판본·기여자·이용 조건·번역 변경을 표시. 이미지 권리는 텍스트와 별개로 원문 파일 조건 확인 필요 |
| Billboard 제3자 아카이브 | HOT 100 주간 순위·날짜·곡명·아티스트 | [mhollingshead/billboard-hot-100](https://github.com/mhollingshead/billboard-hot-100). 공식 API가 아닌 공개 수집 자료. 고정 커밋 사용. 저장소 공개만으로 재배포 허가를 추정하지 않음. 원본·SQLite 제외 |
| 아티스트 선정 자료 | 대표 활동/음반에 따른 검색 명단 | neo_soul_core.json에 AllMusic·음반사 등 검토 출처와 편집적 선정 근거 기록. 원문 전체 복제 없음 |
| 로컬 디자인 | LP·공통 네오 소울 배경 | CSS 및 저장소 SVG로 구현, 외부 이미지 생성 서비스 사용 없음 |"""
    readme = f"""# {PROJECT}

**Neo Soul Music Notes** — 네오 소울 중심 아티스트의 곡·협업·배경을 근거와 함께 탐색하는 RAG 음악 지식 서비스.

작성 기준일: {DATE}. 프로젝트 표시 이름은 `{PROJECT}`이며 현재 로컬 작업 폴더는 `music_pjt`다.

## 제출 문서

| 산출물 | 위치 |
|---|---|
| 요구사항 정의서 | [01_요구사항정의서.md](제출산출물/01_요구사항정의서.md) |
| RAG 파이프라인 설계 | [02_RAG파이프라인설계문서.md](제출산출물/02_RAG파이프라인설계문서.md) |
| 검증 결과·요구사항 대조·상호 점검 상태 | [03_검증결과.md](제출산출물/03_검증결과.md) |
| 구현 소스 안내·실제 코드 압축본 | [04_구현소스코드.md](제출산출물/04_구현소스코드.md) |
| 공식 셀프 체크리스트 | 미수령. 사용자 요청으로 이번 작성에서 제외 |
| README | 이 파일 및 제출산출물/README.md |

## 현재 기능과 데이터

- 검토한 18개 아티스트와 D’Angelo and the Vanguard 공동 명의를 합쳐 **19개 검색 명의**. 전 세계의 완전한 명단이 아니다.
- 전체 보관 {s['raw_songs']}곡 중 공개 탐색 {s['public_songs']}곡. song_meta {s['collections']['song_meta']}건, music_docs {s['collections']['music_docs']}청크.
- 필수 F2001–F2012: 메타데이터 색인, 검색어 추출, 위키 후보 선별·수집·별도 색인, 근거 병합,
  LangGraph retrieve/generate, 인용 검증, 곡별 대화, 협업 가이드, 조건 탐색, 상태·오류 안내.
- 한영·별칭·부분 이름 검색, 빈 입력의 19개 자동완성, 언어별 답변과 대기 문구, 자모/자음 나열 입력 차단.
- 앨범 커버는 곡과 대화에만 적용. 탐색에는 공통 블러 배경, 홈에는 회전 LP 디자인.
- 아티스트 대표 사진 고정, 위키백과 한국어 소개 내부 팝업·원문·판본·저장일.
- HOT 100 발매 후 12/6/3/1주 조회, 구간별 통계·주간 전체 곡 커버 카드와 상세, 선택 곡 확인 순위 주만 표시.
- 공식 심화 F2013–F2016은 완료로 선언하지 않는다. 프론트엔드 일부 요소는 구현했지만 별도 API 서버 분리·MMR·비RAG/RAG 5문항 비교·PDF 등 다중 문서 RAG 비교는 미구현/미수행이다.

## 실행 환경

Python 3.10+ 설계, 이번 검증은 Python {s['python']}에서 수행했다. `requirements.txt`의 지정 버전을 설치한다.
Windows에서는 Python 3.12 사용을 권장한다. Node.js는 JavaScript 테스트용이며 앱 구동에는 필요하지 않다.
서버 바인딩은 `.streamlit/config.toml`의 `127.0.0.1`이다.

### Git Bash에서 초기 설치

```bash
cd "/c/Users/SSAFY/Desktop/music_pjt"
python -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Windows PowerShell에서는 활성화 명령을 ` .\\.venv\\Scripts\\Activate.ps1`로 바꾸거나,
활성화 없이 `.\\.venv\\Scripts\\python.exe`로 아래 명령의 python을 대체한다.
다른 위치/이름으로 압축을 풀었다면 그 프로젝트 폴더에서 실행한다.

### 환경변수

`.env` 파일을 편집해 값을 입력한다. 실제 값은 문서·채팅·커밋에 넣지 않는다.

```dotenv
GENIUS_ACCESS_TOKEN=
GMS_KEY=
WIKIMEDIA_CONTACT=
OPENAI_BASE_URL=https://gms.ssafy.io/gmsapi/api.openai.com/v1
OPENAI_API_KEY=
```

`GENIUS_ACCESS_TOKEN`은 Genius access token, `GMS_KEY`는 별도의 SSAFY GMS 키다.
`WIKIMEDIA_CONTACT`에는 연락 이메일 또는 공개 프로젝트 URL을 넣는다. 요청 User-Agent에 포함된다.
기본 `config.json`은 GMS `gpt-4.1-mini`/`text-embedding-3-small`을 사용한다.
직접 OpenAI를 쓰려면 llm_provider를 openai로 바꾸고 OPENAI_API_KEY를 설정한다.
Genius 키를 LLM 키로 대신 사용하지 않는다.

### 새 환경에서 데이터 수집과 색인

소스 압축본에는 실제 키·수집 데이터·Vector DB가 없다. 압축을 풀었다고 기존 곡이 자동 복원되지는 않는다.
다음 명령을 **순서대로** 실행한다. 외부 서비스 권한·연결·GMS 크레딧이 필요하다.

```bash
python -m music_domain collect --artist-id 2270 412248
python -m music_domain validate
python -m music_domain index
python -m music_domain status
python -m music_domain charts-sync
python -m streamlit run app.py
```

브라우저에서 [로컬 사이트](http://localhost:8501)를 연다. charts-sync는 HOT 100을 사용할 때 필요한 별도 준비 단계다.
이미 이 PC의 data 폴더가 준비된 상태라면 재수집하지 않고 Streamlit 실행 명령만 사용해도 된다.

`collect`는 D’Angelo와 Vanguard의 주/피처링 참여곡을 병합한다.
다른 검토 아티스트는 홈 검색/전체 목록에서 선택해 Genius 확인 후 첫 최대 50곡을 수집한다.
추가 페이지는 해당 아티스트의 곡 목록에서 수집한다. 등록 대상은 검토 명단으로 제한한다.
API 접근이 제한되면 사용 권한이 있는 Genius 상세 JSON을 `python -m music_domain import "파일.json"`으로 가져온 뒤 색인할 수 있다.
모든 곡의 위키 문서는 미리 만들지 않으며, 대화 질문에서 필요 문서를 선별·수집한다.

### 대표 CLI 재현

```bash
python -m music_domain documents --song-id genius:32841 --question "Brown Sugar의 제작 배경과 참여진을 알려줘"
python -m music_domain ask --song-id genius:32841 --question "이 곡의 프로듀서는 누구야?"
python -m music_domain ask --song-id genius:32841 --question "녹음실 온도는 몇 도였어?" --skip-collect
python -m music_domain discover "Method Man이 피처링으로 참여한 곡"
python -m music_domain charts --song-id genius:32841 --question "HOT 100 최고 순위를 알려줘"
python -m music_domain graph
```

재색인 중복 검증: `python -m music_domain verify-index`. 전체 곡 설명 번역: `python -m music_domain localize`.
두 명령 모두 캐시를 활용하지만 미준비 데이터에는 임베딩/번역 비용이 발생할 수 있다.

## 화면 사용법

1. 홈에서 19개 연관 아티스트 중 선택하거나 한글/영문 이름을 입력한다.
2. 곡 목록에서 주/피처링 참여 범위를 선택하고 곡·앨범을 검색한다.
3. ‘이 곡으로 대화하기’를 선택해 질문하거나 협업 가이드를 요청한다.
4. ‘답변에 사용한 근거’에서 실제 인용 문서의 제목·URL·본문을 확인한다.
5. ‘조건 탐색’에서 인물 역할/연도/앨범 조건으로 곡을 찾고 대화로 이동한다.
6. 아티스트 소개 버튼은 외부 분류 사이트 대신 내부 위키백과 팝업을 연다.
7. HOT 100 패널을 열면 발매 구간을 고르고 당시 주간 전체 차트와 상세를 볼 수 있다.

기록 미확인은 ‘차트에 진입한 적 없음’을 뜻하지 않는다. 주간 기록 목록은 선택 곡의 확인 순위가 있는 주만 표시한다.

## 설정과 구조

| 항목 | 값 |
|---|---|
| 컬렉션 | song_meta / music_docs |
| 청킹 | 1000자 / 200자 중복 |
| 근거 수 | Top-k 5 |
| 그래프 | retrieve → generate |
| 검색어/선별 | 최대 3검색어 / 최대 4문서 |
| 키 저장 | 환경변수 또는 .env |

```text
app.py                        Streamlit 진입점
music_domain/                 수집·도메인·RAG·서비스·UI
music_domain/assets/          자동완성·LP·블러 배경
tests/                        Python/JavaScript 자동 테스트
config.json                   비밀값 없는 설정
neo_soul_core.json            검토 명단과 선정 근거
neo_soul_directory.json       원본 분류 후보·확인된 위키 ID
scripts/build_submission.py   현재 상태 대조·제출 문서/소스 묶음 생성
제출산출물/                    제출 문서·검증 증빙·소스 압축본
```

## 검증

```bash
python -m unittest discover -s tests -v
node --test tests/test_artist_search.mjs
python -m pip check
```

{DATE} 결과: Python **{s['python_tests']}개**, JavaScript **{s['javascript_tests']}개** 통과, 의존성 충돌 없음.
API/LLM 대체 테스트와 과거 실제 GMS 실행을 구분한 결과표·로그를 제출 문서에 포함했다.
데이터가 없는 새 환경에서는 로컬 데이터 기반 통합 테스트 전에 위의 수집·색인을 먼저 수행한다.
현재 검증 건수는 이 PC의 준비된 데이터와 지정 버전에 대한 결과다.

## 데이터 출처와 이용 조건

{sources}

HOT 100 로컬 스냅샷은 `{s['charts'].get('commit', '')}` 커밋의 {s['charts'].get('first_date')}–{s['charts'].get('last_date')} 자료다.
{s['charts'].get('chart_weeks')}주·{s['charts'].get('entry_count')}개 순위이며 13개 주에 일부 순위 누락이 있다.
최신 Billboard 공식 데이터 제공이나 Luminate 계약 데이터라고 표시하지 않는다.

## 제한과 남은 작업

- 독립된 외부 문서가 없는 곡이나 설명 없는 곡은 답변 범위가 제한된다.
- 곡과 동명 음반·리믹스·라이브·발매일 상충은 구분한다. 근거 인용이 있어도 모든 자연어 주장의 진실성을 보장하지 않는다.
- 공식 셀프 체크리스트는 아직 수령하지 않아 제외했다. 실제 교육생 상호 점검은 미수행으로 기록했다.
- 심화 전체 완료·공개 배포 권리·장시간 동시 부하 검증을 완료했다고 주장하지 않는다.
- .env, .venv, data의 API 원본/DB/번역·임베딩 캐시는 Git/소스 압축본에 포함하지 않는다.
"""
    target = ROOT / "README.md"
    backup = ROOT / "docs/README_이전구현기록.md"
    if target.exists() and not backup.exists():
        shutil.copyfile(target, backup)
    target.write_text(readme, encoding="utf-8")
    # 제출 폴더의 독립 README는 루트 기준 상대 링크를 맞춥니다.
    write("README.md", readme.replace("](제출산출물/", "]("))


def build_source_guide(s):
    groups = [
        ("진입점/설정", "app.py, config.json, requirements.txt, .env.example, .streamlit/config.toml", "Streamlit 실행·의존성·환경변수 예시·안내 설정"),
        ("수집/정규화", "genius.py, domain.py, catalog.py, __main__.py", "Genius 조회·주/피처링 수집·곡 ID 병합·검증·색인 CLI"),
        ("선정 범위", "curation.py, artist_directory.py, neo_soul_core.json, neo_soul_directory.json", "검토한 19개 명의만 공개, 위키 ID/별칭/고정 사진"),
        ("RAG 저장소", "llm.py, store.py, documents.py", "GMS 임베딩·캐시·두 Chroma 컬렉션·외부 문서 준비"),
        ("그래프/프롬프트", "pipeline.py, prompts.py", "retrieve/generate·주장과 근거 검증·세 필수 프롬프트"),
        ("서비스", "service.py, discovery.py, questions.py, localization.py", "협업·조건 탐색·한영·입력 검사·설명 번역"),
        ("음악/차트 UI", "catalog_ui.py, charts_ui.py, presentation.py", "선택·대화 연결·커버/공통 배경·차트 상세"),
        ("차트", "charts.py, chart_catalog.py, chart_aliases.json", "원본 적재·SQLite 집계·정확 매칭·구간별 기록"),
        ("홈/위키 UI", "home_ui.py, artist_search.py, artist_wikipedia.py, artist_wikipedia_ui.py, assets/", "자동완성·회전 LP·내부 위키백과 소개"),
        ("검증/문서", "tests/, scripts/build_submission.py", "회귀 테스트·현재 상태 스냅샷·문서와 안전한 소스 묶음"),
    ]
    write("04_구현소스코드.md", f"""
# 구현 소스코드 제출 안내

프로젝트: **{PROJECT}** · 기준일: {DATE}.

## 1. 실제 구현 코드

이 문서는 구현 소스를 대체하는 설명문이 아니다. 실제 코드는 프로젝트 루트의 `app.py`, `music_domain/`, `tests/`에 있으며,
별도로 **[04_구현소스코드.zip](04_구현소스코드.zip)**에 코드·설정 예시·문서·검증 증빙을 묶었다.
압축본의 상대 경로는 소스 루트 기준이다. 다른 폴더에 풀어서 실행할 수 있으며 데이터 준비는 README 순서를 따른다.
가상환경이나 API 원본·Chroma DB를 복사하지 않으므로 압축만 풀면 기존 데이터를 그대로 보는 형태는 아니다.

## 2. 모듈별 역할

{table(['영역', '실제 파일(별도 표시 없으면 music_domain 아래)', '역할'], groups)}

## 3. 데이터 수집·색인 스크립트

```bash
python -m music_domain collect --artist-id 2270 412248
python -m music_domain validate
python -m music_domain index
python -m music_domain verify-index
python -m music_domain documents --song-id genius:32841 --question "제작 배경과 참여진을 알려줘"
python -m music_domain graph
```

`collect`/`import`는 ID로 병합하고 기존 곡을 보존한다. API 단계가 실패하면 수집 커서를 완료 상태로 넘기지 않는다.
`index`는 같은 ID에 upsert하며 저장 텍스트를 대조한다. `verify-index`는 두 번의 결과가 같은지 확인한다.
`documents`는 검색어 추출→후보 선별→원문→청킹→music_docs 색인 순서다.
이미 준비한 캐시는 재사용하며 외부 API/임베딩/번역 권한과 비용은 각 서비스 설정에 따른다.

## 4. 심화 및 추가 기능 코드 구분

F2013의 일부 요소인 HTML/CSS/JavaScript 자동완성은 assets/artist_search.js에 있지만,
전체 프론트엔드/서버 분리 과제를 완료했다고 표시하지 않는다.
F2014 MMR, F2015 5문항 비RAG 비교, F2016 독립 다중 문서 비교 코드는 이번 구현에 추가하지 않았다.
협업 가이드·조건 탐색·한영·차트·위키 소개·고정 이미지·LP/배경은 실제 구현한 프로젝트 기능으로 구분한다.

## 5. 제출 제외 및 무결성

실제 `.env`, 비밀값, `.git`, `.venv`, `__pycache__`, API 원본, 가사 전문, Chroma DB,
임베딩/번역 캐시, 차트 원본·SQLite는 포함하지 않는다. `.env.example`은 빈 항목 예시만 포함한다.
교육용 원본 요구사항 PDF도 코드 압축본에 복사하지 않는다.
파일은 허용 목록으로만 수집하고, 현재 환경에 설정된 실제 API 키 문자열이 포함되면 압축 생성을 중단한다.
압축 후 파일명·SHA-256과 제외 항목 검사를 [소스파일목록.json](증빙/소스파일목록.json)에 남긴다.
키 검사는 제출 파일 범위에 대한 점검이며 과거 Git 이력 감사나 일반적인 보안 취약점 진단은 아니다.

## 6. 재현에 필요한 설정

Python {s['python']}에서 `requirements.txt`를 설치한 뒤 `.env.example`을 `.env`로 복사해 Genius/GMS 키와 Wikimedia 연락처를 채운다.
처음 실행하는 환경은 README의 수집→색인→차트 준비→Streamlit 실행을 따른다.
테스트는 `python -m unittest discover -s tests -v`, JS는 `node --test tests/test_artist_search.mjs`다.
테스트용 가짜 API/벡터를 실제 서비스 데이터로 저장하지 않는다.
""")


def package_sources():
    roots = ["app.py", "README.md", "AGENTS.md", "requirements.txt", "config.json", ".env.example", ".gitignore",
             "artist_aliases.json", "chart_aliases.json", "neo_soul_artists.json", "neo_soul_core.json", "neo_soul_directory.json"]
    files = [ROOT / name for name in roots]
    for folder in ["music_domain", "tests", "scripts", ".streamlit"]:
        files.extend(p for p in (ROOT / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
    files.extend(OUT.glob("*.md"))
    files.extend(p for p in EVIDENCE.iterdir() if p.is_file() and p.name != "소스파일목록.json")
    for name in ["home-all-artist-suggestions.png", "neo-soul-song-detail.png", "english-answer.png", "invalid-input-ko-en.png",
                 "discovery-partial-badu.png", "artist-wikipedia-dialog.png", "hot100-period-data.png", "neo-soul-explore-background.png"]:
        files.append(ROOT / "docs/screenshots" / name)
    files = sorted(set(files))
    secrets = []
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            key, _, value = line.partition("=")
            if key.strip() in {"GENIUS_ACCESS_TOKEN", "GMS_KEY", "OPENAI_API_KEY"} and len(value.strip().strip('"\'')) >= 12:
                secrets.append(value.strip().strip('"\'').encode())
    for path in files:
        relative = path.relative_to(ROOT)
        if any(part in {".git", ".venv", "data", "__pycache__"} for part in relative.parts) or path.name == ".env":
            raise RuntimeError("제출 제외 파일이 허용 목록에 들어왔습니다.")
        content = path.read_bytes()
        if any(secret in content for secret in secrets):
            raise RuntimeError("실제 비밀값이 포함된 제출 파일이 감지되어 압축 생성을 중단했습니다.")
    manifest = {"checked_at": datetime.now(timezone(timedelta(hours=9))).isoformat(),
                "secret_values_checked": len(secrets), "secret_matches": 0, "excluded_paths_present": False,
                "files": [{"path": p.relative_to(ROOT).as_posix(), "bytes": p.stat().st_size,
                           "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in files]}
    write("증빙/소스파일목록.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    files.append(EVIDENCE / "소스파일목록.json")
    target = OUT / "04_구현소스코드.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() is not None or len(archive.namelist()) != len(files):
            raise RuntimeError("소스 압축본 무결성 검사에 실패했습니다.")
    return len(files), target.stat().st_size


def build_index(s):
    write("00_산출물안내.md", f"""
# AI Core Project 2회차 제출 산출물

프로젝트: **{PROJECT}** · 작성일: {DATE}.

| 번호 | 요청 산출물 | 파일 | 상태 |
|---|---|---|---|
| 1 | 요구사항 정의서 | [01_요구사항정의서.md](01_요구사항정의서.md) | 작성 완료 |
| 2 | RAG 파이프라인 설계문서 | [02_RAG파이프라인설계문서.md](02_RAG파이프라인설계문서.md) | 작성 완료, 현재 필수 프롬프트 3개 전문 포함 |
| 3 | 검증 결과 | [03_검증결과.md](03_검증결과.md) | 자동 테스트·현재 데이터 대조·기존 실제 실행 증빙·상호 점검 미수행 상태 포함 |
| 4 | 구현 소스코드 | [04_구현소스코드.md](04_구현소스코드.md), [실제 소스 ZIP](04_구현소스코드.zip) | 현재 코드·수집·색인·RAG·추가 기능·테스트 포함 |
| 5 | 셀프 체크리스트 | 별도 파일을 만들지 않음 | 공식 양식 미수령, 사용자 요청에 따라 이번 범위 제외 |
| 6 | README.md | [README.md](README.md), [프로젝트 루트 README](../README.md) | 실행·주요 기능·데이터 준비·출처·이용 조건 |

현재 Python {s['python_tests']}개 + JavaScript {s['javascript_tests']}개 테스트 통과. 전체 저장 {s['raw_songs']}곡, 공개 범위 {s['public_songs']}곡.
동일 시점에 직접 읽은 DB/데이터 수와 로그는 [현재상태.json](증빙/현재상태.json)에 있다.

‘상호 체크리스트’는 검증 문서에 수행할 항목과 미수행 상태를 기록했다. 실제 교육생 확인을 받은 것으로 작성하지 않았다.
공식 심화 F2013–F2016의 전체 완료, 이용 조건 최종 확인, 공식 셀프 양식과 상호 점검 완료를 뜻하지 않는다.
제출 전에 지역·반·성명과 강사 초대/업로드 등 교육 과정의 별도 제출 요건은 실제 담당자가 확인한다.
GitLab 업로드나 압축본 외부 전송은 이번 작업에서 수행하지 않았다.

## 검토 순서

1. 요구사항 표와 선정 범위를 확인한다.
2. 설계 문서에서 두 컬렉션·청킹·프롬프트·Top-k 이유를 읽는다.
3. 검증 문서에서 오늘 자동 테스트와 과거 실제 실행 증거를 구분한다.
4. 코드 ZIP을 풀고 README 데이터 준비 절차로 실행한다.
5. 공식 셀프 양식을 받은 뒤 별도로 자체 점검하고 실제 상호 점검 결과를 추가한다.
""")


def main():
    OUT.mkdir(exist_ok=True)
    EVIDENCE.mkdir(exist_ok=True)
    s = snapshot()
    write("증빙/현재상태.json", json.dumps(s, ensure_ascii=False, indent=2))
    build_requirements(s)
    build_rag(s)
    historical_evidence()
    build_validation(s)
    build_readme(s)
    build_source_guide(s)
    build_index(s)
    count, size = package_sources()
    print(json.dumps({"documents": len(list(OUT.glob('*.md'))), "raw_songs": s["raw_songs"], "public_songs": s["public_songs"],
                      "collections": s["collections"], "python_tests": s["python_tests"], "javascript_tests": s["javascript_tests"],
                      "source_archive_files": count, "source_archive_bytes": size}, ensure_ascii=False))


if __name__ == "__main__":
    main()
