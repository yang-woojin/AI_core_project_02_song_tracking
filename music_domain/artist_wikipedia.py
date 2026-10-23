"""확인된 아티스트 문서의 위키백과 소개와 한국어 표시를 저장합니다."""

from datetime import datetime, timezone

from .documents import Wikipedia
from .llm import LLM, ServiceError
from .settings import ROOT, read_json, write_json
from .localization import translation_path, translate_descriptions


def article_identity(entry):
    if entry.get("wiki_page_id"):
        return int(entry["wiki_page_id"]), ""
    if entry.get("id") == 412248:
        return 168308, "D’Angelo and the Vanguard는 D’Angelo의 공동 밴드 명의로, D’Angelo 문서의 소개를 제공합니다."
    raise ServiceError("이 아티스트와 일치하는 위키백과 문서를 아직 확인하지 못했습니다.")


def artist_profile(entry, settings, wiki=None):
    page_id, note = article_identity(entry)
    path = ROOT / "data/artist_wikipedia" / f"en-{page_id}-v2.json"
    if path.exists():
        return {**read_json(path), "related_note": note}
    wiki = wiki or Wikipedia(settings)
    params = {"prop": "extracts|info|revisions|langlinks|pageprops", "exintro": 1, "explaintext": 1,
              "inprop": "url", "rvprop": "ids", "lllang": "ko", "lllimit": 500}
    result = wiki.get("en", pageids=page_id, **params)
    pages = result.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing") or pages[0].get("pageid") != page_id:
        raise ServiceError("아티스트의 위키백과 문서를 찾지 못했습니다.")
    page = pages[0]
    if "disambiguation" in page.get("pageprops", {}):
        raise ServiceError("동명이인 문서는 소개로 사용하지 않습니다.")
    language = "en"
    korean_title = next((v["title"] for v in page.get("langlinks", []) if v.get("lang") == "ko"), None)
    if korean_title:
        try:
            korean = wiki.get("ko", titles=korean_title, redirects=1, prop="extracts|info|revisions|pageprops",
                              exintro=1, explaintext=1, inprop="url", rvprop="ids").get("query", {}).get("pages", [])
            if (korean and not korean[0].get("missing") and korean[0].get("extract", "").strip()
                    and "disambiguation" not in korean[0].get("pageprops", {})
                    and (len(korean[0]["extract"].strip()) >= 250 or len(page.get("extract", "")) < 250)):
                page, language = korean[0], "ko"
        except ServiceError:
            pass  # 한국어 문서의 일시 장애는 확인된 영문 문서로 대체합니다.
    text = page.get("extract", "").strip()
    if not text:
        raise ServiceError("위키백과 문서에서 소개 본문을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.")
    profile = {"title": page["title"], "page_id": page["pageid"], "language": language,
               "text": text, "source_url": page["fullurl"],
               "revision_id": (page.get("revisions") or [{}])[0].get("revid"),
               "fetched_at": datetime.now(timezone.utc).isoformat(),
               "license": "CC BY-SA · 위키백과 기여자", "related_note": ""}
    write_json(path, profile)
    return {**profile, "related_note": note}


def korean_profile(profile, settings, llm=None):
    if profile["language"] == "ko":
        return profile["text"]
    path = translation_path(profile["text"], settings)
    if not path.exists():
        translate_descriptions([{"song_id": f"wikipedia-artist:{profile['page_id']}", "description": profile["text"]}],
                               settings, llm or LLM(settings), progress=None)
    return read_json(path)["text_ko"]
