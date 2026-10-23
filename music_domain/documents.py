"""질문 기반 검색어 추출, 문서 선별, 원문 수집 및 외부 문서 청킹."""

import html
import json
import os
import re
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from . import prompts
from .domain import index_text
from .llm import ServiceError, digest
from .settings import ROOT, read_json, write_json
from .store import collection, upsert_records


def search_queries(song, question, llm, config):
    result = llm.chat_json(prompts.QUERY, {"song": song, "question": question})
    values = result.get("queries")
    if not isinstance(values, list) or any(not isinstance(q, str) for q in values):
        raise ServiceError("검색어 추출 응답 형식이 올바르지 않습니다.")
    own = f"{song['title']} {' '.join(a['name'] for a in song['primary_artists'])}"
    return list(dict.fromkeys([own] + [q.strip()[:150] for q in values if q.strip()]))[:config["max_search_queries"]]


class Wikipedia:
    def __init__(self, config):
        self.config = config
        self.last_request = 0.0
        self.contact = os.environ.get("WIKIMEDIA_CONTACT", "").strip()

    def get(self, lang, **params):
        if lang not in {"en", "ko"}:
            raise ServiceError("위키백과 언어 설정은 en 또는 ko를 사용하세요.")
        url = f"https://{lang}.wikipedia.org/w/api.php?" + urlencode({"action": "query", "format": "json", "formatversion": 2, **params})
        path = ROOT / "data/wiki_cache" / (digest(url) + ".json")
        if path.exists():
            return read_json(path)
        if not self.contact:
            raise ServiceError("위키백과 수집을 위해 .env에 WIKIMEDIA_CONTACT(연락 이메일 또는 프로젝트 URL)를 설정하세요.")
        for attempt in range(self.config["max_retries"] + 1):
            delay = max(0, self.config["request_interval_seconds"] - (time.monotonic() - self.last_request))
            time.sleep(delay)
            self.last_request = time.monotonic()
            request = Request(url, headers={"User-Agent": f"MusicKnowledgeProject/0.2 ({self.contact})"})
            try:
                with urlopen(request, timeout=self.config["request_timeout_seconds"]) as response:
                    data = json.load(response)
                if "error" in data:
                    raise ServiceError("위키백과가 요청을 처리하지 못했습니다.")
                write_json(path, data)
                return data
            except HTTPError as error:
                if error.code != 429 and error.code < 500:
                    raise ServiceError(f"위키백과 접근에 실패했습니다(HTTP {error.code}).") from None
                wait = error.headers.get("Retry-After", "") if error.headers else ""
                wait = int(wait) if wait.isdigit() else 2 ** attempt
            except (URLError, TimeoutError, OSError):
                wait = 2 ** attempt
            except (ValueError, KeyError):
                raise ServiceError("위키백과 응답을 해석하지 못했습니다.") from None
            if attempt < self.config["max_retries"]:
                time.sleep(min(wait, 60))
        raise ServiceError("위키백과 호출 재시도 한도를 초과했습니다.")

    def search(self, query):
        candidates = []
        for lang in self.config["wiki_languages"]:
            result = self.get(lang, list="search", srsearch=query,
                              srlimit=self.config["wiki_results_per_query"], srnamespace=0)
            for item in result.get("query", {}).get("search", []):
                candidates.append({
                    "id": f"wikipedia:{lang}:{item['pageid']}",
                    "page_id": item["pageid"], "language": lang, "title": item["title"],
                    "summary": html.unescape(re.sub(r"<[^>]+>", "", item.get("snippet", ""))),
                    "search_query": query,
                })
        return candidates

    def document(self, candidate):
        result = self.get(candidate["language"], pageids=candidate["page_id"],
                          prop="extracts|info|revisions", explaintext=1, inprop="url", rvprop="ids")
        pages = result.get("query", {}).get("pages", [])
        if not pages or pages[0].get("missing"):
            raise ServiceError("선별한 위키백과 문서를 찾을 수 없습니다.")
        page = pages[0]
        text = page.get("extract", "").strip()
        if not text:
            raise ServiceError("선별한 위키백과 문서에 수집 가능한 본문이 없습니다.")
        revisions = page.get("revisions") or [{}]
        return {"document_id": candidate["id"], "title": page["title"], "text": text,
                "source_url": page["fullurl"], "source_type": "wikipedia",
                "revision_id": str(revisions[0].get("revid", "")),
                "license": "CC BY-SA (원문 및 이용 조건 확인)",
                "search_query": candidate["search_query"], "language": candidate["language"]}


def self_document(song):
    # 항목 자체의 API 자료는 선별과 길이 규칙보다 우선합니다.
    # 별도 독립 문헌이 아니라 Genius 메타데이터를 문서화한 것임을 출처 종류로 밝힙니다.
    apple = song.get("source_type") == "apple_music"
    return {"document_id": f"apple-api:{song['apple_track_id']}" if apple else f"genius-api:{song['genius_id']}", "title": song["full_title"],
            "text": index_text(song), "source_url": song["source_url"],
            "source_type": "apple_api_document" if apple else "genius_api_document", "search_query": song["title"],
            "license": "Apple 공개 카탈로그 이용 조건 적용" if apple else "Genius 이용 조건 적용", "language": "mixed", "is_self": True}


def chunks(song, docs, config):
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    splitter = RecursiveCharacterTextSplitter(chunk_size=config["chunk_size"], chunk_overlap=config["chunk_overlap"])
    version = digest({"docs": docs, "size": config["chunk_size"], "overlap": config["chunk_overlap"]})[:16]
    records = []
    collected = datetime.now(timezone.utc).isoformat()
    for doc in docs:
        for i, text in enumerate(splitter.split_text(doc["text"])):
            records.append({
                "id": f"{song['song_id']}:{doc['document_id']}:{version}:{i}", "document": text,
                "metadata": {"song_id": song["song_id"], "document_id": doc["document_id"],
                             "title": doc["title"], "source_url": doc["source_url"],
                             "source_type": doc["source_type"], "chunk_index": i,
                             "search_query": doc["search_query"], "collected_at": collected,
                             "license": doc["license"], "revision_id": doc.get("revision_id", ""),
                             "is_self": bool(doc.get("is_self")), "version": version},
            })
    return records


def prepare_documents(song, question, config, llm, progress=None, source=None):
    def report(message):
        if progress:
            progress(message)

    key = digest([song, question, llm.endpoint, config["chat_model"],
                  config["wiki_languages"], config["wiki_results_per_query"],
                  config["max_search_queries"], config["max_selected_documents"], "document-pipeline-v1"])
    path = ROOT / "data/pipeline_cache" / (key + ".json")
    cache_hit = path.exists()
    if cache_hit:
        report("수집 캐시를 재사용합니다.")
        manifest = read_json(path)
    else:
        report("질문에서 외부 문서 검색어를 추출합니다.")
        queries = search_queries(song, question, llm, config)
        wiki = source or Wikipedia(config)
        candidates = {}
        warnings = []
        for query in queries:
            report(f"관련 문서를 검색합니다: {query}")
            try:
                for candidate in wiki.search(query):
                    candidates.setdefault(candidate["id"], candidate)
            except ServiceError as error:
                warnings.append(str(error))
        selected = []
        reason = "검색 후보 없음"
        if candidates:
            report("후보 문서의 제목과 요약을 선별합니다.")
            result = llm.chat_json(prompts.SELECT, {"song": song, "question": question,
                                                   "candidates": list(candidates.values())})
            ids = result.get("selected_ids")
            if not isinstance(ids, list) or any(not isinstance(i, str) or i not in candidates for i in ids):
                raise ServiceError("후보 선별 결과에 유효하지 않은 문서 ID가 있습니다.")
            selected = list(dict.fromkeys(ids))[:config["max_selected_documents"]]
            reason = str(result.get("reason", ""))[:1000]
        docs = [self_document(song)]
        fetched = []
        for candidate_id in selected:
            report(f"원문을 수집합니다: {candidates[candidate_id]['title']}")
            try:
                docs.append(wiki.document(candidates[candidate_id]))
                fetched.append(candidate_id)
            except ServiceError as error:
                warnings.append(str(error))
        manifest = {"song_id": song["song_id"], "queries": queries, "candidates": list(candidates.values()),
                    "selected_ids": selected, "fetched_ids": fetched,
                    "rejected_ids": [i for i in candidates if i not in selected],
                    "selection_reason": reason, "documents": docs, "warnings": list(dict.fromkeys(warnings))}
        # 부분 실패는 완료 캐시로 확정하지 않아 다음 요청에서 복구를 시도합니다.
        if not warnings:
            write_json(path, manifest)
    report("선별 문서를 청킹하고 별도 컬렉션에 색인합니다.")
    records = chunks(song, manifest["documents"], config)
    upsert_records(config, llm, config["documents_collection"], records, progress)
    # 새 청킹 설정의 데이터가 모두 저장된 뒤 해당 항목의 예전 버전만 정리합니다.
    current = {r["id"] for r in records}
    with collection(config, llm, config["documents_collection"]) as result:
        prior = result.get(where={"song_id": song["song_id"]}, include=["metadatas"])
        stale = [i for i in prior["ids"] if i not in current]
        if stale:
            result.delete(ids=stale)
    status = {**manifest, "cache_hit": cache_hit, "chunk_count": len(records),
              "chunk_ids": sorted(current), "chunk_size": config["chunk_size"],
              "chunk_overlap": config["chunk_overlap"]}
    write_json(ROOT / "data/documents" / (song["song_id"].replace(":", "_") + ".json"), status)
    report(f"문서 {len(manifest['documents'])}건, 청크 {len(records)}건 준비 완료")
    return status
