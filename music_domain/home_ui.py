"""검색을 시작점으로 하는 홈 화면과 전체 장르 디렉터리 검색 결과."""

import math
from pathlib import Path

import streamlit as st

from .artist_directory import directory_artists, directory_data, connect_directory_artist, sync_directory
from .catalog import artist_songs, import_artist_page, index_imported
from .genius import GeniusError
from .llm import ServiceError
from .artist_search import render_artist_search
from .artist_portraits import artist_portrait


def browse_library():
    st.session_state["page"] = "아티스트 탐색"


def show_artist(artist_id):
    st.session_state["page"] = "곡 목록"
    st.session_state["library_artist"] = artist_id


def load_artist(entry, settings, catalog):
    """선택은 로컬 검증 정보로만 처리합니다. API 수집은 곡 화면의 명시적 동작입니다."""
    try:
        artist = connect_directory_artist(entry, settings)
    except (GeniusError, ServiceError):
        st.info("아티스트 목록이 갱신되었습니다. 목록에서 다시 선택해 주세요.")
        return
    st.session_state["_artist_destination"] = artist["id"]
    st.rerun()


def render_directory_results(settings, catalog, query, prefix="home", unlinked_only=False):
    results = directory_artists(query)
    if unlinked_only:
        results = [a for a in results if not a.get("id")]
    st.caption(f"검색 결과 {len(results)}명 · 가수 및 그룹 포함")
    if not results:
        st.info("분류 목록에서 찾지 못했습니다. 다른 표기를 사용하거나 아티스트 탐색에서 Genius 후보를 확인해 주세요.")
        return
    page = 0
    if len(results) > 12:
        page = st.selectbox("아티스트 결과 페이지", list(range(math.ceil(len(results) / 12))),
                            format_func=lambda i: f"{i * 12 + 1}–{min((i + 1) * 12, len(results))}번째",
                            key=f"{prefix}_results_{query}")
    for entry in results[page * 12:(page + 1) * 12]:
        with st.container(border=True):
            left, right = st.columns([1, 4])
            image = artist_portrait(entry)
            with left:
                if image:
                    st.image(image, width=100)
                else:
                    st.write("🎙️")
            with right:
                st.subheader(entry["name"])
                if entry.get("aliases"):
                    st.caption(" / ".join(entry["aliases"]))
                if entry.get("curation_sources"):
                    st.caption("선정 근거 · " + entry["classification_basis"])
                count = len(artist_songs(catalog, entry["id"])) if entry.get("id") else 0
                st.caption(f"저장된 곡 {count}개" if count else "아티스트의 곡 목록 화면으로 이동합니다.")
                if st.button("아티스트 정보 · 위키백과", key=f"{prefix}_wiki_{entry['directory_key']}"):
                    from .artist_wikipedia_ui import show_wikipedia_info
                    show_wikipedia_info(entry, settings)
                key = f"{prefix}_artist_{entry['directory_key']}"
                if entry.get("id") and count:
                    st.button("아티스트의 곡 보기", key=key, on_click=show_artist, args=(entry["id"],))
                elif st.button("곡 불러오기 · 기존 화면으로 이동", key=key):
                    load_artist(entry, settings, catalog)


def render_home(settings, catalog):
    query = st.session_state.get("home_artist_query", "")
    style = Path(__file__).with_name("assets").joinpath("home.css").read_text(encoding="utf-8")
    st.markdown("<style>" + style + "</style>", unsafe_allow_html=True)
    st.markdown('''<div class="soul-masthead"><span class="soul-wordmark">neo<span>soul</span> /</span>
    <span class="soul-edition">THE ARTIST ARCHIVE</span></div>''', unsafe_allow_html=True)
    if not query:
        st.markdown('''<section class="soul-hero">
        <div class="soul-copy"><div class="soul-eyebrow">RHYTHM. WARMTH. SOUL.</div>
        <h1>A little soul.<br>A deeper <em>groove.</em></h1>
        <p>당신의 취향이 머무는 곳.<br>아티스트를 찾고, 곡에 담긴 이야기를 만나보세요.</p>
        <div class="soul-notes"><span>JAZZ ROOTS</span><span>R&B HEART</span><span>SOUL SPIRIT</span></div></div>
        <div class="soul-art" aria-hidden="true"><div class="soul-sleeve"><span>THE SOUL COLLECTION</span>
        <div class="soul-record"><div class="soul-label"><small>SIDE A · 33⅓ RPM</small><b>neo<br><i>soul</i></b><span>FIND YOUR GROOVE</span></div></div>
        <div class="soul-sleeve-foot">WARM SOUNDS, DEEP STORIES.</div></div><span class="soul-art-note">a space for music & discovery</span></div>
        </section>''', unsafe_allow_html=True)
    st.markdown('<div class="soul-search-label">FIND YOUR ARTIST <span>이름 한 글자부터, 새로운 발견</span></div>', unsafe_allow_html=True)
    entries = directory_artists()
    action = render_artist_search(entries, query)
    if isinstance(action, dict):
        if action.get("type") == "select":
            entry = next((a for a in entries if a["directory_key"] == action.get("key")), None)
            if entry:
                if entry.get("id") and artist_songs(catalog, entry["id"]):
                    show_artist(entry["id"])
                    st.rerun()
                else:
                    load_artist(entry, settings, catalog)
        elif action.get("type") == "search" and not str(action.get("query", "")).strip():
            st.info("찾고 싶은 아티스트의 이름을 입력해 주세요.")
        elif action.get("type") == "search":
            st.session_state["home_artist_query"] = str(action["query"]).strip()[:150]
            st.rerun()
    total = len(entries)
    st.caption(f"Genius 연동 확인 · Neo Soul 아티스트 {total}개 명의 · 한글·영어·부분 이름 검색")
    if query:
        render_directory_results(settings, catalog, query)
    else:
        st.markdown('<div class="soul-examples">Erykah Badu <span>·</span> Maxwell <span>·</span> Jill Scott <span>·</span> D’Angelo</div>', unsafe_allow_html=True)
    st.button("전체 아티스트 둘러보기 →", on_click=browse_library)
    st.markdown('<div class="soul-footer"><span>GOOD MUSIC. REAL STORIES.</span><span>NEO SOUL / ARTIST & SONG ARCHIVE</span></div>', unsafe_allow_html=True)


def render_directory_admin(settings, catalog, query=""):
    st.subheader("전체 Neo Soul 아티스트 목록")
    st.caption("네오 소울 중심 활동을 검토하고 Genius 상세 정보·곡 목록 접근이 확인된 아티스트만 표시합니다.")
    render_directory_results(settings, catalog, query, prefix="directory")
    with st.expander("아티스트 목록 관리"):
        snapshot = directory_data()
        st.caption(f"공개 분류 {len(snapshot['entries'])}개 항목 · 마지막 갱신 {snapshot.get('synced_at', '미확인')[:10]}")
        if st.button("분류 목록 최신 정보로 갱신"):
            try:
                with st.spinner("생각중..."):
                    report = sync_directory(settings)
                st.success(f"분류 목록 {report['artist_count']}개를 갱신했습니다.")
            except ServiceError as error:
                st.error(str(error))
