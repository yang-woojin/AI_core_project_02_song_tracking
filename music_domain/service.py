"""UI/CLI가 공통으로 사용하는 곡 질의 및 조건 탐색 기능."""

import time

from . import prompts
from .documents import prepare_documents
from .llm import LLM, ServiceError
from .pipeline import build_graph
from .settings import songs
from .domain import index_text
from .discovery import resolve_people, structured_people_search, participation_matches
from .store import collection, counts
from .questions import basic_question_valid, question_language, meaningful_question, invalid_answer, normalize_question


def song_by_id(song_id):
    result = next((s for s in songs() if s["song_id"] == song_id), None)
    if result is None:
        raise ServiceError("선택한 곡을 데이터셋에서 찾을 수 없습니다.")
    return result


def ask(song_id, question, config, history=None, progress=None, collect=True, llm=None):
    language = question_language(question)
    question = normalize_question(question)
    if not basic_question_valid(question):
        return invalid_answer(language)
    started = time.perf_counter()
    llm = llm or LLM(config)
    song = song_by_id(song_id)
    if not meaningful_question(question, llm, song=song, history=history):
        return invalid_answer(language)
    from .charts import is_chart_question, chart_answer
    if is_chart_question(question, history=history):
        result = chart_answer(song, question, config, language)
        result["elapsed_seconds"] = round(time.perf_counter() - started, 2)
        return result
    if counts(config)[config["metadata_collection"]] == 0:
        raise ServiceError("곡 색인이 없습니다. 먼저 index 명령을 실행하세요.")
    from .catalog import ensure_song_index
    ensure_song_index(song, config, llm)
    prepared = prepare_documents(song, question, config, llm, progress=progress) if collect else None
    graph = build_graph(config, llm, progress)
    result = graph.invoke({"song_id": song_id, "question": question, "history": history or [], "language": language})
    result["elapsed_seconds"] = round(time.perf_counter() - started, 2)
    result["warnings"] = prepared["warnings"] if prepared else []
    result["collection"] = {
        "titles": [d["title"] for d in prepared["documents"]],
        "cache_hit": prepared["cache_hit"], "chunk_count": prepared["chunk_count"],
    } if prepared else None
    return result


def discover(condition, config, llm=None):
    if not condition.strip() or len(condition) > 1000:
        raise ServiceError("탐색 조건은 1~1000자로 입력하세요.")
    from .curation import core_songs
    from .settings import ROOT
    catalog = {s["song_id"]: s for s in core_songs(songs(), ROOT)}
    resolved = resolve_people(condition, list(catalog.values()))
    exact = structured_people_search(resolved, list(catalog.values()))
    if exact is not None:
        return exact
    condition = resolved["condition"]
    llm = llm or LLM(config)
    vector = llm.embed([condition])[0]
    with collection(config, llm, config["metadata_collection"]) as meta:
        if not meta.count():
            raise ServiceError("조건 탐색을 위한 곡 색인이 없습니다.")
        found = meta.query(query_embeddings=[vector], n_results=min(40, meta.count()), include=["documents"])
    candidates = {song_id: document for song_id, document in zip(found["ids"][0], found["documents"][0]) if song_id in catalog}
    if resolved["people"]:
        # 벡터 상위 40개 밖에 있는 참여곡도 빠짐없이 후보로 확보합니다.
        candidates = {song_id: index_text(song) for song_id, song in catalog.items()
                      if participation_matches(song, resolved["people"])}
    result = llm.chat_json(prompts.DISCOVER, {"condition": condition,
                                            "candidates": [{"song_id": k, "text": v} for k, v in candidates.items()]})
    matches = result.get("matches")
    if not isinstance(matches, list):
        raise ServiceError("조건 탐색 응답 형식이 올바르지 않습니다.")
    accepted = []
    seen = set()
    for match in matches:
        if not isinstance(match, dict):
            continue
        song_id = match.get("song_id")
        quotes = match.get("quotes", [])
        if song_id not in candidates or song_id in seen or song_id not in catalog:
            continue
        if not isinstance(quotes, list) or not quotes or any(not isinstance(q, str) or not q.strip()
                                                              or q not in candidates[song_id] for q in quotes):
            continue
        seen.add(song_id)
        accepted.append({"song": catalog[song_id], "reason": str(match.get("reason", "")), "quotes": quotes})
    return accepted[:8]


COLLABORATION_QUESTION = (
    "이 곡의 협업 가이드를 작성해줘. 주 아티스트와 피처링 참여자, 작사·작곡 참여자, "
    "프로듀서를 구분하고 이 곡의 주요 참여자별 역할을 설명해줘. "
    "등록되지 않은 역할이나 제작 의도는 추측하지 말고 각 설명에 근거를 표시해줘."
)
