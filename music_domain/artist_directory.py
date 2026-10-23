"""출처가 있는 Neo Soul 분류 전체 목록과 Genius 연결을 분리합니다."""

import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

from .catalog import artists, save_artist, search_genius_artists, register_artist, search_key
from .llm import ServiceError
from .settings import ROOT, read_json, write_json
from .curation import core_policy, core_entry, verified_artist_ids

ROOT_CATEGORIES = ["Category:Neo soul singers", "Category:Neo soul groups"]


def wikipedia_query(settings, **params):
    contact = os.environ.get("WIKIMEDIA_CONTACT", "").strip()
    if not contact:
        raise ServiceError("아티스트 분류 목록 갱신에는 WIKIMEDIA_CONTACT 설정이 필요합니다.")
    url = "https://en.wikipedia.org/w/api.php?" + urlencode({"action": "query", "format": "json", "formatversion": 2, **params})
    try:
        with urlopen(Request(url, headers={"User-Agent": f"MusicKnowledgeProject/0.4 ({contact})"}), timeout=45) as response:
            result = json.load(response)
        if "error" in result:
            raise ValueError()
        return result
    except Exception:
        raise ServiceError("위키백과 분류 목록을 가져오지 못했습니다. 기존 목록은 유지됩니다.") from None


def wikidata_entities(ids):
    contact = os.environ.get("WIKIMEDIA_CONTACT", "").strip()
    url = "https://www.wikidata.org/w/api.php?" + urlencode({"action": "wbgetentities", "format": "json", "ids": "|".join(ids),
                                                           "props": "claims|labels|aliases", "languages": "ko|en"})
    with urlopen(Request(url, headers={"User-Agent": f"MusicKnowledgeProject/0.4 ({contact})"}), timeout=45) as response:
        return json.load(response).get("entities", {})


def sync_directory(settings, request=None, entity_request=None):
    entity_request = entity_request or (wikidata_entities if request is None else None)
    request = request or (lambda **p: wikipedia_query(settings, **p))
    pending = list(ROOT_CATEGORIES)
    visited = set()
    records = {}
    sources = []
    while pending:
        category = pending.pop(0)
        if category in visited:
            continue
        visited.add(category)
        continuation = {}
        seen_tokens = set()
        count = 0
        while True:
            result = request(list="categorymembers", cmtitle=category, cmlimit=500, cmtype="page|subcat", **continuation)
            if "categorymembers" not in result.get("query", {}):
                raise ServiceError("분류 목록 응답이 올바르지 않습니다. 기존 목록을 유지합니다.")
            for member in result["query"]["categorymembers"]:
                if member["ns"] == 14:
                    pending.append(member["title"])
                elif member["ns"] == 0:
                    count += 1
                    row = records.setdefault(member["pageid"], {"wiki_page_id": member["pageid"], "wiki_title": member["title"], "categories": []})
                    row["categories"].append(category)
            continuation = result.get("continue", {})
            if not continuation:
                break
            token = json.dumps(continuation, sort_keys=True)
            if token in seen_tokens:
                raise ServiceError("분류 목록 페이지가 반복되어 갱신을 중단했습니다.")
            seen_tokens.add(token)
        sources.append({"category": category, "direct_pages": count, "url": "https://en.wikipedia.org/wiki/" + quote(category.replace(" ", "_"), safe=":")})
    if not records:
        raise ServiceError("가져온 아티스트 목록이 비어 있어 기존 목록을 유지합니다.")
    rows = list(records.values())
    for offset in range(0, len(rows), 50):
        result = request(prop="langlinks|description|info|pageimages|pageprops", inprop="url", lllang="ko", lllimit=500,
                         piprop="thumbnail", pithumbsize=240, pilimit=50,
                         pageids="|".join(str(r["wiki_page_id"]) for r in rows[offset:offset + 50]))
        pages = {p["pageid"]: p for p in result.get("query", {}).get("pages", [])}
        for row in rows[offset:offset + 50]:
            page = pages.get(row["wiki_page_id"])
            if page is None:
                raise ServiceError("일부 아티스트 정보가 누락되어 기존 목록을 유지합니다.")
            name = re.sub(r"\s*\((?:singer|musician|rapper|band|group|singer-songwriter)\)$", "", row["wiki_title"], flags=re.I)
            aliases = [p["title"] for p in page.get("langlinks", []) if p.get("lang") == "ko"]
            row.update(name=name, aliases=aliases, description_en=page.get("description", ""),
                       wikidata_id=page.get("pageprops", {}).get("wikibase_item"),
                       image_url=page.get("thumbnail", {}).get("source"),
                       classification_source=page.get("fullurl") or "https://en.wikipedia.org/wiki/" + quote(row["wiki_title"].replace(" ", "_")),
                       classification_basis="위키백과 Neo Soul 분류에 등재", genre="Neo Soul")
    identifiers_available = True
    if entity_request:
        try:
            ids = list(dict.fromkeys(r["wikidata_id"] for r in rows if r.get("wikidata_id")))
            entities = {}
            for offset in range(0, len(ids), 50):
                entities.update(entity_request(ids[offset:offset + 50]))
            for row in rows:
                entity = entities.get(row.get("wikidata_id"), {})
                korean = entity.get("labels", {}).get("ko", {}).get("value")
                extras = [a["value"] for a in entity.get("aliases", {}).get("ko", [])]
                row["aliases"] = list(dict.fromkeys([*row["aliases"], *([korean] if korean else []), *extras]))
                numbers = {c.get("mainsnak", {}).get("datavalue", {}).get("value") for c in entity.get("claims", {}).get("P6351", []) if c.get("rank") != "deprecated"}
                numbers = {n for n in numbers if isinstance(n, str) and re.fullmatch(r"[1-9]\d*", n)}
                if len(numbers) == 1:
                    row["genius_numeric_id"] = int(next(iter(numbers)))
        except Exception:
            identifiers_available = False
    previous = directory_data().get("entries", [])
    old_by_id = {a["wiki_page_id"]: a for a in previous}
    for row in rows:
        old = old_by_id.get(row["wiki_page_id"], {})
        portrait = old.get("representative_image_url") or old.get("image_url") or row.get("image_url")
        if portrait:
            row.update(image_url=portrait, representative_image_url=portrait)
        if old.get("genius_id"):
            row["genius_id"] = old["genius_id"]
    snapshot = {"synced_at": datetime.now(timezone.utc).isoformat(), "source": "Wikipedia category membership",
                "identifiers_available": identifiers_available,
                "coverage_note": "선택한 분류와 하위 분류의 등재 목록. 장르의 모든 아티스트를 보증하지 않음.",
                "sources": sources, "entries": sorted(rows, key=lambda r: r["name"].casefold())}
    write_json(ROOT / "neo_soul_directory.json", snapshot)
    return {"artist_count": len(rows), "category_count": len(visited), "synced_at": snapshot["synced_at"]}


def directory_data():
    path = ROOT / "neo_soul_directory.json"
    return read_json(path) if path.exists() else {"entries": []}


def directory_artists(query=""):
    policy = core_policy(ROOT)
    verified = verified_artist_ids(ROOT, policy)
    registered = artists()
    registered_by_name = {search_key(n): a for a in registered for n in [a["name"], *a.get("aliases", [])]}
    registered_by_id = {a["id"]: a for a in registered}
    combined = {}
    for entry in directory_data()["entries"]:
        reviewed = core_entry(entry, policy) or {}
        linked = (registered_by_id.get(entry.get("genius_id")) or registered_by_id.get(reviewed.get("id"))
                  or next((registered_by_name[search_key(n)] for n in [entry["name"], *entry.get("aliases", [])] if search_key(n) in registered_by_name), None))
        row = {**entry, **(linked or {}), "aliases": list(dict.fromkeys([*entry.get("aliases", []), *(linked or {}).get("aliases", [])])),
               "directory_key": str(entry["wiki_page_id"])}
        portrait = (linked or {}).get("representative_image_url") or entry.get("representative_image_url") or (linked or {}).get("image_url") or entry.get("image_url")
        if portrait:
            row.update(image_url=portrait, representative_image_url=portrait)
        combined["genius:" + str(linked["id"]) if linked else "wiki:" + row["directory_key"]] = row
    for artist in registered:
        combined.setdefault("genius:" + str(artist["id"]), {**artist, "directory_key": "genius:" + str(artist["id"])})
    key = search_key(query)
    selected = []
    for artist in combined.values():
        if verified is not None and artist.get("id") not in verified:
            continue
        reviewed = core_entry(artist, policy)
        if not reviewed:
            continue
        if not reviewed.get("legacy"):
            artist = {**artist, "aliases": list(dict.fromkeys([*artist.get("aliases", []), *reviewed.get("aliases", [])])),
                      "classification_basis": reviewed["basis"], "classification_source": reviewed["sources"][0],
                      "curation_sources": reviewed["sources"]}
        if not key or any(key in search_key(n) for n in [artist["name"], *artist.get("aliases", [])]):
            selected.append(artist)
    return sorted(selected, key=lambda a: a["name"].casefold())


def connect_directory_artist(entry, settings):
    verified = verified_artist_ids(ROOT)
    if verified is not None and entry.get("id") not in verified:
        raise ServiceError("Genius 상세 정보와 곡 목록 접근이 확인된 아티스트만 선택할 수 있습니다. 목록을 새로고침해 주세요.")
    if not core_entry(entry, core_policy(ROOT)):
        raise ServiceError("현재 검토된 네오 소울 중심 아티스트 검색 대상에 포함되지 않습니다.")
    if entry.get("id"):
        return entry
    genius_id = entry.get("genius_numeric_id")
    if not genius_id:
        names = {search_key(n) for n in [entry["name"], *entry.get("aliases", [])]}
        exact = []
        for page in range(1, 6):
            candidates = search_genius_artists(entry["name"], settings, page=page)
            exact = [a for a in candidates if search_key(a["name"]) in names]
            if exact or not candidates:
                break
        if len(exact) != 1:
            raise ServiceError("Genius에서 같은 이름의 아티스트를 정확히 확인하지 못했습니다. 아티스트 탐색의 검색·등록에서 후보 ID를 확인해 주세요.")
        genius_id = exact[0]["id"]
    artist = register_artist(genius_id, settings, aliases=entry.get("aliases", []),
                             basis=entry["classification_basis"], reference=entry["classification_source"],
                             representative_image_url=entry.get("representative_image_url") or entry.get("image_url"))
    snapshot = directory_data()
    for row in snapshot["entries"]:
        if row["wiki_page_id"] == entry.get("wiki_page_id"):
            row["genius_id"] = artist["id"]
            portrait = artist.get("representative_image_url") or artist.get("image_url")
            if portrait:
                row.update(image_url=portrait, representative_image_url=portrait)
    write_json(ROOT / "neo_soul_directory.json", snapshot)
    return artist
