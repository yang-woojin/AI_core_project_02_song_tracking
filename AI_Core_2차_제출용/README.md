# ai_pjt_02_song tracking

**Neo Soul Music Notes** — 네오 소울 중심 아티스트의 곡·협업·배경을 근거와 함께 탐색하는 RAG 음악 지식 서비스.

작성 기준일: 2026-10-23. 프로젝트 표시 이름은 `ai_pjt_02_song tracking`이며 현재 로컬 작업 폴더는 `music_pjt`다.

## 제출 문서

| 산출물 | 위치 |
|---|---|
| 요구사항 정의서 | [01_요구사항정의서.docx](01_요구사항정의서.docx) |
| RAG 파이프라인 설계 | [02_RAG파이프라인설계문서.docx](02_RAG파이프라인설계문서.docx) |
| 검증 결과·요구사항 대조·상호 점검 상태 | [03_검증결과.docx](03_검증결과.docx) |
| 구현 소스 안내·실제 코드 압축본 | [04_구현소스코드.docx](04_구현소스코드.docx) |
| 공식 셀프·상호 체크리스트 | 기존 05번 엑셀 2개 및 ZIP 1개 보존. 이번 갱신 대상 제외 |
| README | 이 파일 및 제출산출물/06_README.md |

## 현재 기능과 데이터

- 검토한 18개 아티스트와 D’Angelo and the Vanguard 공동 명의를 합쳐 **19개 검색 명의**. 전 세계의 완전한 명단이 아니다.
- 전체 보관 1047곡 중 공개 탐색 962곡. song_meta 1047건, music_docs 218청크.
- 필수 F2001–F2012: 메타데이터 색인, 검색어 추출, 위키 후보 선별·수집·별도 색인, 근거 병합,
  LangGraph retrieve/generate, 인용 검증, 곡별 대화, 협업 가이드, 조건 탐색, 상태·오류 안내.
- 한영·별칭·부분 이름 검색, 빈 입력의 19개 자동완성, 언어별 답변과 대기 문구, 자모/자음 나열 입력 차단.
- 앨범 커버를 화면 배경에 쓰는 것은 곡과 대화에 한정한다. 곡 목록의 썸네일은 공식 카탈로그와 대조한 커버를 표시한다. 탐색에는 공통 블러 배경, 홈에는 회전 LP 디자인.
- 아티스트 대표 사진 고정, 위키백과 한국어 소개 내부 팝업·원문·판본·저장일.
- HOT 100 발매 후 12/6/3/1주 조회, 구간별 통계·주간 전체 곡 커버 카드와 상세, 선택 곡 확인 순위 주만 표시.
- 공식 심화 F2013–F2016은 완료로 선언하지 않는다. 프론트엔드 일부 요소는 구현했지만 별도 API 서버 분리·MMR·비RAG/RAG 5문항 비교·PDF 등 다중 문서 RAG 비교는 미구현/미수행이다.

## 실행 환경

Python 3.10+ 설계, 이번 검증은 Python 3.12.10에서 수행했다. `requirements.txt`의 지정 버전을 설치한다.
Windows에서는 Python 3.12 사용을 권장한다. Node.js는 JavaScript 테스트용이며 앱 구동에는 필요하지 않다.
서버 바인딩은 `.streamlit/config.toml`의 `127.0.0.1`이다.

### Git Bash에서 초기 설치

```bash
cd "/c/Users/SSAFY/Desktop/music_pjt"
python -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Windows PowerShell에서는 활성화 명령을 ` .\.venv\Scripts\Activate.ps1`로 바꾸거나,
활성화 없이 `.\.venv\Scripts\python.exe`로 아래 명령의 python을 대체한다.
다른 위치/이름으로 압축을 풀었다면 그 프로젝트 폴더에서 실행한다.

### 환경변수

`.env` 파일을 편집해 값을 입력한다. 실제 값은 문서·채팅·커밋에 넣지 않는다.

```dotenv
GENIUS_ACCESS_TOKEN=
GMS_KEY=
WIKIMEDIA_CONTACT=
OPENAI_BASE_URL=https://gms.ssafy.io/gmsapi/api.openai.com/v1
OPENAI_API_KEY=
```

`GENIUS_ACCESS_TOKEN`은 Genius access token, `GMS_KEY`는 별도의 SSAFY GMS 키다.
`WIKIMEDIA_CONTACT`에는 연락 이메일 또는 공개 프로젝트 URL을 넣는다. 요청 User-Agent에 포함된다.
기본 `config.json`은 GMS `gpt-4.1-mini`/`text-embedding-3-small`을 사용한다.
직접 OpenAI를 쓰려면 llm_provider를 openai로 바꾸고 OPENAI_API_KEY를 설정한다.
Genius 키를 LLM 키로 대신 사용하지 않는다.

### 새 환경에서 데이터 수집과 색인

소스 압축본에는 실제 키·수집 데이터·Vector DB가 없다. 압축을 풀었다고 기존 곡이 자동 복원되지는 않는다.
다음 명령을 **순서대로** 실행한다. 외부 서비스 권한·연결·GMS 크레딧이 필요하다.

```bash
python -m music_domain collect --artist-id 2270 412248
python -m music_domain validate
python -m music_domain index
python -m music_domain status
python -m music_domain charts-sync
python -m streamlit run app.py
```

브라우저에서 [로컬 사이트](http://localhost:8501)를 연다. charts-sync는 HOT 100을 사용할 때 필요한 별도 준비 단계다.
이미 이 PC의 data 폴더가 준비된 상태라면 재수집하지 않고 Streamlit 실행 명령만 사용해도 된다.

`collect`는 D’Angelo와 Vanguard의 주/피처링 참여곡을 병합한다.
다른 검토 아티스트는 홈 검색/전체 목록에서 선택해 Genius 확인 후 첫 최대 50곡을 수집한다.
추가 페이지는 해당 아티스트의 곡 목록에서 수집한다. 등록 대상은 검토 명단으로 제한한다.
API 접근이 제한되면 사용 권한이 있는 Genius 상세 JSON을 `python -m music_domain import "파일.json"`으로 가져온 뒤 색인할 수 있다.
모든 곡의 위키 문서는 미리 만들지 않으며, 대화 질문에서 필요 문서를 선별·수집한다.

### 대표 CLI 재현

```bash
python -m music_domain documents --song-id genius:32841 --question "Brown Sugar의 제작 배경과 참여진을 알려줘"
python -m music_domain ask --song-id genius:32841 --question "이 곡의 프로듀서는 누구야?"
python -m music_domain ask --song-id genius:32841 --question "녹음실 온도는 몇 도였어?" --skip-collect
python -m music_domain discover "Method Man이 피처링으로 참여한 곡"
python -m music_domain charts --song-id genius:32841 --question "HOT 100 최고 순위를 알려줘"
python -m music_domain graph
```

재색인 중복 검증: `python -m music_domain verify-index`. 전체 곡 설명 번역: `python -m music_domain localize`.
두 명령 모두 캐시를 활용하지만 미준비 데이터에는 임베딩/번역 비용이 발생할 수 있다.

## 화면 사용법

1. 홈에서 19개 연관 아티스트 중 선택하거나 한글/영문 이름을 입력한다.
2. 곡 목록에서 주/피처링 참여 범위를 선택하고 곡·앨범을 검색한다.
3. ‘이 곡으로 대화하기’를 선택해 질문하거나 협업 가이드를 요청한다.
4. ‘답변에 사용한 근거’에서 실제 인용 문서의 제목·URL·본문을 확인한다.
5. ‘조건 탐색’에서 인물 역할/연도/앨범 조건으로 곡을 찾고 대화로 이동한다.
6. 아티스트 소개 버튼은 외부 분류 사이트 대신 내부 위키백과 팝업을 연다.
7. HOT 100 패널을 열면 발매 구간을 고르고 당시 주간 전체 차트와 상세를 볼 수 있다.

기록 미확인은 ‘차트에 진입한 적 없음’을 뜻하지 않는다. 주간 기록 목록은 선택 곡의 확인 순위가 있는 주만 표시한다.

## 설정과 구조

| 항목 | 값 |
|---|---|
| 컬렉션 | song_meta / music_docs |
| 청킹 | 1000자 / 200자 중복 |
| 근거 수 | Top-k 5 |
| 그래프 | retrieve → generate |
| 검색어/선별 | 최대 3검색어 / 최대 4문서 |
| 키 저장 | 환경변수 또는 .env |

```text
app.py                        Streamlit 진입점
music_domain/                 수집·도메인·RAG·서비스·UI
music_domain/assets/          자동완성·LP·블러 배경
tests/                        Python/JavaScript 자동 테스트
config.json                   비밀값 없는 설정
neo_soul_core.json            검토 명단과 선정 근거
neo_soul_directory.json       원본 분류 후보·확인된 위키 ID
scripts/build_submission.py   현재 상태 대조·제출 문서/소스 묶음 생성
AI_Core_2차_제출용/             Word 제출 문서·검증 증빙·소스 압축본
```

## 검증

```bash
python -m unittest discover -s tests -v
node --test tests/test_artist_search.mjs
python -m pip check
```

2026-10-23 결과: Python **124개**, JavaScript **5개** 통과, 의존성 충돌 없음.
API/LLM 대체 테스트와 과거 실제 GMS 실행을 구분한 결과표·로그를 제출 문서에 포함했다.
데이터가 없는 새 환경에서는 로컬 데이터 기반 통합 테스트 전에 위의 수집·색인을 먼저 수행한다.
현재 검증 건수는 이 PC의 준비된 데이터와 지정 버전에 대한 결과다.

## 데이터 출처와 이용 조건

| 자료 | 사용 범위 | 출처·이용 조건 및 제출 처리 |
|---|---|---|
| Genius | 곡/아티스트·앨범·참여진·설명·이미지 주소 | [API 문서](https://docs.genius.com/), [이용 약관](https://genius.com/static/terms), [API 조건](https://genius.com/static/api-terms). 토큰 발급이 재배포 허가를 의미하지 않음. 약관 페이지 자동 확인 실패로 원문 저장/재배포 조건 최종 확인은 미완료. API 원본·DB·캐시와 실제 키는 압축본 제외. 가사 전문 스크래핑 없음 |
| 위키백과 | 곡 관련 문서, 아티스트 소개 | [Wikimedia 이용 조건](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use). 문서 URL·판본·기여자·이용 조건·번역 변경을 표시. 이미지 권리는 텍스트와 별개로 원문 파일 조건 확인 필요 |
| Billboard 제3자 아카이브 | HOT 100 주간 순위·날짜·곡명·아티스트 | [mhollingshead/billboard-hot-100](https://github.com/mhollingshead/billboard-hot-100). 공식 API가 아닌 공개 수집 자료. 고정 커밋 사용. 저장소 공개만으로 재배포 허가를 추정하지 않음. 원본·SQLite 제외 |
| 아티스트 선정 자료 | 대표 활동/음반에 따른 검색 명단 | neo_soul_core.json에 AllMusic·음반사 등 검토 출처와 편집적 선정 근거 기록. 원문 전체 복제 없음 |
| 로컬 디자인 | LP·공통 네오 소울 배경 | CSS 및 저장소 SVG로 구현, 외부 이미지 생성 서비스 사용 없음 |

HOT 100 로컬 스냅샷은 `453b1e4f3d476346a883a35f951600d14070d1de` 커밋의 1958-08-04–2026-10-17 자료다.
3559주·355887개 순위이며 13개 주에 일부 순위 누락이 있다.
최신 Billboard 공식 데이터 제공이나 Luminate 계약 데이터라고 표시하지 않는다.

## 제한과 남은 작업

- 독립된 외부 문서가 없는 곡이나 설명 없는 곡은 답변 범위가 제한된다.
- 곡과 동명 음반·리믹스·라이브·발매일 상충은 구분한다. 근거 인용이 있어도 모든 자연어 주장의 진실성을 보장하지 않는다.
- 공식 양식은 수령했고 기존 체크리스트 파일은 이번 수정에서 제외했다. 실제 교육생 상호 점검은 미수행으로 기록했다.
- 심화 전체 완료·공개 배포 권리·장시간 동시 부하 검증을 완료했다고 주장하지 않는다.
- .env, .venv, data의 API 원본/DB/번역·임베딩 캐시는 Git/소스 압축본에 포함하지 않는다.

## 오늘까지 반영한 추가 기능

Genius 수집 실패 또는 곡이 적은 아티스트는 Apple 공개 카탈로그로 보완한다. 공급자별 ID와 출처를 보존하며 서로 다른 공급자의 같은 제목은 중복 수집을 막고 라이브·리믹스 등 버전은 구분한다. 수집 버튼은 다음 최대 50개 신규 곡을 저장하며 앨범 및 트랙의 진행 위치를 기록한다. 다음 호출이 실패하면 기존 곡은 유지한다. Apple 수집곡에 미등록된 피처링·작사·프로듀서 역할을 추정해 채우지 않는다.

곡 카드에는 수록 앨범과 앨범 발매일·출처를 별도 표시한다. 확인된 공식 앨범 및 소속 트랙과 대조한 커버만 사용하며, 미확인·다운로드 실패는 기본 음표 SVG로 표시한다. 커버 아래의 ‘공식 앨범 커버’ 문구는 제거했다. 현재 공개 962곡 중 실제 표시 가능한 검증 커버는 742곡이고 나머지 220곡은 기본 이미지 대상이다.

외부 링크는 확인된 코드 진행(ChordU 우선, TheoryTab view 보완), YouTube 음원·라이브 직접 영상 중 클릭 가능한 항목만 표시한다. 검색 결과 페이지 및 비활성 아이콘은 표시하지 않으며 모든 곡에 링크가 확보되었다고 주장하지 않는다. 아티스트 사진은 ID에 연결된 대표 이미지를 로컬에 고정하며 19/19개를 준비했다. India.Arie의 Genius S3 사진 경로도 허용된 rapgenius 경로로 제한해 지원한다.

GMS는 프로젝트 임베딩·RAG·문서 선별·번역에만 사용한다. MCP·플러그인·개발 에이전트 인증이나 모델 연결에 GMS 키를 등록하지 않는다. 규칙은 AGENTS.md에 기록했고 이번 문서 갱신에서는 GMS를 호출하지 않았다.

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

## 이 폴더의 제출 구성

README를 제외한 제출 문서는 Word(.docx) 4개로 제공합니다. 실제 구현 코드는 04_구현소스코드.zip에 있으며, 표의 소스 경로는 압축을 푼 프로젝트 기준입니다. 검증 로그와 집계 JSON은 증빙 폴더에 포함했습니다. 기존 체크리스트 엑셀 2개와 ZIP 1개는 제출산출물 폴더에 있으며 이번 갱신에서 수정하지 않았습니다.
