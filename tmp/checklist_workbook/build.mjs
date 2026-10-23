import fs from 'node:fs/promises';
import { FileBlob, SpreadsheetFile } from '@oai/artifact-tool';

const root = 'C:/Users/SSAFY/Desktop/music_pjt';
const source = 'C:/Users/SSAFY/Desktop/체크리스트_배포용/2회차_셀프·상호_체크리스트_backup.xlsx';
const outputDir = `${root}/outputs/checklist-evaluation-20261023`;
const support = `${root}/tmp/checklist_workbook`;
const assessment = JSON.parse(await fs.readFile(`${root}/평가결과/체크리스트_항목별_평가.json`, 'utf8'));
const wb = await SpreadsheetFile.importXlsx(await FileBlob.load(source));
const sheet = wb.worksheets.getItem('체크리스트');
await fs.mkdir(outputDir, {recursive:true});
const before = await wb.render({sheetName:'체크리스트',range:'B2:I12',scale:1,format:'png'});
await fs.writeFile(`${support}/before.png`,new Uint8Array(await before.arrayBuffer()));
if (process.argv.includes('--preview-only')) process.exit(0);

sheet.getRange('C3').values = [['셀프']];
sheet.getRange('C4').values = [['미기재(작성자 확인 필요)']];
sheet.getRange('C5').values = [['Codex(AI 기술점검, 상호 점검 아님)']];
sheet.getRange('C6').values = [[new Date('2026-10-23T00:00:00Z')]];
sheet.getRange('C6').setNumberFormat('yyyy-mm-dd');

const notes = {
1:'1,047곡·song_meta 1,047건, 저장 텍스트 전부 일치. 공개 962곡. music_docs 218건은 별도 문서 청크.',
2:'실제 문서·저장 벡터로 임시 DB에 두 번 색인. 두 번 모두 1,047건. 운영 DB 변경·새 GMS 호출 없음.',
3:'과거 실측: 검색어 3개, 후보 7개 중 선별 3개·제외 4개. 현재 회귀 테스트 통과. 이번 LLM 재호출 아님.',
4:'과거 실제 캐시 재사용 기록 및 현재 테스트 통과. 같은 질문 두 번에 검색·다운로드는 각 1회. 시간 비교는 20번 미확인.',
5:'현재 대표 저장 문서 기준 청킹 1000/200은 8개, 500/100은 16개. 과거 다른 문서 구성의 12/25와 구분.',
6:'실제 현재 DB·기존 질문 임베딩 사용. 동일 질문에 Top-k 2/5가 근거 2개/5개 반환. 새 임베딩 호출 없음.',
7:'LangGraph 업무 노드 retrieve·generate 두 개. START→retrieve→generate→END 확인.',
8:'과거 실제 답변 번호·출처 목록 일치. 현재 허위 인용 제거 테스트 통과. 메타데이터/외부 문서 출처 구분.',
9:'과거 실내 온도 질문에 확인 불가·출처 0개·인용 없음 안내 확인. 현재 렌더링 테스트 통과. 신규 LLM 실행 아님.',
10:'현재 AppTest에서 곡 A 대화 후 B로 변경 시 대화가 분리됨. song_id별 이력 저장.',
11:'한영·부분 이름·역할 조건 및 가상 ID/근거 없는 인용 제외 테스트 통과. 비정형 조건의 전수 정답 보장 아님.',
12:'과거 Be Here 협업 가이드에 참여 역할과 근거 1번 표시. 현재 차트 근거 테스트도 통과. 신규 LLM 실행 아님.',
13:'생각중.../Thinking...·키/색인 누락 안내 테스트 통과. 실제 키와 운영 색인은 삭제하지 않고 모의 상황으로 검증.',
14:'음악 정보·참여진·차트 도메인. 건강·금융 등 고위험 판단을 제공하지 않아 적용하지 않음.',
15:'현재 제출 기록상 F2013 미선택. 웹/HTML·CSS·JS 컴포넌트는 있으나 선택 심화로 채점하지 않음.',
16:'F2014 MMR 미선택. 현재 유사도 검색·본문 중복 제거는 있음. 중복 제거를 MMR로 인정하지 않음.',
17:'F2015 미선택. 동일 질문 5개 이상 비RAG/RAG 비교는 미수행. 향후 선택 시 보완 필요.',
18:'F2015 미선택. 미수행 사실은 문서에 있으나 실제 비교 결과 보고서를 제출한 것은 아님.',
19:'현재 제출 기록상 F2016 미선택. 출처 종류 표시 자체는 구현되어 8번에서 확인.',
20:'과거 2.3초·3.15초 응답 기록은 있으나 동일 질문의 첫/캐시 재사용 전체 시간을 비교한 최신 증빙 부족.',
21:'소스·문서·제출 ZIP 270개 검사에서 실제 키 노출 0건. .env Git 제외·오류 안내 확인. Git 과거 이력 제외.',
22:'수집·정규화·문서·색인/저장·검색/생성·서비스·UI 모듈 분리 확인.',
23:'Apple 수집 장애 모의에서 요청 1회, 재시도 0회. 전체 외부 경로의 재시도 정책 보완 필요. Genius·위키 재시도는 있음.',
24:'README에 Genius·Apple·위키·비공식 차트 출처와 이용 제약 기록. 모든 자료의 재배포 허가 완료 판정은 아님.',
25:'필수 F2001~F2012는 대표 사례·현재 회귀 검증에서 통과. 심화 미선택. 비기능/제출물 보완까지 끝났다는 뜻은 아님.',
26:'캡처는 다수 존재하나 번호별 필수 증빙·현재 버전·누락 여부 대조 미완성. 제출 전 H열과 실제 첨부 파일 대조 필요.',
27:'제출 ZIP에 최근 music_catalog/covers/artist_portraits 모듈 누락. 문서 통계도 이전 버전. 실제 교육생 셀프·상호 점검 필요.'
};
const evidence = {
1:'평가증빙.json: data_and_index',2:'평가증빙.json: reindex_twice',
3:'live-document-checks.json; 테스트 로그',4:'live-document-checks.json; 테스트 로그',
5:'평가증빙.json: rechunk_current_code',6:'평가증빙.json: top_k_current_code',
7:'pipeline.py: build_graph; 평가증빙.json',8:'english-answer.png; 테스트 로그',
9:'live-service-checks.json; 테스트 로그',10:'test_app: chat_history_is_separated',
11:'test_discovery; test_answers',12:'live-service-checks.json; test_charts',
13:'english-thinking.png; test_app',14:'음악 프로젝트 도메인',
15:'제출산출물/03_검증결과.md',16:'pipeline.py; 요구사항 진행 현황',
17:'제출산출물/03_검증결과.md',18:'제출산출물/03_검증결과.md',19:'app.py: SOURCE_LABELS; 검증결과.md',
20:'과거 실측 있음; 첫/두 번째 비교 미확인',21:'평가증빙.json: secret_scan; test_app',
22:'music_domain 모듈 구성',23:'평가증빙.json: apple_retry_audit',24:'README.md; docs/sources.md',
25:'이 파일 1~13번; 테스트 124개 통과',26:'docs/screenshots; 검증결과.md',27:'제출 ZIP·현재상태.json·검증 문서'
};
const rows = assessment.items.map(item=>[item.status,evidence[item.number].replaceAll('평가증빙.json','현재프로젝트_평가증빙.json').replaceAll('테스트 로그','자동테스트.log'),notes[item.number]]);
sheet.getRange('G9:I35').values = rows;
sheet.getRange('G9:I35').format.wrapText = true;
sheet.getRange('G9:I35').format.verticalAlignment = 'center';
for (const item of assessment.items) {
  const length = notes[item.number].length;
  sheet.getRange(`B${item.row}:I${item.row}`).format.rowHeight = Math.max(82,Math.ceil(length/16)*12+12);
}
// 상호 점검 전용 피드백 칸은 원본대로 비워 두어 교육생 점검을 대신하지 않음.
wb.recalculate();
const summary = await wb.inspect({kind:'table',range:'체크리스트!C37:F42',include:'values,formulas',tableMaxRows:6,tableMaxCols:4,maxChars:1800});
console.log(summary.ndjson);
const errors = await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#NUM!|#SPILL!|#CALC!',options:{useRegex:true,maxResults:20},maxChars:1000});
console.log(errors.ndjson);
for (const [name,range] of [['top','B2:I14'],['middle','B15:I27'],['bottom','B28:I46']]) {
  const preview=await wb.render({sheetName:'체크리스트',range,scale:1,format:'png'});
  await fs.writeFile(`${support}/${name}.png`,new Uint8Array(await preview.arrayBuffer()));
}
const output = `${outputDir}/평가완료_AI코어2회차_프로젝트_체크리스트.xlsx`;
await (await SpreadsheetFile.exportXlsx(wb)).save(output);
console.log('Saved '+output);
