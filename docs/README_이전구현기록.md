# Neo Soul · Music Notes

Neo Soul 아티스트의 주 아티스트 곡과 피처링 참여곡을 탐색하고, Genius·위키백과 근거로 답하는 음악 지식 서비스입니다.
Python 3.10+ / Streamlit / LangGraph / ChromaDB / SSAFY GMS를 사용합니다.

## 현재 구현

- F2001~F2012 필수 기능 구현과 대표 시나리오 검증 완료.
- 첫 화면은 중앙 아티스트 검색창입니다. 검색 결과에서 선택하면 기존 곡 목록·상세·대화 형식으로 연결됩니다.
- 장르 분류 후보 168개를 그대로 검색하지 않고, 대표 활동·음반에서 네오 소울이 중심인 19개 명의만 검색합니다. `neo_soul_core.json`에 선정 근거·출처·한글 별칭을 기록했습니다. 전 세계의 완전한 명단은 아닙니다.
- 홈 자동완성·전체 목록·등록 후보·곡 목록·조건 탐색에 같은 선정 범위를 적용합니다. 후보 분류 갱신만으로 검색 대상이 자동 확장되지 않습니다.
- 기존 카탈로그를 보존하고 Erykah Badu·Maxwell의 첫 페이지를 추가해 총 292곡. song_meta도 292건 검증 완료.
- Genius 등록 아티스트는 D’Angelo, Erykah Badu, Maxwell, D’Angelo and the Vanguard. 나머지도 검색 결과에서 선택해 Genius 확인과 첫 페이지 수집을 진행할 수 있습니다.
- ‘아티스트 탐색’에서 한글·영어·부분 이름 검색, Genius 후보 확인·신규 등록, 다음 최대 50곡 수집을 지원합니다.
- ‘곡 목록’에서 전체/아티스트별 범위, 주 아티스트/피처링 필터, 곡·앨범 검색과 커버 카드를 제공합니다.
- Brown Sugar 대표 질문으로 Genius 자료 1건 + 위키백과 문서 3건, music_docs 12청크 확보.
- 외부 문서는 질문할 때 선택 곡에 대해 수집합니다. 전 곡의 문서를 미리 확보한 상태는 아닙니다.
- 곡별 채팅, 협업 가이드, 자연어 조건 탐색, 실제 인용한 근거의 제목·원문·출처 구분 제공.
- 곡 검색·선택 시 앨범 커버가 페이지 배경과 곡 카드에 표시됩니다. 앨범 이미지가 없으면 곡 이미지로 대체합니다.
- 기존 설명 51건과 새로 열어본 곡의 설명을 한국어로 번역/캐시해 보여줍니다. 원문은 그대로 보존하며 곡명·인명은 원어를 유지합니다.
- 문서에 없는 내용은 확인되지 않는다고 안내. 발매일 질문은 출처별 기록을 원문으로 구분합니다.
- 영어 질문에는 Thinking...과 영어 답변/Evidence 인용, 한국어 질문에는 생각중...과 한국어 답변을 제공합니다.
- 한글 자모·영어 자음 나열 등은 검색 전에 차단합니다. 한국어는 ‘확인할 수 없습니다.’, 영어는 ‘Unable to verify.’를 표시합니다.
- Billboard HOT 100 주간 차트: 발매 구간 순위·당시 1위·곡의 최고 순위와 관측 진입 주수 제공. 확장 카탈로그에서 정확히 매칭한 19곡에 차트 이력을 연결했습니다.
- HOT 100 전체 곡을 앨범 커버 카드로 탐색하고 곡별 순위 이력·앨범·참여진·한국어 설명을 상세 창에서 확인합니다. 주간 100곡을 10곡씩 표시하며 검색과 발매 후 12주·6주·3주·1주 선택을 지원합니다.
- 차트 기간을 바꾸면 해당 구간의 최고 순위·진입 주수·그래프·주간 기록·상세 창을 함께 갱신합니다. 주간 순위 카드는 선택 구간의 마지막 주를 기본으로 표시합니다.
- 조건 탐색은 등록된 인물 별칭의 한글·영어·혼용 표기를 통일합니다. 이름/역할 검색은 참여진 전체를 대조해 모든 해당 곡을 표시합니다.
- 한 인물에 대응하는 부분 이름(premier/프리미어, badu/바두)도 전체 이름과 같은 결과로 검색합니다.
- 자동 테스트 75개 통과. 심화 기능·상호 체크리스트·최종 제출 묶음은 남아 있습니다.

## 실행

프로젝트 루트에서 실행합니다. 이 작업 환경에는 `.venv`와 지정 버전 패키지를 설치했습니다.

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

브라우저 주소: http://127.0.0.1:8501

새 환경에서는 다음 명령으로 준비합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`.env.example`을 참고해 `.env`에 다음 값을 설정합니다. 기존 .env는 덮어쓰지 마세요.

| 변수 | 용도 |
|---|---|
| GENIUS_ACCESS_TOKEN | Genius Client Access Token. 곡 수집용 |
| GMS_KEY | GMS 채팅·임베딩용 키. Genius 토큰과 다름 |
| OPENAI_BASE_URL | https://gms.ssafy.io/gmsapi/api.openai.com/v1 |
| WIKIMEDIA_CONTACT | 위키백과 User-Agent에 넣는 연락 이메일 또는 공개 프로젝트 URL |

키와 연락처는 화면에 표시하지 않습니다. `.env`는 Git 제외 대상입니다.
위키 연락처가 없으면 화면에서 외부 문서 수집을 비활성화하고 기존 색인으로 대화할 수 있습니다.
실제 GMS 호출에는 크레딧이 사용됩니다. 같은 텍스트의 임베딩과 완료된 수집 결과는 캐시합니다.

## 화면 사용

1. 첫 화면에서 아티스트를 검색합니다. 아티스트를 선택해 곡 목록으로 이동하고 곡을 고르면 기존 상세 화면으로 연결됩니다. 상세 화면 상단의 ‘곡 검색’도 유지됩니다.
2. 질문을 입력하거나 ‘협업 가이드 만들기’를 누릅니다.
3. 답변의 [근거 N]과 ‘답변에 사용한 근거’에서 제목·원문 링크·출처를 확인합니다.
4. ‘조건 탐색’에서 피처링·앨범·연도 등의 조건을 입력합니다.
5. 검색 카드의 ‘이 곡으로 대화하기’를 눌러 선택 곡의 대화로 이동합니다.
6. ‘아티스트 탐색’에서 아티스트를 찾고 ‘아티스트의 곡 보기’로 이동합니다. 등록 목록 밖의 아티스트는 ‘Genius에서 아티스트 검색·등록’에서 실제 후보와 선정 근거를 확인해 추가합니다.
7. ‘곡 목록’에서 아티스트·참여 역할·곡명·앨범을 검색합니다. 미수집 곡은 다음 최대 50곡 수집으로 추가할 수 있습니다.

Neo Soul 분류는 프로젝트가 선정한 아티스트 목록입니다. Genius의 장르 검색 결과나 모든 곡의 장르 확정으로 표시하지 않습니다.
새 곡의 설명은 열어볼 때 한국어로 번역하며, 곡 색인 누락이 있으면 질문 시 해당 곡부터 보완합니다.
저장 후 색인만 실패했다면 ‘곡 목록 → 검색 색인 관리’에서 갱신할 수 있습니다.

대화 기록은 현재 브라우저 세션 안에서 곡별로 유지됩니다. 브라우저 세션이 끝나면 유지되지 않습니다.
자료에 없는 분위기·감정·제작 의도는 추측하지 않습니다.
정상적인 짧은 단어와 질문, 곡명·인명, BPM·R&B 같은 음악 약어는 입력할 수 있습니다.
명백한 자모·자음 반복은 로컬 검사로 즉시 차단하고, 나머지는 GMS로 의미를 판별한 뒤 수집·검색을 시작합니다.
언어는 질문 기준으로 판별합니다. 같은 곡에서 한국어와 영어 질문을 번갈아 입력해도 각 질문에 맞춰 답합니다.

## 데이터 준비 명령

가상환경을 활성화하면 아래 `python` 명령을 그대로 쓸 수 있습니다.
활성화하지 않으면 `python` 대신 `.\.venv\Scripts\python.exe`를 사용하세요.

```powershell
python -m music_domain search "D'Angelo"
python -m music_domain collect --artist-id 2270 412248
python -m music_domain validate
python -m music_domain index
python -m music_domain verify-index
python -m music_domain status
python -m music_domain localize
python -m music_domain charts-sync
python -m music_domain charts --song-id genius:32841 --question "발매 후 12주 차트와 1위 곡"
```

곡 화면의 ‘빌보드 HOT 100 · 차트와 발매 당시 음악’을 펼치면 순위 그래프와 커버가 있는 전체 순위 카드를 볼 수 있습니다.
차트 날짜·순위 페이지를 선택하거나 곡명·아티스트로 검색하고 ‘상세 보기’를 누르세요.
‘차트 기간’에서 발매 후 12주·6주·3주·1주를 선택하면 해당 구간의 주간 차트만 표시합니다.
채팅에서 ‘빌보드 최고 순위와 몇 주 진입했는지 알려줘’, ‘발매 당시 TOP 10’,
‘What was its Billboard peak?’, ‘1995년 8월 차트 최고 순위’를 질문할 수 있습니다.
차트 수치는 SQLite에서 계산하며 생성 모델이 순위를 추정하지 않습니다.
자료 범위·버전·매칭 규칙과 운영 제한은 [차트 구현 문서](docs/hot100.md)를 참고하세요.

2270은 D’Angelo, 412248은 D’Angelo and the Vanguard입니다.
새 곡을 수집한 뒤 localize 명령을 실행하면 새 설명만 한국어로 번역합니다.
번역은 data/translations/ko에 저장하며 같은 설명은 GMS를 재호출하지 않습니다.
목록을 끝까지 순회한 뒤 주 아티스트/피처링 역할을 곡 상세의 ID로 확인합니다.
같은 제목이어도 Genius 곡 ID가 다르면 보존합니다. 여러 아티스트는 한 명령에 모두 전달하세요.
collect/import 성공 시 기존 processed 데이터셋과 Genius 곡 ID로 병합합니다. 공동 참여곡은 중복 저장하지 않고 참여 관계를 보존합니다.
색인은 고정 ID로 upsert합니다. 입력에서 제외된 기존 곡을 자동 삭제하지는 않습니다.

기존 Genius JSON은 `python -m music_domain import "곡정보.json"`으로 가져올 수 있습니다.
곡 객체 배열, songs 배열 객체, 곡 상세/목록 API 응답, 이 도구의 songs.json을 지원합니다.
목록 응답만 가져오면 설명·참여진이 부족할 수 있습니다. 가져오기 자체는 API를 호출하지 않습니다.

## CLI 질의와 문서 수집

```powershell
python -m music_domain documents --song-id genius:32841 --question "Brown Sugar의 제작 배경과 참여진을 알려줘"
python -m music_domain ask --song-id genius:32841 --question "이 곡의 프로듀서는 누구야?"
python -m music_domain ask --song-id genius:32841 --question "이 곡의 발매일은 언제야?" --skip-collect
python -m music_domain discover "Method Man이 피처링으로 참여한 곡"
python -m music_domain graph
```

config.json에서 임베딩·채팅 모델, 청크 크기/중복 길이, Top-k, 호출 간격 등을 조정합니다.
GMS가 기본이며 직접 OpenAI를 쓰려면 llm_provider를 openai로 바꾸고 OPENAI_API_KEY를 설정합니다.
임베딩 모델/호출 주소를 바꾸면 새 컬렉션명을 사용하세요.

## 주요 파일

| 경로 | 내용 |
|---|---|
| app.py | Streamlit 화면 |
| music_domain/genius.py, domain.py | 곡 수집·정규화 |
| music_domain/llm.py, store.py | GMS 호출·임베딩 캐시·Chroma 저장 |
| music_domain/documents.py, prompts.py | 검색어 추출·선별·원문 수집·청킹 |
| music_domain/pipeline.py | LangGraph retrieve/generate, 근거 번호 검증 |
| music_domain/service.py | 질의응답·조건 탐색·협업 가이드 |
| music_domain/presentation.py, localization.py | 앨범 커버 화면·한국어 설명 캐시 |
| data/processed/ | 곡 데이터·색인 입력·품질/재색인 보고서 |
| data/documents/ | 곡별 검색어·후보·선별·원문·청크 기록 |
| data/verification/ | 실제 GMS 실행 결과와 검증 자료 |
| data/raw/, data/wiki_cache/, data/pipeline_cache/, data/embedding_cache/ | 재호출 방지용 캐시 |
| data/chroma/ | 두 컬렉션의 영구 저장소 |

검증: `python -m unittest discover -s tests -v`, 의존성: `python -m pip check`.
테스트용 벡터/문서는 임시 폴더에 분리하며 실제 데이터셋에 포함하지 않습니다.
AppTest는 외부 모델을 대체하여 화면 흐름을 검사하고, 실제 GMS 검증은 별도 JSON으로 기록했습니다.

## 문서와 남은 점검

- [요구사항 진행 현황](docs/requirements-status.md)
- [도메인 설계](docs/domain-design.md)
- [RAG 파이프라인 설계](docs/rag-pipeline.md)
- [실제 데이터 수집 결과](docs/collection-result.md)
- [검증 결과·체크리스트](docs/validation.md)
- [출처와 이용 조건 기록](docs/sources.md)

필수 구현 완료와 최종 제출 완료는 구분합니다. 외부 데이터 이용 조건의 최종 검토,
심화 과제 선택, 추가 질문에 대한 정확도 점검, 상호 체크리스트와 제출용 캡처 정리가 남았습니다.
Genius의 설명을 독립적으로 검증된 사실로 단정하지 않으며, 메타데이터 재문서화와 독립 문헌을 구분합니다.
