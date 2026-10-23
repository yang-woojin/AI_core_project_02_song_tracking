"""로컬 아티스트 목록으로 입력 즉시 동작하는 검색 자동완성."""

from pathlib import Path

import streamlit as st


ASSETS = Path(__file__).with_name("assets")


def search_component():
    return st.components.v2.component(
        "neo_soul_artist_search",
        html='''<form class="artist-search" role="search">
          <input type="search" role="combobox" aria-label="아티스트 검색"
            aria-autocomplete="list" aria-expanded="false" aria-controls="artist-suggestions"
            placeholder="아티스트 이름을 입력하세요 · 예: Erykah Badu, 맥스웰"
            autocomplete="off" maxlength="150">
          <div class="suggestions" hidden>
            <div class="suggestion-status" role="status" aria-live="polite"></div>
            <div id="artist-suggestions" role="listbox" aria-label="연관 아티스트"></div>
          </div>
          <button class="search-submit" type="submit">아티스트 검색</button>
        </form>''',
        css=(ASSETS / "artist_search.css").read_text(encoding="utf-8"),
        js=(ASSETS / "artist_search.js").read_text(encoding="utf-8"),
    )


def render_artist_search(entries, query=""):
    # Only public names and stable keys go to the browser; API calls happen on selection.
    result = search_component()(
        key="home_artist_autocomplete",
        data={"query": query, "artists": [
            {"key": a["directory_key"], "name": a["name"], "aliases": a.get("aliases", [])}
            for a in entries
        ]},
        on_action_change=lambda: None,
    )
    return result.action
