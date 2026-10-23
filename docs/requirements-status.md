# 요구사항 진행 현황

2026-10-21 기준. 완료는 필수 구현과 대표 실행 검증을 마쳤다는 뜻이며,
전체 곡·모든 질문의 정답 보장이나 최종 제출 완료를 뜻하지 않는다.

| 번호 | 상태 | 실행 근거 |
|---|---|---|
| F2001 | 완료 | 실제 205곡 정규화·출처·검색 텍스트 검증 |
| F2002 | 완료 | GMS 임베딩 205건. 저장 텍스트 일치, 재색인 두 번 후 205건 유지 |
| F2003 | 완료 | 실제 검색어 JSON 3개, 선택 곡 자체 검색어 포함 |
| F2004 | 완료 | 위키 7후보 중 3선별·4제외, 원문 수집 및 캐시 재사용 |
| F2005 | 완료 | music_docs 12청크, 설정 변경 시 25청크, 복원 시 12청크 |
| F2006 | 완료 | 메타데이터 포함, 곡 ID 검색 필터, 중복 제거, Top-k 2/5 비교 |
| F2007 | 완료 | LangGraph retrieve→generate, 자료 없는 실내 온도 질문에 확인 불가 |
| F2008 | 완료 | 실제 인용한 출처만 표시, 허위 번호의 주장 제외, 인용 없음 안내 |
| F2009 | 완료 | 실제 브라우저 채팅, AppTest로 곡별 대화 분리 확인 |
| F2010 | 완료 | Be Here 협업 가이드, 주/피처링/참여진 근거 안내 |
| F2011 | 완료 | Method Man 피처링 2항목, 2035년 발매 0항목, 카드→대화 이동 |
| F2012 | 완료 | 진행 상태·자료·오류 안내, 키/색인 누락 테스트. 위험 도메인 면책 해당 없음 |
| F2013~F2016 | 미선택 | 심화 과제는 아직 선택·제출 완료하지 않음 |

## 비기능 요구사항

| 번호 | 상태 | 근거 / 제한 |
|---|---|---|
| NF2001 | 대표 질문 확인 | 기존 자료 질의 약 2~4초. 신규 수집·동시 부하는 추가 검증 필요 |
| NF2002 | 완료 | Genius·위키 응답·완료 수집·임베딩 캐시. 실제 재실행 확인 |
| NF2003 | 구현 확인 | 환경변수와 .env, Git 제외. Git 과거 이력 검사는 아직 해당 없음 |
| NF2004 | 구현·화면 확인 | 키·프롬프트 전문·traceback 비표시, 사용자용 오류로 변환 |
| NF2005 | 완료 | 수집/정규화, 임베딩/저장, 문서, 검색/생성, 서비스, UI 분리 |
| NF2006 | 구현·호출 확인 | 호출 간격·재시도·위키 연락처 User-Agent. 장시간 429 장애 주입은 추가 필요 |
| NF2007 | 부분 완료 | URL·개정 ID·라이선스 종류 기록. Genius 저장·재배포 이용 조건 최종 검토 필요 |

## 실행 증거

- data/processed/index_report.json, reindex_report.json: 실제 임베딩 및 중복 검증.
- data/documents/genius_32841.json: 실제 검색어·후보·선별/제외·원문·청크 기록.
- data/verification/live-document-checks.json: 캐시, 청킹 변경, Top-k, 실제 위키 근거 답변.
- data/verification/live-service-checks.json: 확인 불가·협업·조건 탐색 결과.
- data/verification/release-date-conflict.json: 날짜 상충 시 출처별 원문 제시.
- docs/rag-graph.mmd: 실제 그래프 출력.
- docs/screenshots/app-overview.png: 브라우저 화면 캡처.
- 자동 테스트 34개 통과, pip check 통과.
- 한영 답변 및 무의미 입력 검증: data/verification/language-input-checks.json.
- 앨범 배경과 한국어 설명: data/verification/design-localization-checks.json 및 screenshots/album-background-brown-sugar.png.

## 남은 작업

1. 데이터 이용 조건 최종 확인 및 출처 문서 보완.
2. 심화 기능 선택과 기본 결과 비교.
3. 더 많은 곡·질문에 대한 정확도 검토 및 상세 캡처 보강.
4. 제공 셀프/상호 체크리스트와 최종 제출 묶음 정리. 상호 점검은 실제 다른 교육생 확인이 필요하다.
