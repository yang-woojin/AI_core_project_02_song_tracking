"""오늘의 구현과 로컬 검증으로 제출 문서를 갱신. 체크리스트 3개는 수정하지 않음."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
import build_submission as build
from music_domain.settings import songs, read_json
from music_domain.curation import core_songs
from music_domain.covers import verified_cover
from music_domain.artist_directory import directory_artists
from music_domain.artist_portraits import artist_portrait

PROTECTED = ['05_2회차_셀프_체크리스트.xlsx', '05_2회차_상호_체크리스트.xlsx', '05_2회차_체크리스트.zip']


def revise(path, replacements, append=''):
    text = path.read_text(encoding='utf-8')
    for before, after in replacements:
        text = text.replace(before, after)
    path.write_text(text.rstrip() + '\n' + append, encoding='utf-8')


def main():
    protected = {name: hashlib.sha256((build.OUT / name).read_bytes()).hexdigest() for name in PROTECTED}
    build.OUT.mkdir(exist_ok=True)
    build.EVIDENCE.mkdir(exist_ok=True)
    s = build.snapshot()
    raw = songs()
    active = core_songs(raw, ROOT)
    s['song_providers'] = dict(Counter(song.get('source_type', 'genius') for song in raw))
    s['verified_cover_songs'] = sum(bool(verified_cover(song)) for song in active)
    s['default_cover_songs'] = len(active) - s['verified_cover_songs']
    s['artist_portraits_local'] = sum(artist_portrait(a).startswith('data:image/') for a in directory_artists())
    s['external_llm_rerun'] = False
    s['verification_scope'] = '오프라인 회귀 테스트, 현재 DB 직접 대조, 기존 2026-10-23 평가 증빙 재사용; 신규 외부 API 및 GMS 호출 없음'
    build.write('증빙/현재상태.json', json.dumps(s, ensure_ascii=False, indent=2))
    audit = read_json(ROOT / '평가결과/증빙/현재프로젝트_평가증빙.json')
    keep = ['checked_at', 'new_gms_calls', 'collections', 'reindex_twice', 'rechunk_current_code',
            'top_k_current_code', 'graph_nodes', 'apple_retry_audit']
    evidence = {key: audit[key] for key in keep if key in audit}
    evidence['scope'] = '2026-10-23 기존 기술 점검 기록의 발췌. 이번 문서 갱신에서 재실행한 결과가 아님. 현재 데이터는 현재상태.json 참조.'
    build.write('증빙/오늘기술검증.json', json.dumps(evidence, ensure_ascii=False, indent=2))
    for function in [build.build_requirements, build.build_rag, build.build_validation,
                     build.build_readme, build.build_source_guide, build.build_index]:
        function(s)
    build.historical_evidence()
    common = [
        ('공식 셀프 체크리스트는 아직 받지 않았다는 사용자 확인에 따라 이번 작성에서 제외한다.', '공식 체크리스트 양식은 수령했다. 기존 셀프·상호 엑셀과 체크리스트 ZIP은 사용자 요청으로 수정하지 않는다. 실제 사람의 점검 완료 여부는 별도 확인한다.'),
        ('공식 셀프 체크리스트는 미수령으로 사용자 요청에 따라 작성에서 제외했다.', '공식 양식은 수령했다. 기존 셀프·상호 엑셀 및 체크리스트 ZIP은 이번 갱신에서 제외하며, 실제 사람 점검의 완료를 대신 선언하지 않는다.'),
        ('공식 셀프 체크리스트는 미수령으로 제외했다. 수령 뒤 제공 양식에 맞춰 별도 제출해야 한다.', '공식 양식은 수령했으며 체크리스트 3개 파일은 원본 그대로 보존한다. 실제 작성자의 셀프 확인과 다른 교육생의 상호 점검 완료는 별도 확인이 필요하다.'),
        ('공식 셀프 체크리스트는 아직 수령하지 않아 제외했다.', '공식 양식은 수령했고 기존 체크리스트 파일은 이번 수정에서 제외했다.'),
        ('| 공식 셀프 체크리스트 | 미수령. 사용자 요청으로 이번 작성에서 제외 |', '| 공식 셀프·상호 체크리스트 | 기존 05번 엑셀 2개 및 ZIP 1개 보존. 이번 갱신 대상 제외 |'),
        ('| 5 | 셀프 체크리스트 | 별도 파일을 만들지 않음 | 공식 양식 미수령, 사용자 요청에 따라 이번 범위 제외 |', '| 5 | 셀프·상호 체크리스트 | 기존 05번 엑셀 2개와 ZIP | 양식 수령. 사용자 요청에 따라 파일 수정 제외 |'),
        ('5. 공식 셀프 양식을 받은 뒤 별도로 자체 점검하고 실제 상호 점검 결과를 추가한다.', '5. 보존된 공식 양식의 실제 작성자 셀프 확인 및 교육생 상호 점검 완료 여부를 별도로 확인한다.'),
        ('아티스트 수가 아니라 고유 Genius 곡 ID 수.', '아티스트 수가 아니라 공급자 접두사를 포함한 고유 곡 ID 수.'),
        ('Genius 곡 ID로 항목을 구분하고', 'Genius/Apple 공급자별 곡 ID로 항목을 구분하고'),
        ('선택 곡 Genius 자체 문서를 항상 포함', '선택 곡의 공급자별 자체 문서를 항상 포함'),
        ('Genius 자체 자료는 메타데이터와 동일 출처', '공급자 자체 자료는 해당 공급자 메타데이터와 동일 출처'),
        ('Genius 자체 자료와 위키 문서를 구분하지만', 'Genius/Apple 자체 자료와 위키 문서를 구분하지만'),
        ('네오 소울 중심 아티스트의 곡과 협업 관계를 찾고, Genius 메타데이터와 위키백과 문서에 근거해 답하는', '네오 소울 중심 아티스트의 곡과 협업 관계를 찾고, Genius·Apple 카탈로그 메타데이터와 위키백과 문서에 근거해 답하는'),
        ('앨범 커버는 곡과 대화에만 적용.', '앨범 커버를 화면 배경에 쓰는 것은 곡과 대화에 한정한다. 곡 목록의 썸네일은 공식 카탈로그와 대조한 커버를 표시한다.'),
        ('이 파일 및 제출산출물/README.md', '이 파일 및 제출산출물/06_README.md'),
        ('[README.md](README.md)', '[06_README.md](06_README.md)'),
    ]
    for path in [*build.OUT.glob('*.md'), ROOT / 'README.md']:
        revise(path, common)

    additions = f'''
## 오늘까지 반영한 추가 기능

Genius 수집 실패 또는 곡이 적은 아티스트는 Apple 공개 카탈로그로 보완한다. 공급자별 ID와 출처를 보존하며 서로 다른 공급자의 같은 제목은 중복 수집을 막고 라이브·리믹스 등 버전은 구분한다. 수집 버튼은 다음 최대 50개 신규 곡을 저장하며 앨범 및 트랙의 진행 위치를 기록한다. 다음 호출이 실패하면 기존 곡은 유지한다. Apple 수집곡에 미등록된 피처링·작사·프로듀서 역할을 추정해 채우지 않는다.

곡 카드에는 수록 앨범과 앨범 발매일·출처를 별도 표시한다. 확인된 공식 앨범 및 소속 트랙과 대조한 커버만 사용하며, 미확인·다운로드 실패는 기본 음표 SVG로 표시한다. 커버 아래의 ‘공식 앨범 커버’ 문구는 제거했다. 현재 공개 {s['public_songs']}곡 중 실제 표시 가능한 검증 커버는 {s['verified_cover_songs']}곡이고 나머지 {s['default_cover_songs']}곡은 기본 이미지 대상이다.

외부 링크는 확인된 코드 진행(ChordU 우선, TheoryTab view 보완), YouTube 음원·라이브 직접 영상 중 클릭 가능한 항목만 표시한다. 검색 결과 페이지 및 비활성 아이콘은 표시하지 않으며 모든 곡에 링크가 확보되었다고 주장하지 않는다. 아티스트 사진은 ID에 연결된 대표 이미지를 로컬에 고정하며 {s['artist_portraits_local']}/19개를 준비했다. India.Arie의 Genius S3 사진 경로도 허용된 rapgenius 경로로 제한해 지원한다.

GMS는 프로젝트 임베딩·RAG·문서 선별·번역에만 사용한다. MCP·플러그인·개발 에이전트 인증이나 모델 연결에 GMS 키를 등록하지 않는다. 규칙은 AGENTS.md에 기록했고 이번 문서 갱신에서는 GMS를 호출하지 않았다.
'''
    for name in ['01_요구사항정의서.md', '04_구현소스코드.md']:
        revise(build.OUT / name, [], additions)

    rag_path = build.OUT / '02_RAG파이프라인설계문서.md'
    revise(rag_path, [
        ('A[Genius 곡 상세 JSON]', 'A[Genius 또는 Apple 곡 상세 JSON]'),
        ('S[Genius 선택 곡 자체 문서: 항상 포함]', 'S[공급자별 선택 곡 자체 문서: 항상 포함]'),
        ('ID 기준으로 공동 주 아티스트와 피처링을 보존하고, 곡 ID로 병합한다.', 'Genius는 공동 주 아티스트와 피처링을 보존한다. Apple은 아티스트·앨범·트랙 ID를 대조해 보완한다. 공급자별 곡 ID로 병합하고 미등록 역할을 추정하지 않는다.'),
        ('| ID | genius:곡ID |', '| ID | genius:곡ID 또는 apple:트랙ID |'),
        ('`self_document(song)`의 Genius 자체 API 문서는', '`self_document(song)`의 Genius/Apple 자체 API 문서는'),
    ], '''
## 오늘의 수집 확장과 검증 구분

music_catalog.py가 Genius 실패·소량 수집을 Apple 공식 카탈로그로 보완한다. Apple 자체 문서는 apple_api_document, 메타데이터는 apple_music으로 표시하며 Genius 문서로 오인하지 않는다. self_document는 공급자별 출처 URL과 이용 조건을 유지한다. 앨범 정보·이미지·영상 링크의 확인은 수집 및 표시 기능이며 이들 링크를 열었다고 독립 외부 문서가 music_docs에 자동 색인되는 것은 아니다.

2026-10-23 기술 점검은 저장된 실제 벡터를 재사용한 임시 DB에서 index_metadata를 두 번 실행해 1047→1047 및 원문 일치를 확인했다. 현재 저장 원문 청킹은 1000/200에서 8개, 500/100에서 16개이며 과거 12/25개와 수집 원문 시점이 다르다. 실제 저장 벡터로 Top-k 2/5의 근거 수 2/5도 확인했다. 이는 신규 GMS 응답 생성이나 전곡 품질 최적화 실험이 아니다. 증빙은 증빙/오늘기술검증.json에 있다.
''')

    revise(build.OUT / '04_구현소스코드.md', [], '''
## 추가 모듈과 재현 명령

| 영역 | 파일 | 책임 |
|---|---|---|
| 보조 수집 | music_domain/music_catalog.py | Apple 아티스트·앨범·트랙 확인, 다음 50곡, 중복 제거 및 커서 저장 |
| 앨범 | music_domain/albums.py | 수록 앨범과 앨범 발매일·출처 확인 |
| 이미지 | music_domain/covers.py, artist_portraits.py | 공식 커버 대조·로컬 이미지 및 ID별 대표 사진 |
| 외부 링크 | music_domain/song_links.py, video_resolver.py | 확인된 코드 진행 및 YouTube 직접 영상 링크 |
| 기본 이미지 | music_domain/assets/default-album-cover.svg | 미확인 커버의 기본 음표 이미지 |
| 운영 스크립트 | scripts/supplement_artist_catalogs.py, verify_album_covers.py, prepare_artist_portraits.py | 저수집 아티스트 보완·커버·대표 사진 준비 |
| 제출 갱신 | scripts/refresh_submission.py | 최신 통계·문서·검증·소스 ZIP 갱신 및 체크리스트 보존 확인 |

```bash
python scripts/supplement_artist_catalogs.py --below 10
python -m music_domain index
python scripts/verify_album_covers.py
python scripts/prepare_artist_portraits.py
```

외부 메타데이터·이미지 접근 권한과 연결이 필요하다. 캐시만 대조하려면 커버 스크립트에 --offline을 추가한다. 호출 재시도 정책의 미충족 사항은 검증 문서에 기록했으며 이번 산출물 갱신에서 앱 동작을 수정하지 않았다.
''')

    revise(build.OUT / '03_검증결과.md', [
        ('현재 전체 텍스트 일치. 실제 205건 두 번 재색인은 과거 실행 기록', '현재 전체 텍스트 일치. 2026-10-23 실제 저장 벡터 재사용 임시 DB에서 1047건 두 번 재색인 통과'),
        ('과거 실제 기록 및 현재 단위 테스트', '과거 원문 12/25개와 구분해 오늘 저장 원문은 8/16개 확인'),
        ('Top-k 2/5에서 근거 목록 2/5 확인 | 과거 대표 1건, 품질 최적값 확정 아님', 'Top-k 2/5에서 근거 목록 2/5 확인 | 2026-10-23 저장 벡터 대표 1건 확인, 품질 최적값 확정 아님'),
    ], additions + '''
## 공식 체크리스트 기준의 보완 상태

기존 AI 평가의 27개 판정은 평가 시점 기록이다. 이번 작업은 문서·소스 ZIP의 누락 및 오래된 통계를 보완하며 평가 엑셀과 05번 파일을 덮어쓰지 않는다. 기존 총점·통과 수를 새 결과로 재사용하지 않는다.

| 항목 | 현재 확인 상태 | 남은 일 |
|---|---|---|
| NF2001 전체 응답 시간 | 과거 대표 실행 시간만 있음 | 같은 질문의 첫 실행/캐시 재사용 전체 시간 쌍 측정 |
| NF2006 외부 호출 정책 | 일부 미충족 | Apple 보조 수집과 일부 이미지 다운로드의 제한 재시도 구현 및 장애 검증 |
| 증빙 완결성 | 회귀 로그·기존 화면·현재 통계 포함 | 공식 항목별 필수 캡처의 현재성·누락 대조 |
| 제출물 최신성 | 이번 문서와 코드 ZIP 갱신 | 실제 작성자 셀프 확인과 교육생 상호 점검 완료 확인 |

실제 벡터 재색인·청킹·Top-k·Apple 실패 모의 실행의 기존 오늘 증거는 [오늘기술검증.json](증빙/오늘기술검증.json)을 참조한다. Apple 장애 모의 요청은 1회/재시도 0회였으므로 재시도 충족으로 표기하지 않는다. Windows 한글 임시 경로에서 HNSW 로딩 오류가 발생했던 점검은 ASCII 임시 경로에서 성공한 결과와 구분한다. 운영 DB의 장애로 판정한 것은 아니다.
''')

    readme_add = additions + '''
## 보조 카탈로그 및 미디어 준비

```bash
python scripts/supplement_artist_catalogs.py --below 10
python -m music_domain index
python scripts/verify_album_covers.py
python scripts/prepare_artist_portraits.py
```

홈 또는 아티스트 탐색에서 기존 등록 아티스트의 곡을 선택해 수집할 수 있다. Genius 실패 또는 곡 수가 적으면 Apple 보조 수집을 사용하며 한 번에 최대 50개 신규 곡을 추가한다. 확인된 URL이 없는 코드 진행·영상 버튼은 숨긴다. 새 환경은 수집·색인 후 미디어를 준비해야 현재 PC와 같은 표시가 가능하다.

| 추가 자료 | 사용 범위 | 출처 및 이용 조건 |
|---|---|---|
| Apple iTunes Search API | 곡·수록 앨범·발매일·공식 카탈로그 커버 | https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTuneSearchAPI/ . 공개 카탈로그 응답 사용. 이미지 등 프로모션 콘텐츠 조건 및 저작권은 별도로 적용되며 공개 API가 자유 재배포 허가를 의미하지 않음 |
| YouTube | 확인된 음원·라이브 영상 직접 링크 | https://www.youtube.com/static?template=terms . 영상 다운로드나 재배포 없음. 삭제·지역 제한에 따라 링크 재생 가능 여부는 달라질 수 있음 |
| ChordU 및 Hooktheory TheoryTab | 확인된 곡별 코드 진행 원문 링크 | https://chordu.com/ , https://www.hooktheory.com/theorytab . 외부 링크 제공이며 코드 진행 원문 전체를 수집·재배포하지 않음. 등록 곡 부족과 외부 변경 가능 |

Apple 경로의 호출 간격은 3.1초이나 일부 실패 재시도는 미구현이다. NF2006 전체 충족으로 표시하지 않는다. GMS 사용 제한은 AGENTS.md를 따른다.
'''
    revise(ROOT / 'README.md', [], readme_add)
    root_readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    local_readme = root_readme.replace('](제출산출물/', '](')
    build.write('README.md', local_readme)
    build.write('06_README.md', local_readme)
    build.write('증빙/체크리스트보존확인.json', json.dumps({'scope': '사용자가 갱신에서 제외한 3개 파일', 'sha256': protected}, ensure_ascii=False, indent=2))
    count, size = build.package_sources()
    assert all(hashlib.sha256((build.OUT / n).read_bytes()).hexdigest() == digest for n, digest in protected.items())
    print(json.dumps({'songs': s['raw_songs'], 'public': s['public_songs'], 'providers': s['song_providers'],
                      'covers': s['verified_cover_songs'], 'portraits': s['artist_portraits_local'],
                      'python_tests': s['python_tests'], 'source_files': count, 'zip_bytes': size,
                      'protected_files_unchanged': True}, ensure_ascii=False))


if __name__ == '__main__':
    main()
