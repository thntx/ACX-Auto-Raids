"""Launch the newest installed stable edition or the bundled copy."""
import os,sys,runpy
from pathlib import Path

def start():
    root=Path(__file__).resolve().parent
    app=root/'app'
    sys.path.insert(0,str(app))
    from updates import VERSION,STORE,number
    best=number(VERSION)
    del sys.modules['updates'],sys.modules['version']
    if STORE.is_dir() and '--bundled' not in sys.argv:
        for folder in STORE.iterdir():
            try:version=number(folder.name)
            except ValueError:continue
            if version>best and (folder/'app/version.py').is_file():
                best,app=version,folder/'app'
    sys.path[0]=str(app)
    import diagnostics
    diagnostics.start(STORE.parent)
    diagnostics.event('app.launch',bundled=app==root/'app')
    try:
        runpy.run_path(str(app/('win_host.py' if os.name=='nt' else 'studio.py')),run_name='__main__')
    except Exception as exc:
        diagnostics.fault('launcher',exc)
        raise
    finally:
        diagnostics.stop()

if __name__=='__main__':start()
