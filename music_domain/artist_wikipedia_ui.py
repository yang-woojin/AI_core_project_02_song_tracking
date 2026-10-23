"""외부 페이지 이동 없이 아티스트 소개를 표시합니다."""

import streamlit as st

from .artist_wikipedia import artist_profile, korean_profile
from .llm import ServiceError


def render_wikipedia_info(entry, settings):
    try:
        with st.spinner("생각중..."):
            profile = artist_profile(entry, settings)
            try:
                text = korean_profile(profile, settings)
                translated = profile["language"] != "ko"
            except (ServiceError, OSError, ValueError):
                text, translated = profile["text"], False
                st.info("한국어 번역을 불러오지 못해 위키백과 원문을 표시합니다.")
        st.subheader(entry["name"])
        if profile.get("related_note"):
            st.info(profile["related_note"])
        st.caption("위키백과 소개 · " + ("영문 문서의 한국어 번역" if translated else "한국어 원문" if profile["language"] == "ko" else "영문 원문"))
        st.write(text)
        st.link_button("위키백과 원문 보기", profile["source_url"])
        revision = profile.get("revision_id")
        if revision:
            lang = profile["language"]
            st.link_button("읽어온 문서 판본", f"https://{lang}.wikipedia.org/w/index.php?oldid={revision}")
        st.caption(f"출처: {profile['license']} · 저장일 {profile['fetched_at'][:10]} · 번역 시 문구 변경")
        st.caption("[위키백과 이용 조건](https://en.wikipedia.org/wiki/Wikipedia:Copyrights)")
        if translated:
            with st.expander("영문 원문"):
                st.write(profile["text"])
    except (ServiceError, OSError, ValueError):
        st.warning("위키백과 소개를 지금 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.")
        if st.button("다시 시도", key=f"wiki_retry_{entry.get('directory_key', entry.get('id'))}"):
            st.rerun()


@st.dialog("아티스트 정보 · 위키백과", width="large")
def show_wikipedia_info(entry, settings):
    render_wikipedia_info(entry, settings)
