r"""실행: .venv\Scripts\python.exe -m streamlit run app.py"""

import os
import html

import streamlit as st

from music_domain.llm import ServiceError, connection
from music_domain.service import COLLABORATION_QUESTION, ask, discover
from music_domain.settings import config, songs, ROOT
from music_domain.store import counts
from music_domain.localization import korean_description, translation_path, translate_descriptions
from music_domain.presentation import page_style, song_hero
from music_domain.questions import basic_question_valid, question_language, invalid_answer, THINKING_MESSAGES
from music_domain.charts_ui import render_chart_panel
from music_domain.catalog_ui import render_artists, render_library
from music_domain.home_ui import render_home
from music_domain.curation import core_songs
from music_domain.song_links import song_links_html


SOURCE_LABELS = {
    "apple_music": "곡 메타데이터 · Apple Music / iTunes",
    "apple_api_document": "Apple API 자료 · 동일 메타데이터 출처",
    "genius_metadata": "곡 메타데이터 · Genius",
    "genius_api_document": "Genius API 자료 · 동일 메타데이터 출처",
    "wikipedia": "외부 문서 · 위키백과",
    "billboard_archive": "차트 기록 · HOT 100 공개 아카이브 (비공식)",
}


def select_song(song_id):
    st.session_state["selected_song_id"] = song_id
    st.session_state["page"] = "곡과 대화"


def render_result(result):
    english = result.get("language") == "en"
    st.markdown(result["answer"])
    if result.get("notice"):
        st.info(result["notice"])
    if result.get("sources"):
        with st.expander("Sources used" if english else "답변에 사용한 근거", expanded=False):
            for source in result["sources"]:
                st.write(f"[{'Evidence' if english else '근거'} {source['number']}] {source['title']}")
                source_labels_en = {"genius_metadata": "Song metadata · Genius", "genius_api_document": "Genius API · same metadata source", "wikipedia": "External document · Wikipedia", "billboard_archive": "Chart records · third-party Hot 100 archive"}
                source_labels_en.update(apple_music="Song metadata · Apple Music / iTunes", apple_api_document="Apple API · same metadata source")
                st.caption((source_labels_en if english else SOURCE_LABELS).get(source["source_type"], source["source_type"]))
                st.link_button("View source" if english else "원문 보기", source["source_url"])
                st.caption("Original excerpt" if english else "원문 인용")
                st.text(source["text"])
    warnings = result.get("warnings", [])
    if warnings and english:
        st.warning("Some external sources could not be retrieved. This answer uses the available sources.")
    elif warnings:
        for warning in warnings:
            st.warning(warning)
    if not result.get("invalid_input"):
        st.caption(f"Response time: {result['elapsed_seconds']} s" if english else f"응답 시간 {result['elapsed_seconds']}초")


def main():
    st.set_page_config(page_title="Neo Soul · Music Notes", page_icon="🎵", layout="wide")
    try:
        settings = config()
        catalog = sorted(songs(), key=lambda song: song["title"].casefold()) if (ROOT / "data/processed/songs.json").exists() else []
        catalog = core_songs(catalog, ROOT)
    except Exception:
        st.error("데이터와 설정을 불러오지 못했습니다. 실행 경로와 설치 상태를 확인하세요.")
        return
    lookup = {s["song_id"]: s for s in catalog}
    st.session_state.setdefault("page", "홈")
    if "_artist_destination" in st.session_state:
        st.session_state["library_artist"] = st.session_state.pop("_artist_destination")
        st.session_state["page"] = "곡 목록"
    if st.session_state["page"] == "홈":
        render_home(settings, catalog)
        return
    try:
        stored = counts(settings)
    except Exception:
        st.error("곡 색인을 불러오지 못했습니다. 연결과 데이터 경로를 확인하세요.")
        return
    st.session_state.setdefault("conversations", {})
    if st.session_state.get("selected_song_id") not in lookup:
        st.session_state["selected_song_id"] = "genius:32841" if "genius:32841" in lookup else catalog[0]["song_id"] if catalog else None
    selected = lookup.get(st.session_state["selected_song_id"], {"song_id": None})
    if not catalog and st.session_state["page"] == "곡과 대화":
        st.session_state["page"] = "아티스트 탐색"
    st.markdown(page_style(selected if st.session_state["page"] == "곡과 대화" else None), unsafe_allow_html=True)
    st.markdown('<div class="music-brand">네오 소울 · 뮤직 노트</div>', unsafe_allow_html=True)
    ready = True
    try:
        connection(settings)
    except ServiceError as error:
        st.warning(str(error))
        ready = False
    if not stored[settings["metadata_collection"]]:
        st.warning("곡 색인이 없습니다. 터미널에서 python -m music_domain index를 실행하세요.")
        ready = False
    with st.sidebar:
        st.subheader("음악 라이브러리")
        st.caption("곡을 고르고, 그 안의 이야기를 발견하세요.")
        st.radio("화면", ["홈", "곡과 대화", "조건 탐색", "아티스트 탐색", "곡 목록"], key="page")
        st.divider()
        st.caption(f"곡 {len(catalog)}건 · 곡 색인 {stored[settings['metadata_collection']]}건")
        st.caption(f"관련 자료 청크 {stored[settings['documents_collection']]}건")
        contact_ready = bool(os.environ.get("WIKIMEDIA_CONTACT", "").strip())
        collect = st.checkbox("관련 위키백과 문서 수집", value=contact_ready, disabled=not contact_ready)
        if not contact_ready:
            st.caption("외부 문서 수집은 WIKIMEDIA_CONTACT 설정 후 사용할 수 있습니다.")
        st.caption("자료에 없는 사실과 제작 의도는 확인되지 않는다고 안내합니다.")
    if st.session_state["page"] != "곡과 대화":
        # 검색 위젯이 없는 화면에서도 현재 선택 곡은 세션에 보존합니다.
        st.session_state["selected_song_id"] = selected["song_id"]
    if st.session_state["page"] == "아티스트 탐색":
        render_artists(settings, catalog)
        return
    if st.session_state["page"] == "곡 목록":
        render_library(settings, catalog, select_song)
        return
    if st.session_state["page"] == "조건 탐색":
        st.subheader("찾고 싶은 곡의 조건을 적어주세요")
        st.caption("앨범, 발매연도, 피처링 참여자, 프로듀서처럼 자료에서 확인할 수 있는 조건을 사용해 보세요.")
        with st.form("discover_form"):
            condition = st.text_input("탐색 조건", placeholder="예: Method Man이 피처링으로 참여한 곡", max_chars=1000)
            submitted = st.form_submit_button("곡 찾기", disabled=not ready)
        if submitted:
            try:
                with st.spinner(THINKING_MESSAGES[question_language(condition)]):
                    st.session_state["discovery_results"] = discover(condition, settings)
            except ServiceError as error:
                st.error(str(error))
                st.session_state["discovery_results"] = []
            except Exception:
                st.error("조건 탐색을 완료하지 못했습니다. 잠시 후 다시 시도하세요.")
                st.session_state["discovery_results"] = []
        if "discovery_results" in st.session_state:
            matches = st.session_state["discovery_results"]
            if not matches:
                st.info("조건에 맞는 곡을 자료에서 확인하지 못했습니다.")
            else:
                st.caption(f"조건에 맞는 곡 {len(matches)}건")
            for match in matches:
                song = match["song"]
                with st.container(border=True):
                    st.subheader(song["title"])
                    st.write(match["reason"])
                    for quote in match["quotes"]:
                        st.text(quote)
                    st.link_button("Apple Music 출처" if song.get("source_type") == "apple_music" else "Genius 출처", song["source_url"])
                    st.button("이 곡으로 대화하기", key="choose_" + song["song_id"],
                              on_click=select_song, args=(song["song_id"],))
        return
    st.selectbox("곡 검색", list(lookup), key="selected_song_id",
                 format_func=lambda i: f"{lookup[i]['title']} · {', '.join(a['name'] for a in lookup[i]['primary_artists'])}",
                 help="곡 제목이나 아티스트 이름을 입력하고 곡을 선택하세요.")
    song = lookup[st.session_state["selected_song_id"]]
    st.markdown(song_hero(song), unsafe_allow_html=True)
    links_html = song_links_html(song)
    if links_html:
        st.markdown(links_html, unsafe_allow_html=True)
    with st.expander("곡 이야기", expanded=True):
        if song.get("description") and not translation_path(song["description"].strip(), settings).exists():
            try:
                from music_domain.llm import LLM
                with st.spinner("생각중..."):
                    translate_descriptions([song], settings, LLM(settings), progress=None)
            except (ServiceError, OSError, ValueError):
                st.caption("한국어 설명을 준비하지 못했습니다. 잠시 후 다시 열어 주세요.")
        description = korean_description(song, settings)
        st.markdown('<div class="song-description">' + html.escape(description) + '</div>', unsafe_allow_html=True)
        if song.get("description"):
            st.caption("Genius 곡 설명의 한국어 번역입니다. 곡명과 인명은 원어를 유지합니다.")
        st.caption("작사·작곡 참여: " + (", ".join(a["name"] for a in song["writers"]) or "등록 정보 없음"))
        st.caption("프로듀서: " + (", ".join(a["name"] for a in song["producers"]) or "등록 정보 없음"))
        st.link_button("Apple Music에서 보기" if song.get("source_type") == "apple_music" else "Genius에서 보기", song["source_url"])
    render_chart_panel(song, settings)
    conversations = st.session_state["conversations"]
    history = conversations.setdefault(song["song_id"], [])
    guide = st.button("협업 가이드 만들기", disabled=not ready)
    st.caption("궁금한 배경이나 참여진을 물어보세요. 확인한 자료를 근거로 답합니다.")
    for turn in history:
        with st.chat_message("user"):
            st.write(turn["question"])
        with st.chat_message("assistant"):
            render_result(turn["result"])
    question = st.chat_input("이 곡에 대해 질문하세요", disabled=not ready, max_chars=2000)
    if guide:
        question = COLLABORATION_QUESTION
    if question:
        with st.chat_message("user"):
            st.write(question)
        with st.chat_message("assistant"):
            language = question_language(question)
            try:
                if not basic_question_valid(question):
                    result = invalid_answer(language)
                else:
                    with st.spinner(THINKING_MESSAGES[language]):
                        context = [{"question": t["question"], "answer": t["result"]["answer"]} for t in history[-3:]
                                   if not t["result"].get("invalid_input")]
                        result = ask(song["song_id"], question, settings, history=context, collect=collect)
                render_result(result)
                history.append({"question": question, "result": result})
            except ServiceError as error:
                st.error("Unable to prepare an answer. Please check your connection and try again." if language == "en" else str(error))
            except Exception:
                st.error("Unable to prepare an answer. Please check your connection and try again." if language == "en"
                         else "답변을 준비하지 못했습니다. 연결 상태를 확인하고 다시 시도하세요.")


if __name__ == "__main__":
    main()
