"""공식 기준 27개에 대한 기술 평가 보고서 생성. 원본 Excel은 변경하지 않음."""
from pathlib import Path
import sys
from collections import Counter
import json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from music_domain.settings import read_json, write_json

OUT = ROOT/'평가결과'
rubric = read_json(OUT/'증빙/평가기준.json')
audit = read_json(OUT/'증빙/현재프로젝트_평가증빙.json')
tests = read_json(OUT/'증빙/자동테스트결과.json')

# 판정은 제공 양식의 네 가지 결과만 사용. 배점은 임의로 만들지 않습니다.
judgments = {
1:('통과','이번 실행','현재프로젝트_평가증빙.json → data_and_index, collections','보관 곡 1,047건·고유 ID 1,047개·song_meta 1,047건, 문서 텍스트 1,047건 모두 일치. 공개 962곡과 보관 수의 차이는 선정 범위에 따른 것. music_docs 218건은 별도 외부 문서 청크이므로 곡 수와 같을 필요가 없음. 곡명·주/피처링·앨범·곡 발매일·참여진·설명이 포함됨.'),
2:('통과','이번 실행','현재프로젝트_평가증빙.json → reindex_twice','실제 1,047개 문서와 저장된 실제 벡터를 임시 DB에 index_metadata 함수로 두 번 색인. 첫 실행과 두 번째 모두 1,047건·텍스트 일치. 새 임베딩 호출과 운영 DB 변경 없이 검증.'),
3:('통과','과거 실측 + 현재 회귀 테스트','data/verification/live-document-checks.json; 자동테스트.log → test_query_always_includes_selected_song, test_pipeline_cache_rechunk_and_cross_song_isolation','대표 Brown Sugar 질문의 검색어 3개, 후보 7개 중 선별 3개·제외 4개 기록이 존재. 이번에는 외부 LLM으로 검색어를 새로 생성하지 않고 저장된 실제 결과와 현재 파이프라인 테스트를 대조함.'),
4:('통과','과거 실측 + 현재 회귀 테스트','data/verification/live-document-checks.json → cache_reused; 자동테스트.log → test_pipeline_cache_rechunk_and_cross_song_isolation','실제 기록에서 수집 캐시 재사용을 확인. 현재 테스트에서는 같은 질문 두 번에 검색·다운로드가 각각 한 번만 발생하고 동일 청크 ID를 재사용함. 실서비스의 첫/두 번째 전체 시간 비교는 20번에서 별도 미확인 처리.'),
5:('통과','이번 실행','현재프로젝트_평가증빙.json → rechunk_current_code','현재 저장된 Brown Sugar 문서에 현재 chunks 함수를 적용. 1000/200 설정은 8청크, 500/100은 16청크. 과거 문서 구성의 12/25와 구분함. 현재 실행은 청킹 결과를 계산했으며 재색인 동작은 현재 회귀 테스트에서도 확인.'),
6:('통과','이번 실행','현재프로젝트_평가증빙.json → top_k_current_code','실제 현재 Chroma와 기존 질문 임베딩을 사용해 같은 질문을 Top-k 2/5로 조회. 메타데이터 포함 2개/5개 근거를 반환하고 목록이 달라짐. 외부 임베딩 재호출 없음.'),
7:('통과','이번 실행 + 코드','현재프로젝트_평가증빙.json → graph_nodes; music_domain/pipeline.py → build_graph','실제 LangGraph 객체의 업무 노드는 retrieve·generate 두 개. START→retrieve→generate→END 구성 확인.'),
8:('통과','과거 실측 + 현재 회귀 테스트','현재프로젝트_평가증빙.json → historical_answer_citations; 자동테스트.log → test_only_cited_evidence_is_shown, test_invalid_evidence_claim_is_not_rendered; docs/screenshots/english-answer.png','저장된 실제 답변의 인용 번호와 사용 출처 번호가 일치. 현재 코드가 허위 번호를 제거하고 실제 사용한 근거만 표시함. UI의 메타데이터·위키백과·Apple·차트 출처 라벨을 구분함.'),
9:('통과','과거 실측 + 현재 회귀 테스트','현재프로젝트_평가증빙.json → historical_unknown; 자동테스트.log → test_unknown_answer_is_not_an_uncited_model_assertion','녹음 당시 실내 온도 질문에 확인되지 않는다고 답한 실제 기록이 있고 sources는 빈 배열, 인용된 근거가 없다는 안내가 존재. 현재 렌더링 회귀 테스트도 통과. 모든 자연어 질문의 무추측을 보장한 평가는 아님.'),
10:('통과','이번 UI 테스트','자동테스트.log → test_chat_history_is_separated_by_song','곡 A 대화 후 곡 B로 전환하는 Streamlit AppTest 통과. session_state의 conversations를 song_id별로 분리.'),
11:('통과','이번 실행 테스트 + 기존 실제 결과','자동테스트.log → test_discovery_rejects_fabricated_ids_and_quotes, test_discovery 계열; data/verification/discovery-language-checks.json; docs/screenshots/discovery-partial-badu.png','조건과 불일치한 가상 ID·근거 없는 인용을 제외하는 테스트 통과. 한글·영어·부분 이름 및 역할 조건을 구조화된 참여진과 대조. 분위기 등 비정형 조건의 전수 정답 검증까지 수행한 것은 아님.'),
12:('통과','과거 실측 + 현재 UI 테스트','현재프로젝트_평가증빙.json → historical_collaboration; 자동테스트.log → test_period_statistics_and_english_sources, test_english_question_uses_english_spinner','음악 도메인 특화 협업 가이드의 실제 Be Here 답변에 역할별 근거 1번이 표시됨. HOT 100 기능은 주간 출처와 통계를 함께 제시하는 회귀 테스트가 통과. 이번에 협업 가이드 LLM을 새로 호출하지 않음.'),
13:('통과','이번 UI 테스트','자동테스트.log → test_english_question_uses_english_spinner, test_missing_key_disables_chat_without_showing_exception, test_missing_index_disables_chat; docs/screenshots/english-thinking.png','진행 중 생각중.../Thinking... 표시와 키·색인 누락 안내 테스트 통과. 키 누락은 모의 연결 오류로, 색인 없음은 대체 카운트로 재현했으며 실제 키·운영 색인을 삭제하지 않음.'),
14:('해당없음','도메인 판정','현재 음악 정보·참여진·차트 도메인','건강·금융 등 고위험 판단을 제공하는 프로젝트가 아니므로 이 항목의 전문가 면책 안내는 적용하지 않음.'),
15:('해당없음','현재 선택 기록','docs/requirements-status.md; 제출산출물/03_검증결과.md','F2013을 선택한 심화로 선언한 기록이 없음. 웹 화면과 직접 작성한 HTML/CSS/JavaScript 컴포넌트는 존재하지만, 현재 제출 기록의 미선택 상태를 따른다. Streamlit 사용 자체를 실패 사유로 판정하지 않음.'),
16:('해당없음','현재 선택 기록 + 코드','music_domain/pipeline.py → retrieve; docs/requirements-status.md','MMR 검색 심화 미선택. 현재는 유사도 조회와 동일 본문 중복 제거를 사용하며 MMR 비교 자료는 없음. 중복 제거를 MMR로 인정하지 않음.'),
17:('해당없음','현재 선택 기록','제출산출물/03_검증결과.md → 4.6 RAG 전후 비교','F2015 미선택. 동일 질문 5개 이상의 비RAG/RAG 쌍 비교는 미수행. 향후 F2015를 선택하면 현재 상태로는 통과가 아님.'),
18:('해당없음','현재 선택 기록','제출산출물/03_검증결과.md','F2015 미선택에 따라 해당없음. 검증 문서에 미수행 사실은 기록되어 있으나 실제 5개 질문 비교 결과 보고서를 제출했다는 뜻은 아님.'),
19:('해당없음','현재 선택 기록 + 코드','app.py → SOURCE_LABELS; 제출산출물/03_검증결과.md → 심화','출처 종류 표시 자체는 구현되어 8번에서 확인했음. 다만 현재 제출 문서에서 F2016을 선택·비교 완료한 심화로 선언하지 않아 심화 항목은 미선택으로 분류. 실제 선택 여부를 바꾸려면 제출 문서도 일치시켜야 함.'),
20:('미확인','필요한 실측 부족','현재프로젝트_평가증빙.json → historical_unknown, historical_collaboration; docs/validation.md','과거 대표 응답 2.3초·3.15초 등은 있으나, 같은 대표 질문의 신규 수집 포함 첫 실행과 캐시가 있는 두 번째 전체 처리 시간을 나란히 측정한 최신 증빙은 확인하지 못함. 이번 오프라인 테스트 실행 시간을 실서비스 응답 시간으로 대체하지 않음.'),
21:('통과','이번 키 문자열 검사 + UI 테스트','현재프로젝트_평가증빙.json → secret_scan; 자동테스트.log → test_missing_key_disables_chat_without_showing_exception; .gitignore','현재 소스·문서·제출 ZIP의 270개 파일/구성원을 실제 설정 키 문자열과 대조해 유출 0건. .env가 Git 제외됨. 사용자용 예외 안내와 프롬프트 비표시 확인. 실행 캐시·가상환경·Git 과거 이력까지 감사한 것은 아님.'),
22:('통과','코드 구성','music_domain/genius.py, music_catalog.py, domain.py, documents.py, store.py, pipeline.py, service.py, catalog_ui.py, home_ui.py','수집·정규화·문서 처리·색인/저장·검색/생성·서비스·UI가 모듈로 분리되어 있음.'),
23:('실패','이번 장애 모의 실행 + 코드','현재프로젝트_평가증빙.json → apple_retry_audit; music_domain/music_catalog.py → AppleCatalog.get; music_domain/genius.py; music_domain/documents.py','Genius·위키백과에는 재시도·간격이 있고 GMS SDK도 제한 재시도를 설정함. 그러나 Apple 보조 수집은 URL 오류 모의 실행에서 요청 1회, 실패 후 재시도 0회였음. 일부 미디어 다운로드도 제한 재시도가 없음. 전체 외부 수집 경로 기준으로 재시도 조건을 일관되게 충족하지 못함. Apple의 3.1초 간격, 위키 연락처 헤더 구현은 별도로 확인.'),
24:('통과','문서 확인','README.md → 데이터 출처와 이용 조건; docs/sources.md; neo_soul_core.json','Genius·Apple·위키백과·비공식 HOT 100 자료의 출처와 이용 조건/제약을 기록함. 최종 재배포 권한 검토 미완료도 명시되어 있음. 이 판정은 기록 여부에 대한 것이며 모든 자료의 공개 재배포 허가를 받았다는 뜻은 아님.'),
25:('통과','위 필수 기능 결과 종합','본 보고서 1~13번; 자동테스트결과.json','필수 F2001~F2012는 대표 시나리오 및 현재 회귀 검증 범위에서 통과. F2013~F2016은 현재 제출 기록상 정식 미선택이므로 선택 심화 비교는 해당없음. NF2006 실패와 제출물 미완료가 있으므로 최종 제출 완료 판정은 아님.'),
26:('미확인','증빙 대조 미완성','docs/screenshots/; 제출산출물/03_검증결과.md; 원본 체크리스트 H열','실행 화면 캡처는 다수 존재하고 UI 결과를 확인할 수 있음. 그러나 공식 양식 항목별로 제출할 필수 캡처 목록·현재 버전 여부·누락이 없음을 확정하는 대조가 완성되지 않았음. 단순히 원본 양식이 비어 있다는 이유로 기능 실패로 판정하지 않고 증빙 완결성은 미확인 처리.'),
27:('실패','제출물 실제 확인','제출산출물/04_구현소스코드.zip; 제출산출물/03_검증결과.md; 제출산출물/증빙/현재상태.json','정의서·설계서·코드 ZIP·README·검증 문서는 있으나 현재 기능을 반영한 최신 묶음이 아님. ZIP에 music_catalog.py·covers.py·artist_portraits.py가 없고 검증 문서는 484건/98개 테스트 시점 내용이 남아 있음. 공식 양식의 실제 셀프·교육생 상호 점검 완료 기록도 없음. 이 AI 평가 보고서는 사람의 상호 점검을 대신하지 않음.')
}
items=[]
for source in rubric['items']:
    status,basis,evidence,note=judgments[source['number']]
    items.append({**source,'status':status,'verification':basis,'evidence':evidence,'note':note})
counts=Counter(i['status'] for i in items)
assert len(items)==27 and sum(counts.values())==27
write_json(OUT/'체크리스트_항목별_평가.json',{'date':'2026-10-23','counts':dict(counts),'items':items})

text='''# 음악 프로젝트 체크리스트 평가

평가일: 2026-10-23. 대상: 현재 music_pjt 프로젝트. 평가 방식: AI 기술 점검 및 저장된 실제 실행 증빙 검토.

제공된 공식 양식의 27개 항목과 통과·실패·미확인·해당없음 기준을 그대로 사용했다. 배점이 없는 양식이므로 임의의 100점 점수로 환산하지 않았다. 원본 Excel과 프로젝트 구현은 이번 평가에서 수정하지 않았다.

## 종합 판정

핵심 RAG 기능은 대표 사례에서 충족하지만, 외부 호출 정책과 제출물의 완결성은 보완이 필요하다.

| 결과 | 항목 수 | 번호 |
|---|---:|---|
'''
for status in ['통과','실패','미확인','해당없음']:
    numbers=', '.join(str(i['number']) for i in items if i['status']==status)
    text+=f'| {status} | {counts[status]} | {numbers} |\n'
text+='''
미기입은 없다. 해당없음에는 음악 도메인에 적용되지 않는 면책 항목 1개와 현재 제출 기록에서 정식 미선택인 심화 항목 5개가 포함된다. 해당없음을 실패나 획득 점수로 계산하지 않았다.

## 이번에 직접 확인한 내용

- 보관 곡 1,047건, 공개 대상 962곡. song_meta 1,047건의 저장 텍스트가 현재 코드가 만든 텍스트와 전부 일치했다. music_docs 218건은 별도의 문서 청크 수다.
- 현재 실제 문서와 기존 실제 임베딩을 임시 DB에 두 번 색인해 1,047건을 유지했다. 운영 DB에는 재색인하지 않았다.
- 현재 저장된 대표 문서의 청킹은 1000/200에서 8개, 500/100에서 16개였다. 과거 다른 문서 구성의 12/25와 섞어 쓰지 않았다.
- 현재 실제 DB와 기존 질문 임베딩으로 Top-k 2/5를 조회했으며 근거 목록이 2개/5개로 달라졌다.
- 자동 테스트 124개가 모두 통과했다. 평가용 테스트 실행에서 외부 HTTP 호출 시도는 0건이었다.
- 현재 소스·문서·소스 ZIP의 270개 파일/구성원에서 실제 API 키 문자열 노출이 발견되지 않았다. Git 과거 이력은 검사 범위에 포함하지 않았다.

GMS 키는 MCP에 등록하거나 전달하지 않았다. 새 GMS·위키·Apple API 호출 없이 기존 실제 자료와 캐시, 외부 호출을 대체한 테스트를 사용했다. 이번 생성형 답변을 새로 실행한 평가와는 구분한다.

이번 재색인 평가용으로 처음 만든 한글 임시 경로에서 Chroma 인덱스 로딩 오류가 발생했다. 실제 앱과 같은 ASCII 경로의 별도 임시 DB로 재실행해 두 번의 색인·텍스트 일치를 확인했다. 운영 DB의 오류로 단정하지 않았으며, Windows에서 저장 경로를 한글로 바꿀 경우 추가 검증이 필요하다.

## 27개 항목별 평가

각 번호는 원본의 체크리스트 시트 C열 번호와 같다. 원본 확인 항목은 E열, 확인 방법은 F열이다. 아래 통과 중 과거 실측을 함께 사용한 항목은 이번 날짜의 신규 LLM 실행으로 표시하지 않는다.

'''
for i in items:
    text+=f"### {i['number']}. {i['requirement']} — {i['status']}\n\n"
    text+=f"**원본 기준:** {i['criterion']}\n\n**확인 방법:** {i['method']}\n\n"
    text+=f"**평가:** {i['note']}\n\n**검증 구분:** {i['verification']}\n\n**증빙:** {i['evidence']}\n\n"
text+='''## 제출 전 보완 순서

1. **23번 외부 호출 정책:** Apple 보조 수집의 일시 장애·429·5xx에 제한 재시도와 대기 정책을 넣고 실패 모의 실행의 요청 횟수로 검증한다. 인증 실패·영구 4xx에는 무한 재시도를 하지 않는다. 미디어 조회는 메타데이터 수집과 구분해 정책을 정리한다.
2. **20번 응답 시간:** 동일한 대표 질문의 첫 실행과 캐시 재사용 실행을 각각 측정한다. 곡·질문·문서 캐시 상태·전체 초·실패/재시도 여부를 함께 기록한다. 테스트 전체 실행 시간을 앱 응답 시간으로 쓰지 않는다.
3. **26번 증빙 목록:** 공식 양식 번호별로 H열에 제출할 캡처/파일을 연결하고, 파일이 실제 제출 폴더 안에 있는지 대조한다. 옛 캡처라면 촬영일과 현재와 달라진 부분을 명시한다.
4. **27번 최신 제출물:** 현재 코드로 소스 ZIP과 문서 통계를 갱신한다. 공식 셀프 양식은 작성자가 직접 확인해 기입하고, 상호 양식은 실제 다른 교육생이 점검한 뒤 작성한다. 키·실행 캐시를 포함하지 않았는지 다시 확인한다.

심화를 제출하려면 먼저 선택 범위를 명확히 정한다. MMR은 유사도 검색과 비교해야 하고, F2015는 근거 없이는 틀리기 쉬운 동일 질문 5개 이상을 비RAG/RAG로 비교한 기록이 필요하다. 출처 종류 표시가 구현되어 있다는 이유만으로 모든 심화 기능이 완료됐다고 표시하지 않는다.

## 평가 증빙

- [현재 실행·색인·청킹·Top-k·장애 모의·키 검사 결과](증빙/현재프로젝트_평가증빙.json)
- [이번 자동 테스트 결과](증빙/자동테스트결과.json)
- [이번 테스트 상세 로그](증빙/자동테스트.log)
- [공식 기준 27개와 원본 파일 SHA-256](증빙/평가기준.json)
- [항목별 판정 JSON](체크리스트_항목별_평가.json)
- 기존 실제 GMS 결과: data/verification/live-document-checks.json, data/verification/live-service-checks.json.

새 파일의 증빙 경로는 평가결과/증빙 기준이고, 기존 코드·캡처·검증 자료의 경로는 프로젝트 루트 기준이다. 이 보고서는 AI 기술 평가이며 교육생 본인의 셀프 실행 확인이나 다른 교육생의 상호 점검 완료 기록으로 바꾸어 제출해서는 안 된다.
'''
(OUT/'프로젝트_체크리스트_평가.md').write_text(text,encoding='utf-8')
print(dict(counts))
print('Evaluation report and 27 item judgments saved')
