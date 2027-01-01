"""Launch only the freshly built EXE in an empty directory on the Windows runner."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from build import ROOT, NAME, VERSION

with tempfile.TemporaryDirectory() as work:
    folder=Path(work)
    exe=folder/(NAME+'.exe')
    shutil.copyfile(ROOT/'dist'/exe.name,exe)
    env=os.environ.copy()
    for key in ('PYTHONHOME','PYTHONPATH','VIRTUAL_ENV'):
        env.pop(key,None)
    env['PATH']=os.pathsep.join(str(Path(env['WINDIR'])/d) for d in ('system32',''))
    proc=subprocess.run([str(exe),'--self-test'],cwd=work,env=env,timeout=140)
    result=folder/'acx-test-report.json'
    if not result.exists():raise RuntimeError(f'Missing self-test report. Exit code {proc.returncode}')
    data=json.loads(result.read_text(encoding='utf-8'))
    print(data,flush=True)
    assert proc.returncode==0 and data==dict(status='ok',version=VERSION,project='Holiday',ocr=True,ui=True)
