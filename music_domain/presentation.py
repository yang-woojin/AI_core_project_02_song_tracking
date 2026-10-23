"""앨범 커버 중심의 곡 화면. 사용자 데이터는 HTML/CSS 삽입 전에 이스케이프합니다."""

import html
import json
from pathlib import Path
from urllib.parse import quote


def album_cover(song):
    from .covers import verified_cover
    return verified_cover(song)


def default_cover():
    svg = Path(__file__).with_name("assets").joinpath("default-album-cover.svg").read_text(encoding="utf-8")
    return "data:image/svg+xml;charset=utf-8," + quote(svg, safe="")


def page_style(song=None):
    cover = album_cover(song) if song else ""
    if cover:
        image = "url(" + json.dumps(cover).replace("<", "\\3c ") + ")"
    else:
        scene = Path(__file__).with_name("assets").joinpath("neo-soul-background.svg").read_text(encoding="utf-8")
        image = 'url("data:image/svg+xml;charset=utf-8,' + quote(scene, safe="") + '")'
    return """<style>
    [data-testid="stApp"] {background: #101115;}
    [data-testid="stApp"]::before {content: ""; position: fixed; inset: -24px;
      background-image: linear-gradient(110deg,rgba(12,13,18,.64),rgba(12,13,18,.30)), COVER_IMAGE;
      background-size: cover; background-position: center; filter: blur(BACKGROUND_BLUR); pointer-events: none;}
    [data-testid="stAppViewContainer"] {background: linear-gradient(180deg,rgba(12,13,18,.10),rgba(12,13,18,.90));}
    [data-testid="stHeader"] {background: transparent;}
    [data-testid="stMain"], [data-testid="stBottom"] {position:relative; background:transparent;}
    [data-testid="stMainBlockContainer"] {max-width:1120px; padding-top:2.1rem; padding-bottom:5rem;}
    [data-testid="stSidebar"] {background:rgba(14,16,22,.84); backdrop-filter:blur(24px); border-right:1px solid #ffffff12;}
    [data-testid="stSidebar"] h3 {font-size:1.12rem;}
    [data-testid="stExpander"], [data-testid="stForm"], [data-testid="stVerticalBlockBorderWrapper"] {
      background:rgba(18,20,28,.58); backdrop-filter:blur(20px); border-color:#ffffff20; border-radius:18px;}
    [data-testid="stChatMessage"] {background:rgba(18,20,28,.72); border:1px solid #ffffff14; border-radius:18px;}
    [data-testid="stChatInput"] {background:rgba(23,26,35,.94); border:1px solid #ffffff30; border-radius:18px;}
    [data-testid="stSelectbox"] {max-width:760px; margin-bottom:1rem;}
    .music-brand {letter-spacing:.16em; font-size:.76rem; font-weight:650; color:#ebe6e0bb; margin-bottom:1.1rem;}
    .song-hero {display:grid; grid-template-columns:190px minmax(0,1fr); gap:30px; align-items:center;
      padding:30px; margin:0 0 20px; border:1px solid #ffffff26; border-radius:26px;
      background:linear-gradient(115deg,rgba(18,20,28,.70),rgba(18,20,28,.32)); backdrop-filter:blur(22px);
      box-shadow:0 20px 70px #00000028;}
    .song-cover {width:190px; aspect-ratio:1; object-fit:cover; border-radius:12px; box-shadow:0 14px 35px #0008;}
    .song-overline {color:#f0d8b6; font-size:.75rem; letter-spacing:.12em; margin-bottom:12px;}
    .song-title {font-size:clamp(2.1rem,5vw,4.4rem); font-weight:750; line-height:1.06; letter-spacing:-.045em;
      margin:0 0 16px; color:#fffaf4; overflow-wrap:anywhere;}
    .song-artist {font-size:1.1rem; color:#f4f0e5dd; margin-bottom:20px;}
    .song-tags {display:flex; gap:8px; flex-wrap:wrap;}
    .song-tag {font-size:.76rem; color:#f2eee6; border:1px solid #ffffff22; background:#ffffff09; border-radius:30px; padding:6px 11px;}
    .song-description {font-size:1rem; line-height:1.95; color:#f4f0e9e6; white-space:pre-line;}
    @media(max-width:640px) {
      [data-testid="stMainBlockContainer"] {padding-top:1.5rem;}
      .song-hero {grid-template-columns:100px minmax(0,1fr); gap:18px; padding:20px; border-radius:20px;}
      .song-cover {width:100px; border-radius:8px;}
      .song-title {font-size:1.9rem; margin-bottom:10px;}
      .song-overline {font-size:.65rem; margin-bottom:8px;}
      .song-artist {font-size:.9rem; margin-bottom:12px;}
      .song-tag {font-size:.68rem; padding:4px 8px;}
    }
    </style>""".replace("COVER_IMAGE", image).replace("BACKGROUND_BLUR", "12px" if cover else "20px")


def song_hero(song):
    from .albums import album_info
    esc = lambda text: html.escape(str(text), quote=True)
    cover = album_cover(song)
    alt = f'{song["album"].get("name") or song["title"]} 앨범 커버' if cover else '기본 음악 이미지'
    art = f'<img class="song-cover" src="{esc(cover or default_cover())}" alt="{esc(alt)}">'
    artists = " · ".join(a["name"] for a in song["primary_artists"])
    parts = song.get("release_date_components") or {}
    date = song.get("release_date") or str(parts.get("year") or "발매 정보 없음")
    album_data = album_info(song)
    album = album_data.get("name") or "앨범 정보 없음"
    guests = ", ".join(a["name"] for a in song["featured_artists"])
    tags = [f"수록 앨범 · {album}", f"앨범 발매일 · {album_data.get('release_date') or '자료 미확인'}", f"곡 발매일 · {date}"] + ([f"피처링 · {guests}"] if guests else [])
    return (f'<section class="song-hero">{art}<div><div class="song-overline">지금 살펴보는 곡</div>'
            f'<h1 class="song-title">{esc(song["title"])}</h1><div class="song-artist">{esc(artists)}</div>'
            '<div class="song-tags">' + ''.join(f'<span class="song-tag">{esc(tag)}</span>' for tag in tags) + '</div></div></section>')
