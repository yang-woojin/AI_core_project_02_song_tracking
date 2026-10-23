"""retrieve → generate 두 노드로 구성된 근거 기반 질의응답."""

import re
from typing import TypedDict

from . import prompts
from .llm import ServiceError, digest
from .store import collection, counts
from .questions import question_language


class RAGState(TypedDict, total=False):
    language: str
    song_id: str
    question: str
    history: list
    evidence: list
    answer: str
    sources: list
    notice: str


def retrieve(song_id, question, config, llm):
    if counts(config)[config["metadata_collection"]] == 0:
        raise ServiceError("곡 색인이 없습니다. 먼저 index 명령을 실행하세요.")
    with collection(config, llm, config["metadata_collection"]) as meta:
        result = meta.get(ids=[song_id], include=["documents", "metadatas"])
    if not result["ids"]:
        raise ServiceError("선택한 곡의 색인이 없습니다. 메타데이터를 다시 색인하세요.")
    evidence = [{"id": result["ids"][0], "text": result["documents"][0],
                 **result["metadatas"][0]}]
    external_count = counts(config)[config["documents_collection"]]
    if external_count and config["top_k"] > 1:
        query_vector = llm.embed([question])[0]
        with collection(config, llm, config["documents_collection"]) as docs:
            filtered = docs.get(where={"song_id": song_id}, include=[])
            if filtered["ids"]:
                result = docs.query(query_embeddings=[query_vector], where={"song_id": song_id},
                                    n_results=min(len(filtered["ids"]), max(config["top_k"] * 3, 10)),
                                    include=["documents", "metadatas", "distances"])
                for i, text, metadata in zip(result["ids"][0], result["documents"][0], result["metadatas"][0]):
                    evidence.append({"id": i, "text": text, **metadata})
    # 같은 본문은 메타데이터와 외부 자료 사이에서도 한 번만 제시합니다.
    unique = []
    seen = set()
    for item in evidence:
        signature = digest(re.sub(r"\s+", " ", item["text"]).strip())
        if signature in seen:
            continue
        seen.add(signature)
        unique.append({**item, "number": len(unique) + 1})
        if len(unique) >= config["top_k"]:
            break
    return unique


def render_answer(response, evidence, language="ko"):
    claims = response.get("claims")
    if not isinstance(claims, list):
        raise ServiceError("답변 형식이 올바르지 않습니다.")
    allowed = {e["number"] for e in evidence}
    used = set()
    lines = []
    rejected = False
    for claim in claims:
        if not isinstance(claim, dict):
            rejected = True
            continue
        text, ids = claim.get("text"), claim.get("evidence_ids")
        if (not isinstance(text, str) or not text.strip() or not isinstance(ids, list) or not ids
                or any(type(i) is not int or i not in allowed for i in ids)):
            rejected = True
            continue
        # 모델이 본문에 임의 번호를 삽입해도 서비스가 검증한 번호만 렌더링합니다.
        text = re.sub(r"\[(?:근거|Evidence)\s*\d+\]", "", text, flags=re.I).strip()
        ids = list(dict.fromkeys(ids))
        label = "Evidence" if language == "en" else "근거"
        lines.append(text + " " + " ".join(f"[{label} {i}]" for i in ids))
        used.update(ids)
    if response.get("unconfirmed") or rejected or not lines:
        if language == "en":
            lines.append("Information not supported by the provided sources has been omitted." if used
                         else "This cannot be verified from the provided sources.")
        else:
            lines.append("제공된 문서에서 확인되지 않는 내용은 답변에 포함하지 않았습니다." if used
                         else "제공된 문서에서 확인되지 않습니다.")
    sources = [e for e in evidence if e["number"] in used]
    return {"answer": "\n\n".join(lines), "sources": sources,
            "notice": "" if sources else ("No sources were cited in this answer." if language == "en" else "답변에 인용된 근거가 없습니다.")}


def release_records(question, evidence, language="ko"):
    """날짜 질문은 상충할 수 있는 기록을 합성하지 않고 출처별 원문으로 제시합니다."""
    if not re.search(r"발매일|발매\s*날짜|언제.*발매|발매.*언제|release date|when.*releas|releas.*when", question, re.I):
        return None
    lines, used = [], []
    title = evidence[0].get("title", "").casefold() if evidence else ""
    for item in evidence:
        if item["source_type"] in {"genius_metadata", "apple_music"}:
            provider = "Apple Music / iTunes" if item["source_type"] == "apple_music" else "Genius"
            match = re.search(r"^발매일: (.+)$", item["text"], re.M)
            if match and match.group(1) != "등록 정보 없음":
                lines.append(f"{provider} song metadata lists: {match.group(1)} [Evidence {item['number']}]" if language == "en"
                             else f"{provider} 곡 메타데이터의 발매 기록: {match.group(1)} [근거 {item['number']}]")
                used.append(item)
        elif item["source_type"] == "wikipedia":
            doc_title = item.get("title", "").casefold()
            if not (doc_title == title or (doc_title.startswith(title + " (") and "song" in doc_title)):
                continue
            sentences = re.split(r"(?<=[.!?])\s+|\n+", item["text"])
            matches = [s.strip() for s in sentences if re.search(r"\breleased?\b|발매", s, re.I)
                       and re.search(r"\b(?:19|20)\d{2}\b", s) and len(s) <= 500]
            if matches:
                # 영어 질문에는 한국어 문장을 자동으로 영어 원문처럼 제시하지 않습니다.
                if language == "en" and re.search(r"[가-힣]", matches[0]):
                    continue
                lines.append(f"Wikipedia song article (original wording):\n\n> {matches[0]} [Evidence {item['number']}]" if language == "en"
                             else f"위키백과 곡 문서의 발매 기록(원문):\n\n> {matches[0]} [근거 {item['number']}]")
                used.append(item)
    if not lines:
        return {"answer": "The song's release date cannot be verified from the provided sources." if language == "en" else "제공된 문서에서 곡의 발매일이 확인되지 않습니다.", "sources": [],
                "notice": "No sources were cited in this answer." if language == "en" else "답변에 인용된 근거가 없습니다."}
    note = "Source records are shown separately; song and album release dates are not combined into a single date." if language == "en" else "출처의 기록을 그대로 제시했습니다. 곡과 음반의 날짜를 합쳐 하나의 날짜로 확정하지 않습니다."
    return {"answer": "\n\n".join(lines) + "\n\n" + note,
            "sources": used, "notice": ""}


def build_graph(config, llm, progress=None):
    from langgraph.graph import END, START, StateGraph

    def retrieve_node(state):
        if progress:
            progress("선택 곡의 메타데이터와 관련 문서에서 근거를 검색합니다.")
        return {"evidence": retrieve(state["song_id"], state["question"], config, llm)}

    def generate_node(state):
        if progress:
            progress("검색된 근거만 사용해 답변을 생성합니다.")
        evidence = state["evidence"]
        language = state.get("language", question_language(state["question"]))
        dated = release_records(state["question"], evidence, language)
        if dated is not None:
            return dated
        response = llm.chat_json(prompts.ANSWER, {
            "selected_song": {"song_id": state["song_id"], "title": evidence[0].get("title"), "type": "song"},
            "question": state["question"],
            "response_language": language,
            "history": state.get("history", [])[-6:],
            "evidence": evidence,
        }) if evidence else {"claims": [], "unconfirmed": "근거 없음"}
        return render_answer(response, evidence, language)

    graph = StateGraph(RAGState)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("generate", generate_node)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", END)
    return graph.compile()
