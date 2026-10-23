"""앨범 화면의 차트 패널. 조회/집계는 charts.py가 담당합니다."""

from .charts import chart_status
from .chart_catalog import weekly_entries, entry_history, entry_metadata, release_period_data
from .presentation import album_cover, default_cover
from .albums import album_info
import html
import math


def cover_card(entry, song=None):
    """외부 문자열을 이스케이프하고 기존 허용 목록으로 이미지 주소를 확인합니다."""
    cover = album_cover(song or {})
    alt = entry["title"] + " 앨범 커버" if cover else "기본 음악 이미지"
    artwork = f'<img src="{html.escape(cover or default_cover(), quote=True)}" alt="{html.escape(alt, quote=True)}" loading="lazy">'
    album = album_info(song or {})
    return f'''<div class="hot100-card"><div class="hot100-rank">{entry['rank']:02d}<small>HOT 100</small></div>
    {artwork}<div class="hot100-copy"><strong>{html.escape(entry['title'])}</strong>
    <span>{html.escape(entry['artist'])}</span><small>{html.escape(album.get('name') or '앨범 정보 미확인')}</small>
    <small>앨범 발매일 · {html.escape(album.get('release_date') or '자료 미확인')}</small></div></div>'''


def render_history_plot(history):
    import streamlit as st
    import altair as alt
    import pandas as pd
    plot = pd.DataFrame([{k: r[k] for k in ["chart_date", "rank", "run"]} for r in history])
    chart = alt.Chart(plot).mark_line(point=True, color="#E6B86A").encode(
        x=alt.X("chart_date:T", title="차트 기준일"),
        y=alt.Y("rank:Q", title="HOT 100 순위", scale=alt.Scale(domain=[100, 1])), detail="run:N",
        tooltip=[alt.Tooltip("chart_date:T", title="차트 기준일", format="%Y-%m-%d"), alt.Tooltip("rank:Q", title="순위")],
    ).properties(height=230)
    st.altair_chart(chart, width="stretch")


def render_entry_detail(entry, metadata, settings, source_url, period=None):
    import streamlit as st
    from .localization import korean_description, translate_descriptions
    from .llm import LLM, ServiceError
    st.markdown(cover_card(entry, metadata.get("song")), unsafe_allow_html=True)
    st.caption(f"{entry['chart_date']} 기준 · 주간 차트 출처와 곡 정보 출처를 구분합니다.")
    period = period or {}
    record = entry_history(settings, entry, period.get("start"), period.get("end_exclusive"))
    if period.get("start"):
        st.caption(f"선택 구간: {period['start']}부터 {period['end_exclusive']} 미만 · 발매 후 {period['weeks']}주")
    stats = record.get("stats")
    if stats:
        st.write(f"선택 기간 최고 **{stats['peak']}위** · 기간 내 진입 **{stats['observed_weeks']}주** · 최장 연속 **{stats['longest_consecutive_weeks']}주**")
        st.caption(f"최초 {stats['first_date']} ({stats['entry_rank']}위) · 마지막 {stats['last_date']}")
        render_history_plot(record["history"])
    last = entry.get("last_week")
    st.caption(f"이 주 원본 참고 기록(선택 기간의 집계와 다름): 지난주 {str(last) + '위' if last else '미확인/신규·재진입'} · 누적 최고 {entry.get('reported_peak') or '미확인'} · 누적 {entry.get('reported_weeks') or '미확인'}주")
    song = metadata.get("song")
    if song:
        st.subheader("곡 상세 정보")
        fields = [("주 아티스트", "primary_artists"), ("피처링", "featured_artists"), ("작사·작곡", "writers"), ("프로듀서", "producers")]
        for label, field in fields:
            st.write(f"**{label}** · " + (", ".join(a["name"] for a in song.get(field, [])) or "등록 정보 없음"))
        album = album_info(song)
        st.write("**수록 앨범** · " + (album.get("name") or "등록 정보 없음"))
        st.write("**앨범 발매일** · " + (album.get("release_date") or "자료 미확인"))
        provider = "Apple Music" if song.get("source_type") == "apple_music" else "Genius"
        st.write(f"**{provider} 곡 발매 기록** · " + (song.get("release_date") or "정확한 날짜 미확인"))
        if song.get("description"):
            try:
                with st.spinner("생각중..."):
                    translate_descriptions([song], settings, LLM(settings), progress=None)
            except (ServiceError, OSError, ValueError):
                st.caption("한국어 설명을 불러오지 못했습니다. 잠시 후 다시 열어 주세요.")
            st.write(korean_description(song, settings))
        else:
            st.caption("등록된 곡 설명이 없습니다.")
        st.link_button("곡 상세 원문 · " + provider, song["source_url"])
        st.caption("현재 등록된 앨범/곡 이미지이며 차트 진입 당시의 발매판과 다를 수 있습니다. 확인되지 않은 참여진은 표시하지 않습니다.")
    else:
        st.info("정확히 일치하는 Genius 곡 정보를 확인하지 못했습니다. 차트 기록은 위에서 모두 확인할 수 있습니다.")
        if metadata.get("status") == "unavailable":
            st.caption("곡 정보 서버 연결을 확인한 뒤 다시 열어 주세요.")
    st.link_button("이 주 차트 원본 · 공개 아카이브", source_url)


def select_release_period(song, settings):
    import streamlit as st
    options = {f"발매 후 {weeks}주": weeks for weeks in [12, 6, 3, 1]}
    scope_key = "chart_scope_" + song["song_id"]
    if st.session_state.get(scope_key) not in options:
        st.session_state[scope_key] = next(iter(options))
    scope = st.selectbox("차트 기간", list(options), key=scope_key)
    return release_period_data(song, settings, options[scope])


def verified_weekly_records(data):
    return [week for week in data.get("window", [])
            if type(week.get("song_rank")) is int and 1 <= week["song_rank"] <= 100]


def render_period_summary(data):
    import streamlit as st
    period = data["period"]
    if not period.get("start"):
        return
    st.caption(f"선택 구간: {period['start']}부터 {period['end_exclusive']} 미만 · 자료의 발매일 기준")
    st.caption(f"발매 후 {period['weeks']}주 · 조회된 주간 차트 {len(data.get('window', []))}개")
    stats = data.get("stats")
    cols = st.columns(3)
    cols[0].metric("기간 내 최고 순위", f"{stats['peak']}위" if stats else "미확인")
    cols[1].metric("기간 내 진입", f"{stats['observed_weeks']}주" if stats else "0주" if data.get("match", {}).get("status") == "matched" else "미확인")
    cols[2].metric("기간 내 최장 연속", f"{stats['longest_consecutive_weeks']}주" if stats else "미확인")
    if stats:
        st.caption(f"기간 내 첫 기록 {stats['first_date']} ({stats['entry_rank']}위) · 마지막 기록 {stats['last_date']}")
        render_history_plot(data["history"])
    else:
        st.info("선택한 기간에 이 곡의 순위 기록이 확인되지 않습니다. 당시 다른 곡들의 주간 순위는 아래에서 확인할 수 있습니다.")
    weeks = verified_weekly_records(data)
    if not weeks:
        return
    with st.expander("선택 기간의 주간 기록", expanded=True):
        st.caption(f"선택 곡의 순위가 확인된 {len(weeks)}개 주만 표시합니다.")
        for week in weeks:
            winner = next((r for r in week["top10"] if r["rank"] == 1), None)
            rank = f"{week['song_rank']}위"
            st.markdown(f"**{week['date']}** · 선택 곡 **{rank}**")
            if winner:
                st.caption("당시 1위 · " + winner["title"] + " — " + winner["artist"])


def render_week_cards(song, data, settings):
    import streamlit as st
    st.markdown('''<style>
    .hot100-card{display:flex;gap:16px;align-items:center;padding:18px 0 8px;min-height:116px}
    .hot100-rank{color:#e6b86a;font-size:28px;font-weight:750;min-width:58px;text-align:center}
    .hot100-rank small{display:block;font-size:9px;letter-spacing:.12em;color:#c5bba8}
    .hot100-card img,.hot100-placeholder{width:92px;height:92px;flex-shrink:0;object-fit:cover;border-radius:12px;box-shadow:0 8px 26px #0005}
    .hot100-placeholder{display:flex;flex-direction:column;align-items:center;justify-content:center;background:#2b2c38;color:#d2b98b;font-size:30px}
    .hot100-placeholder small{font-size:10px;color:#ddd}
    .hot100-copy{min-width:0}.hot100-copy strong{display:block;font-size:18px;line-height:1.3;color:#faf8f3;overflow-wrap:anywhere}
    .hot100-copy span{display:block;color:#d7d1c8;font-size:13px;margin-top:7px}.hot100-copy small{display:block;color:#b1aaa0;font-size:11px;margin-top:5px}
    @media(max-width:500px){.hot100-card{gap:10px}.hot100-rank{min-width:40px;font-size:23px}.hot100-card img,.hot100-placeholder{width:68px;height:68px}.hot100-copy strong{font-size:15px}}
    </style>''', unsafe_allow_html=True)
    st.subheader("주간 HOT 100 · 모든 곡 둘러보기")
    if "period" not in data:
        data = select_release_period(song, settings)
    period = data["period"]
    scope = f"발매 후 {period['weeks']}주"
    if not period.get("start"):
        st.info("정확한 곡 발매일이 없어 발매 후 차트 기간을 확인할 수 없습니다.")
        return
    dates = [w["date"] for w in data.get("window", [])]
    if not dates:
        st.info("선택한 발매 구간에 보관된 주간 차트가 없습니다.")
        return
    st.caption("선택 기간의 마지막 주를 기본으로 표시합니다. 기준일을 바꾸면 그 주의 100곡을 볼 수 있습니다.")
    stamp = st.selectbox("주간 차트 기준일", dates, index=len(dates)-1, key=f"chart_date_{song['song_id']}_{scope}_v2")
    entries = weekly_entries(settings, stamp)
    query = st.text_input("차트 안에서 곡·아티스트 검색", key=f"chart_filter_{song['song_id']}_{stamp}", placeholder="곡명 또는 아티스트 이름")
    filtered = [e for e in entries if query.casefold() in (e["title"] + " " + e["artist"]).casefold()]
    st.caption(f"{stamp} · 보관 {len(entries)}곡 · 검색 결과 {len(filtered)}곡 · 10곡씩 표시")
    if len(entries) < 100:
        st.caption("이 주의 원본 자료에는 일부 순위가 누락되어 있습니다.")
    if not filtered:
        st.info("검색 조건에 맞는 곡이 없습니다.")
        return
    page = st.selectbox("순위 페이지", list(range(math.ceil(len(filtered) / 10))),
                        format_func=lambda p: f"{p * 10 + 1}–{min((p + 1) * 10, len(filtered))}번째 곡",
                        key=f"chart_page_{song['song_id']}_{stamp}_{query}")
    # 패널이 열렸을 때 선택 페이지의 메타데이터만 수집하며 나머지는 다음 페이지에서 조회합니다.
    with st.spinner("생각중..."):
        resolved = [(e, entry_metadata(e, settings))
                    for e in filtered[page * 10:(page + 1) * 10]]
    source_url = next((w["source_url"] for w in data.get("window", []) if w["date"] == stamp),
                      f"https://raw.githubusercontent.com/mhollingshead/billboard-hot-100/{data['coverage']['commit']}/date/{stamp}.json")
    @st.dialog("HOT 100 · 곡 상세", width="large")
    def detail(entry, metadata):
        render_entry_detail(entry, metadata, settings, source_url, period=period)
    for entry, metadata in resolved:
        with st.container(border=True):
            st.markdown(cover_card(entry, metadata.get("song")), unsafe_allow_html=True)
            if st.button(f"{entry['rank']}위 · 상세 보기", key=f"chart_detail_{song['song_id']}_{stamp}_{entry['rank']}"):
                detail(entry, metadata)
    st.link_button("선택한 주의 차트 원본 JSON", source_url)


def render_chart_panel(song, settings):
    import streamlit as st

    panel = st.expander("빌보드 HOT 100 · 차트와 발매 당시 음악", expanded=False,
                        key="hot100_panel_" + song["song_id"], on_change="rerun")
    with panel:
        if not panel.open:
            return
        coverage = chart_status(settings)
        if not coverage:
            st.info("아직 차트 자료가 없습니다. python -m music_domain charts-sync로 준비해 주세요.")
            return
        st.caption(f"미국 HOT 100 · {coverage['first_date']} ~ {coverage['last_date']} · 제3자 공개 아카이브")
        data = select_release_period(song, settings)
        render_period_summary(data)
        if data.get("entry_before_metadata_release"):
            st.caption("참고: 전체 자료의 첫 차트 진입은 자료의 발매일보다 앞섭니다. 선택 기간 집계에는 발매일 이후 기록만 포함합니다.")
        render_week_cards(song, data, settings)
        st.caption("최고 순위·주수는 확보한 주간 기록으로 계산합니다. 아카이브 전체 중 일부 과거 주는 100곡이 완전하지 않습니다.")
        st.caption("질문 예: ‘이 곡의 HOT 100 최고 순위는?’ · ‘발매 후 12주 동안 1위 곡은?’ · ‘What was its Hot 100 peak?’")
