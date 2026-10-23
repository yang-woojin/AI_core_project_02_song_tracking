"""평가용 테스트: 외부 HTTP 요청을 차단하고 발생 횟수만 기록."""
import sys
from pathlib import Path
from unittest.mock import patch
import unittest
import json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tests'))
OUT = ROOT/'평가결과/증빙'
OUT.mkdir(parents=True,exist_ok=True)
attempts = []
def blocked(*args,**kwargs):
    attempts.append('external HTTP request blocked')
    raise RuntimeError('External HTTP disabled during checklist audit')
with (OUT/'자동테스트.log').open('w',encoding='utf-8') as log:
    with patch('httpx.Client.send',blocked), patch('urllib.request.urlopen',blocked):
        suite = unittest.defaultTestLoader.discover(str(ROOT/'tests'))
        result = unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
summary = {'tests_run':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),
           'external_http_attempts_blocked':len(attempts),'success':result.wasSuccessful()}
(OUT/'자동테스트결과.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print(summary)
