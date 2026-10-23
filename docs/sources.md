# 데이터 출처 기록

| 항목 | 값 |
|---|---|
| 제공처 | Genius |
| API | https://api.genius.com |
| 공식 문서 | https://docs.genius.com/ |
| 이용 약관 확인 대상 | https://genius.com/static/terms |
| API 사용 조건 확인 대상 | https://genius.com/static/api-terms |
| 구현 참고 | https://lyricsgenius.readthedocs.io/en/master/reference/api.html |
| 수집 내용 | 곡/아티스트 메타데이터, 곡 설명, 피처링 및 참여진 |
| 곡별 출처 | songs.json의 source_url |
| 수집 시각 | songs.json의 collected_at (UTC) |
| 이용 조건 검토 상태 | 미완료. 원문에서 저장·재배포·서비스 표시 조건 확인 필요 |

API 접근 토큰 발급을 콘텐츠 전체에 대한 재배포 허가로 취급하지 않는다.
가사 전문 스크래핑은 구현하지 않는다. Genius 설명을 독립적으로 검증된 사실로 단정하지 않는다.
추가 문서 출처는 실제 채택 시 이용 조건과 함께 기록한다.

## 구현에 사용한 공식 문서

- GMS 모델 가이드: https://gms.ssafy.io/web/guide/text-embedding-3-small
- GMS 공개 가이드 데이터: https://gms.ssafy.io/api/v1/guides
- OpenAI 임베딩: https://developers.openai.com/api/docs/guides/embeddings
- Chroma: https://docs.trychroma.com/docs/collections/add-data
- MediaWiki 검색: https://www.mediawiki.org/wiki/API:Search
- 위키백과 이용 조건: https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use
- 위키백과 문서별 source_url, revision_id와 license를 수집 기록에 저장한다.
- 위키 호출 전 WIKIMEDIA_CONTACT를 설정해 User-Agent에 연락 정보를 포함한다.
