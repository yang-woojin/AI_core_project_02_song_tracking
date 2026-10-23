from pathlib import Path
import hashlib,json,zipfile
root=Path.cwd(); out=root/'제출산출물'; word=root/'AI_Core_2차_제출용'
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
preserved=json.loads((out/'증빙/체크리스트보존확인.json').read_text(encoding='utf-8'))['sha256']
assert all(digest(out/n)==h for n,h in preserved.items())
assert digest(out/'04_구현소스코드.zip')==digest(word/'04_구현소스코드.zip')
assert (out/'README.md').read_bytes()==(out/'06_README.md').read_bytes()
manifest=json.loads((out/'증빙/소스파일목록.json').read_text(encoding='utf-8'))
assert all(digest(root/x['path'])==x['sha256'] for x in manifest['files'])
with zipfile.ZipFile(out/'04_구현소스코드.zip') as archive:
    for name in ['music_domain/music_catalog.py','music_domain/covers.py','music_domain/artist_portraits.py','music_domain/albums.py','music_domain/song_links.py','music_domain/video_resolver.py','AGENTS.md']:
        assert name in archive.namelist()
keys=[]
for line in (root/'.env').read_text(encoding='utf-8-sig').splitlines():
    key,_,value=line.partition('=')
    value=value.strip().strip(chr(34)+chr(39))
    if key.strip() in {'GMS_KEY','GENIUS_ACCESS_TOKEN','OPENAI_API_KEY'} and len(value)>=12: keys.append(value.encode())
for doc in word.glob('*.docx'):
    with zipfile.ZipFile(doc) as archive:
        assert archive.testzip() is None
        assert not any(secret in archive.read(n) for n in archive.namelist() for secret in keys)
for p in (out/'증빙').iterdir():
    assert digest(p)==digest(word/'증빙'/p.name)
print(json.dumps({'protected_files_unchanged':3,'source_zip_current':True,'new_modules_present':True,'word_files_verified':4,'word_secret_matches':0,'evidence_copies_identical':True},ensure_ascii=False))
