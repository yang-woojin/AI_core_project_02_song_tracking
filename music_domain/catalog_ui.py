"""Neo Soul 아티스트 등록과 앨범 커버를 유지한 전체 곡 탐색 화면."""

import streamlit as st

from .catalog import artists, find_songs, artist_songs, search_genius_artists, register_artist, import_artist_page, index_imported
from .genius import GeniusError
from .llm import ServiceError
from .presentation import album_cover, default_cover
from .song_links import song_links_html
from .albums import album_info


def render_artist_info(artist, settings):
    panel = st.expander("아티스트 정보 · " + artist["name"], key=f"artist_info_{artist['id']}", on_change="rerun")
    with panel:
        if not panel.open:
            return
        from .artist_directory import directory_artists
        from .artist_wikipedia_ui import render_wikipedia_info
        entry = next((a for a in directory_artists() if a.get("id") == artist["id"]), artist)
        render_wikipedia_info(entry, settings)


def choose_artist(artist_id):
    st.session_state["library_artist"] = artist_id
    st.session_state["page"] = "곡 목록"


def import_page(artist, settings, restart=False):
    try:
        with st.spinner("생각중..."):
            from .music_catalog import import_with_fallback
            result = import_with_fallback(artist["id"], settings, restart=restart, genius_import=import_artist_page)
            try:
                index_imported(settings, result["imported"])
                from .charts import refresh_catalog_matches
                refresh_catalog_matches(settings)
                notice = f"{artist['name']}: 새 곡 {result['added']}건 추가 · {result.get('provider', 'Genius')}. " + ("현재 제공되는 곡 목록을 확인했습니다." if result["complete"] else "다음 최대 50곡을 이어서 수집할 수 있습니다.")
            except (ServiceError, OSError, ValueError):
                notice = f"{artist['name']}: 곡 저장은 완료했습니다. 검색 색인 갱신을 다시 실행해 주세요."
        st.session_state["catalog_notice"] = notice
        st.rerun()
    except (GeniusError, ServiceError):
        st.info("지금은 새 곡을 가져오기 어렵습니다. 저장된 곡은 계속 볼 수 있으며, 잠시 후 다시 불러올 수 있습니다.")
    except Exception:
        st.error("곡 수집을 완료하지 못했습니다. 기존 곡은 보존됩니다. 잠시 후 다시 시도해 주세요.")


def render_artists(settings, catalog):
    st.subheader("Neo Soul · 아티스트 탐색")
    st.caption("네오 소울을 중심으로 대표 활동을 펼친 아티스트를 검색합니다. 개별 곡에는 다른 장르가 포함될 수 있습니다.")
    if st.session_state.get("catalog_notice"):
        st.info(st.session_state.pop("catalog_notice"))
    query = st.text_input("아티스트 검색", placeholder="예: Erykah Badu, 에리카 바두, 바두")
    from .home_ui import render_directory_admin
    render_directory_admin(settings, catalog, query)
    with st.expander("Genius에서 아티스트 검색·등록"):
        st.caption("검토된 네오 소울 중심 아티스트에 해당하는 Genius 후보만 표시합니다. 새 검색 대상은 출처와 대표 활동을 검토해 선정 목록에 추가합니다.")
        with st.form("artist_lookup_form"):
            keyword = st.text_input("Genius 아티스트 검색어", max_chars=150)
            submit = st.form_submit_button("Genius 후보 찾기")
        if submit:
            try:
                with st.spinner("생각중..."):
                    st.session_state["artist_candidates"] = search_genius_artists(keyword, settings)
            except (GeniusError, ServiceError) as error:
                st.error(str(error))
                st.session_state["artist_candidates"] = []
        candidates = st.session_state.get("artist_candidates", [])
        if candidates:
            lookup = {a["id"]: a for a in candidates}
            with st.form("artist_register_form"):
                artist_id = st.selectbox("등록할 Genius 아티스트", list(lookup), format_func=lambda i: f"{lookup[i]['name']} · ID {i}")
                if lookup[artist_id].get("source_url"):
                    st.link_button("후보 아티스트 Genius에서 확인", lookup[artist_id]["source_url"])
                aliases = st.text_input("한글 이름·별칭", help="쉼표로 구분해 입력하세요.")
                basis = st.text_input("Neo Soul 목록 선정 근거", placeholder="자료에서 확인한 분류 또는 프로젝트 선정 이유")
                reference = st.text_input("분류 참고 URL (선택)")
                approved = st.checkbox("이 아티스트를 프로젝트의 Neo Soul 목록에 등록합니다")
                register = st.form_submit_button("선택 아티스트 등록")
            if register:
                if not approved:
                    st.warning("선정 근거를 적고 목록 등록을 선택해 주세요.")
                else:
                    try:
                        with st.spinner("생각중..."):
                            register_artist(artist_id, settings, [n.strip() for n in aliases.split(",") if n.strip()], basis, reference)
                        st.session_state["catalog_notice"] = "아티스트를 등록했습니다. 곡 수집 버튼으로 목록을 준비하세요."
                        st.rerun()
                    except (GeniusError, ServiceError) as error:
                        st.error(str(error))
        elif "artist_candidates" in st.session_state:
            st.caption("아티스트 후보가 없습니다. 영문 이름이나 대표 곡명을 함께 입력해 보세요.")


def render_library(settings, catalog, select_song):
    st.subheader("Neo Soul · 곡 목록")
    if st.session_state.get("catalog_notice"):
        st.info(st.session_state.pop("catalog_notice"))
    st.caption("등록 아티스트의 주 아티스트·피처링 참여곡입니다. 개별 곡의 장르를 자동으로 확정하지 않습니다.")
    st.caption("♫ 코드 진행 · ▶ 음원 / 라이브 영상 바로 이동 · 확인된 링크만 표시합니다.")
    st.caption("ChordU는 기본 코드 조회가 무료이며 PDF·MIDI 등 일부 기능은 유료입니다. 자동 분석과 연주 버전에 따라 코드가 다를 수 있습니다.")
    registered = {a["id"]: a for a in artists()}
    key = "library_artist"
    if st.session_state.get(key) not in registered:
        st.session_state[key] = None
    artist_id = st.selectbox("아티스트 범위", [None, *registered], key=key,
                             format_func=lambda i: "전체 아티스트" if i is None else registered[i]["name"])
    role = st.selectbox("참여 구분", ["all", "primary", "featured"], format_func=lambda r: {"all": "주 아티스트 + 피처링", "primary": "주 아티스트", "featured": "피처링"}[r])
    if artist_id is None and role != "all":
        st.caption("전체 아티스트 범위의 참여 구분은 등록된 Neo Soul 아티스트의 역할을 기준으로 합니다.")
    query = st.text_input("곡·앨범·아티스트 검색", placeholder="곡명, 앨범명, 한글·영어 아티스트 이름")
    found = find_songs(catalog, query, artist_id, role)
    st.caption(f"현재 수집된 곡 {len(catalog)}건 중 {len(found)}건 · 미수집 곡은 아티스트 탐색에서 추가할 수 있습니다.")
    if artist_id is not None:
        artist = registered[artist_id]
        render_artist_info(artist, settings)
        complete = artist.get("complete") and artist.get("apple_complete")
        st.caption("수집 상태 · " + ("제공 목록 확인 완료" if complete else "Genius · Apple Music 곡 추가 수집 가능"))
        has_saved = bool(artist_songs(catalog, artist_id))
        if not complete and st.button("이 아티스트의 다음 최대 50곡 수집" if has_saved else "곡 불러오기"):
            import_page(artist, settings)
    if not found:
        st.info("아직 저장된 곡이 없습니다. ‘곡 불러오기’로 목록을 준비할 수 있습니다." if artist_id is not None and not has_saved
                else "현재 카탈로그에서 조건에 맞는 곡이 없습니다.")
        return
    size = 12
    page = st.selectbox("곡 목록 페이지", list(range((len(found) + size - 1) // size)),
                        format_func=lambda p: f"{p * size + 1}–{min((p + 1) * size, len(found))}번째 곡",
                        key=f"library_page_{artist_id}_{role}_{query}")
    for song in found[page * size:(page + 1) * size]:
        with st.container(border=True):
            left, right = st.columns([1, 4])
            cover = album_cover(song)
            with left:
                if cover:
                    st.image(cover, width=110)
                else:
                    st.image(default_cover(), width=110)
            with right:
                st.subheader(song["title"])
                st.write(", ".join(a["name"] for a in song["primary_artists"]))
                album = album_info(song)
                st.caption("수록 앨범 · " + (album.get("name") or "자료 미확인"))
                album_date = "앨범 발매일 · " + (album.get("release_date") or "자료 미확인")
                source = album.get("source_url") or ""
                if source.startswith(("https://genius.com/albums/", "https://music.apple.com/", "https://itunes.apple.com/")):
                    album_date += " · [출처](" + source + ")"
                st.caption(album_date)
                links_html = song_links_html(song)
                if links_html:
                    st.markdown(links_html, unsafe_allow_html=True)
                st.button("이 곡으로 대화하기", key="library_song_" + song["song_id"], on_click=select_song, args=(song["song_id"],))
    with st.expander("검색 색인 관리"):
        st.caption("수집 후 색인 실패가 있었다면 다시 실행하세요. 이미 준비한 임베딩은 캐시를 재사용합니다.")
        if st.button("검색 색인 갱신"):
            try:
                with st.spinner("생각중..."):
                    index_imported(settings, catalog)
                st.success("검색 색인을 갱신했습니다.")
            except ServiceError as error:
                st.error(str(error))
