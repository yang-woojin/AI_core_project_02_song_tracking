"""원본 체크리스트·앱을 변경하지 않는 오프라인 평가 증빙."""
from pathlib import Path
import sys
import json
import os
import re
import tempfile
import zipfile
import subprocess
from unittest.mock import patch
from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from music_domain.settings import config, songs, read_json, write_json
from music_domain.domain import index_record
from music_domain.store import database, index_metadata
from music_domain.documents import chunks
from music_domain.pipeline import retrieve, build_graph
from music_domain.llm import digest, ServiceError
from music_domain.curation import core_songs

OUT = ROOT/'평가결과/증빙'
OUT.mkdir(parents=True, exist_ok=True)
settings = config()
catalog = songs()
report = {'checked_at': '2026-10-23', 'new_gms_calls': 0}
with database(settings) as db:
    meta = db.get_collection(settings['metadata_collection'])
    stored = meta.get(include=['documents', 'metadatas', 'embeddings'])
    identity = dict(meta.metadata)
    documents = db.get_collection(settings['documents_collection'])
    report['collections'] = {settings['metadata_collection']:meta.count(),settings['documents_collection']:documents.count()}
    document_types = documents.get(include=['metadatas'])['metadatas']
expected = [index_record(s) for s in catalog]
found = dict(zip(stored['ids'], stored['documents']))
report['data_and_index'] = {'loaded':len(catalog), 'public':len(core_songs(catalog, ROOT)),
    'unique_song_ids':len({s['song_id'] for s in catalog}),
    'matched_texts':sum(found.get(r['id']) == r['document'] for r in expected),
    'missing_ids':[r['id'] for r in expected if r['id'] not in found],
    'example_index_text':next(r['document'] for r in expected if r['id']=='genius:32841')}
vectors = {doc:list(vector) for doc,vector in zip(stored['documents'],stored['embeddings'])}
class ExistingVectors:
    endpoint = identity['embedding_endpoint']
    def embed(self, texts):
        return [vectors[t] for t in texts]

# 실제 색인 함수에 이미 준비된 실제 벡터를 공급. 원본 DB 대신 임시 DB 사용.
with tempfile.TemporaryDirectory(dir=ROOT/'tmp') as folder:
    temporary = Path(folder)
    write_json(temporary/'data/processed/placeholder.json', {})
    (temporary/'data/processed/song_meta.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in expected),encoding='utf-8')
    isolated = {**settings, 'chroma_directory':str(temporary/'chroma')}
    with patch('music_domain.store.ROOT', temporary):
        first = index_metadata(isolated, ExistingVectors(), progress=None)
        second = index_metadata(isolated, ExistingVectors(), progress=None)
    report['reindex_twice'] = {'method':'현재 실제 문서·실제 저장 벡터로 임시 DB에서 index_metadata 두 번 실행; 외부 임베딩 재호출 없음',
                              'first':first,'second':second,'passed':first==second and second['matched_count']==len(catalog)}

live = read_json(ROOT/'data/verification/live-document-checks.json')
manifest = read_json(ROOT/'data/documents/genius_32841.json')
song = next(s for s in catalog if s['song_id']=='genius:32841')
normal = chunks(song, manifest['documents'], settings)
small = chunks(song, manifest['documents'], {**settings,'chunk_size':500,'chunk_overlap':100})
report['rechunk_current_code'] = {'song_id':song['song_id'],'default_1000_200':len(normal),'changed_500_100':len(small),'passed':len(normal)!=len(small)}
report['document_collection_history'] = {k:live.get(k) for k in ['question','queries','selected_ids','rejected_ids','cache_reused','reindex_ids_match','chunks_default','chunks_500_100']}

class CachedQuestion:
    endpoint = identity['embedding_endpoint']
    def embed(self, texts):
        return [read_json(ROOT/'data/embedding_cache'/(digest([self.endpoint,settings['embedding_model'],t])+'.json'))['embedding'] for t in texts]
try:
    results = {str(k):retrieve(song['song_id'], live['question'], {**settings,'top_k':k}, CachedQuestion()) for k in [2,5]}
    report['top_k_current_code'] = {k:[{'id':e['id'],'number':e['number'],'source_type':e['source_type'],'title':e['title']} for e in value] for k,value in results.items()}
except (OSError, ValueError) as error:
    report['top_k_current_code'] = {'unconfirmed':type(error).__name__}
report['graph_nodes'] = sorted(n for n in build_graph(settings, CachedQuestion()).get_graph().nodes if not n.startswith('__'))
answer = live.get('answer',{})
if answer:
    cited = {int(v) for v in re.findall(r'\[(?:근거|Evidence) (\d+)\]', answer.get('answer',''))}
    listed = {s['number'] for s in answer.get('sources',[])}
    report['historical_answer_citations'] = {'cited':sorted(cited),'listed':sorted(listed),'passed':cited==listed,
                                             'source_types':sorted({s['source_type'] for s in answer.get('sources',[])})}
service = read_json(ROOT/'data/verification/live-service-checks.json')
report['historical_unknown'] = {k:service['unknown'].get(k) for k in ['answer','sources','notice','elapsed_seconds']}
report['historical_collaboration'] = {k:service['collaboration'].get(k) for k in ['answer','elapsed_seconds']}

# 실패한 Apple 메타데이터 요청의 실제 시도 횟수. 네트워크는 사용하지 않음.
from music_domain.music_catalog import AppleCatalog
with tempfile.TemporaryDirectory(dir=ROOT/'tmp') as folder, patch('music_domain.music_catalog.ROOT',Path(folder)), \
     patch('music_domain.music_catalog.urlopen',side_effect=URLError('audit simulated outage')) as request, \
     patch('music_domain.music_catalog.time.sleep'):
    try:
        AppleCatalog().get('search',term='audit-offline-retry',entity='album')
    except ServiceError:
        pass
    report['apple_retry_audit'] = {'simulated_failure':True,'request_attempts':request.call_count,
                                    'retries_after_failure':max(0,request.call_count-1)}

# 실제 키는 값·검색어·로그로 출력하지 않고 메모리에서만 비교.
secrets = [os.environ.get(k,'').strip() for k in ['GMS_KEY','GENIUS_ACCESS_TOKEN','OPENAI_API_KEY']]
secrets = [v.encode() for v in secrets if len(v)>=12]
leaks, scans = [], 0
excluded = {'.venv','.git','node_modules','data','tmp','평가결과','__pycache__'}
extensions = {'.py','.md','.json','.toml','.yaml','.yml','.txt','.log','.js','.mjs','.css','.html','.ps1'}
for path in ROOT.rglob('*'):
    rel = path.relative_to(ROOT)
    if any(p in excluded for p in rel.parts) or not path.is_file() or path.name=='.env':
        continue
    if path.suffix in extensions:
        raw = path.read_bytes()
        scans += 1
        if any(s in raw for s in secrets):
            leaks.append(str(rel))
    elif path.suffix=='.zip':
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():
                if member.is_dir():
                    continue
                raw = archive.read(member)
                scans += 1
                if any(s in raw for s in secrets):
                    leaks.append(str(rel)+'!'+member.filename)
report['secret_scan'] = {'files_and_archive_members_checked':scans,'leak_paths':leaks,
    'scope':'현재 소스·문서·제출 압축본; .env, 실행 데이터·캐시·가상환경 및 Git 과거 이력 제외',
    'env_gitignored':subprocess.run(['git','check-ignore','.env'],cwd=ROOT,capture_output=True).returncode==0}
with zipfile.ZipFile(ROOT/'제출산출물/04_구현소스코드.zip') as archive:
    members = archive.namelist()
    module_check = {module:any(name.endswith(module) for name in members) for module in
                    ['music_domain/music_catalog.py','music_domain/covers.py','music_domain/artist_portraits.py']}
report['existing_submission'] = {'snapshot':read_json(ROOT/'제출산출물/증빙/현재상태.json').get('raw_songs'),
                                'latest_modules_present_in_zip':module_check,
                                'files':[str(p.relative_to(ROOT)) for p in (ROOT/'제출산출물').iterdir() if p.is_file()]}
write_json(OUT/'현재프로젝트_평가증빙.json',report)
print(json.dumps({k:v for k,v in report.items() if k not in ['historical_collaboration','document_collection_history','historical_unknown','historical_answer_citations']},ensure_ascii=False,default=str))
