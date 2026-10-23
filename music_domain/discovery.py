"""인물 이름을 표준화하고 실제 참여진 필드에서 누락 없이 찾습니다."""

import re
import unicodedata

from .domain import index_text
from .settings import ROOT, read_json

FIELDS = {"primary_artists": "주 아티스트", "featured_artists": "피처링 참여자",
          "writers": "작사·작곡 참여자", "producers": "프로듀서"}


def name_key(value):
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", value).casefold())


def name_pattern(value):
    letters = name_key(value)
    return re.compile(r"(?<![\w])" + r"[\s.'’·-]*".join(re.escape(c) for c in letters)
                      + r"(?=$|[^\w]|은|는|이|가|의|와|과|랑|를|을|도|만|에서|로|으로)", re.I)


def partial_name_variants(condition, variants):
    """입력의 이름 조각이 한 인물에만 대응할 때 표준 이름으로 확장합니다."""
    words = {}
    names = {}
    for variant, key, name in variants:
        names[key] = name
        for word in re.findall(r"[a-zA-Z]+|[가-힣]+", variant):
            words.setdefault(name_key(word), set()).add(key)
    fragments = set()
    for word in re.findall(r"[a-zA-Z]+|[가-힣]+", condition):
        fragments.add(word)
        for particle in ["으로", "에서", "은", "는", "이", "가", "의", "와", "과", "랑", "를", "을", "도", "만", "로"]:
            if word.endswith(particle):
                fragments.add(word[:-len(particle)])
    found = []
    for fragment in fragments:
        value = name_key(fragment)
        minimum = 2 if re.fullmatch(r"[가-힣]+", value) else 3
        if len(value) < minimum or value in {"the", "and", "feat", "디제이", "엠씨"}:
            continue
        owners = set().union(*(ids for word, ids in words.items() if value in word))
        if len(owners) == 1:
            key = next(iter(owners))
            found.append((fragment, key, names[key]))
    return found


def resolve_people(condition, catalog):
    aliases = read_json(ROOT / "artist_aliases.json")
    from .catalog import artists
    for artist in artists():
        aliases.setdefault(artist["name"], []).extend(artist.get("aliases", []))
    people = {}
    for song in catalog:
        for field in FIELDS:
            for artist in song[field]:
                people.setdefault(name_key(artist["name"]), artist["name"])
    variants = []
    for key, name in people.items():
        extras = next((values for canonical, values in aliases.items() if name_key(canonical) == key), [])
        for variant in set([name, *extras]):
            variants.append((variant, key, name))
    variants.extend(partial_name_variants(condition, variants))
    occupied = []
    matches = []
    for variant, key, name in sorted(variants, key=lambda v: len(name_key(v[0])), reverse=True):
        for match in name_pattern(variant).finditer(condition):
            if any(match.start() < end and start < match.end() for start, end in occupied):
                continue
            occupied.append(match.span())
            matches.append((match.start(), match.end(), key, name))
    canonical = remainder = condition
    for start, end, key, name in sorted(matches, reverse=True):
        canonical = canonical[:start] + name + canonical[end:]
        remainder = remainder[:start] + " " + remainder[end:]
    return {"condition": canonical, "remainder": remainder,
            "people": {key: name for _, _, key, name in matches}}


def participation_matches(song, people, fields=None):
    fields = fields or list(FIELDS)
    return all(any(name_key(a["name"]) == key for field in fields for a in song[field]) for key in people)


def structured_people_search(resolved, catalog):
    """이름/참여 역할만 있는 조건은 모델 없이 전수 검색. 복합 조건은 기존 경로로 보냅니다."""
    if len(resolved["people"]) != 1:
        return None
    remaining = resolved["remainder"].casefold()
    # 부정·추가 조건·역할 간 논리 연산은 단순 참여 조회로 축약하지 않습니다.
    if re.search(r"제외|아닌|않|말고|없는|없이|빼|not\b|without|except|\bor\b|또는|이고|이면서", remaining):
        return None
    role_patterns = {
        "featured_artists": r"피처링|피쳐링|featur(?:ed|ing)?|\bfeat\.?",
        "producers": r"프로듀서|프로듀싱|프로듀스|produc(?:er|ed|ing|tion|e)",
        "writers": r"작사\s*[·/및과]?\s*작곡|작사|작곡|공동\s*작곡|songwriter|writer|written|compos(?:er|ed|ition)",
        "primary_artists": r"주\s*아티스트|메인\s*아티스트|primary\s*artist|main\s*artist",
    }
    roles = [field for field, pattern in role_patterns.items() if re.search(pattern, remaining)]
    if len(roles) > 1:
        return None
    for pattern in role_patterns.values():
        remaining = re.sub(pattern, " ", remaining)
    filler = r"참여한|참여했던|참여|함께한|같이한|관련된|관련|모든|전체|노래들|노래|곡들|곡|목록|리스트|찾아줘|찾아주세요|찾기|검색해줘|검색|알려줘|알려주세요|보여줘|보여주세요|추천해줘|협업한|협업|작업한|작업|the|all|songs?|tracks?|music|find|show|list|please|with|by|as|on|me|in|a|of|collaborations?"
    remaining = re.sub(r"\b(?:" + filler + r")\b", " ", remaining)
    remaining = re.sub(r"[\s\W_]+", "", remaining)
    # 한글 조사만 남은 단순 요청도 처리합니다.
    if remaining and not re.fullmatch(r"[이가은는의와과을를로으에서해준한]+", remaining):
        return None
    accepted = []
    for song in sorted(catalog, key=lambda s: (s["title"].casefold(), s["song_id"])):
        if not participation_matches(song, resolved["people"], roles or None):
            continue
        names = list(resolved["people"].values())
        fields = [f for f in (roles or FIELDS) if any(name_key(a["name"]) in resolved["people"] for a in song[f])]
        text = index_text(song)
        quotes = [line for line in text.splitlines() if any(line.startswith(FIELDS[f] + ":") for f in fields)]
        accepted.append({"song": song, "reason": f"{', '.join(names)}의 참여가 {', '.join(FIELDS[f] for f in fields)} 정보에 확인됩니다.", "quotes": quotes})
    return accepted
