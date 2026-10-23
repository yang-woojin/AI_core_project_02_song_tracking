from pathlib import Path
import sys, unittest
from unittest.mock import patch
root=Path.cwd()
sys.path.insert(0,str(root))
sys.path.insert(0,str(root/'tests'))
attempts=[]
def blocked(*args,**kwargs):
    attempts.append(True)
    raise RuntimeError('External HTTP disabled during submission verification')
with (root/'docs/submission-python-tests.log').open('w',encoding='utf-8') as log:
    with patch('httpx.Client.send',blocked),patch('urllib.request.urlopen',blocked):
        suite=unittest.defaultTestLoader.discover(str(root/'tests'))
        result=unittest.TextTestRunner(stream=log,verbosity=2).run(suite)
print({'tests':result.testsRun,'passed':result.wasSuccessful(),'external_http_attempts':len(attempts)})
if not result.wasSuccessful() or attempts: sys.exit(1)
