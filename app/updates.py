"""Public stable GitHub Releases. No credentials. No in-place overwrites."""
import json,os,io,zipfile,stat,re,shutil,tempfile,threading,urllib.request
from pathlib import Path
from version import VERSION

REPO='thntx/ACX-Auto-Raids'
KEY='560be64e153bc30537f714c01e57cc4d9f6b5a21f1aec6b0f5d8de3fce6a4ca3'
STORE=(Path(os.environ['LOCALAPPDATA']) if os.name=='nt' else Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share')))/'acx-auto-raids'/'versions'
MAX=32*1024*1024
def number(version):
    if not isinstance(version,str) or not re.fullmatch(r'(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}',version):
        raise ValueError('Versión no válida')
    return tuple(map(int,version.split('.')))

def fetch(url,limit):
    req=urllib.request.Request(url,headers={'User-Agent':'ACX-Auto-Raids/'+VERSION,'Accept':'application/json' if 'api.github.com' in url else 'application/octet-stream'})
    with urllib.request.urlopen(req,timeout=12) as res:
        if not res.geturl().startswith('https://'):raise ValueError('URL')
        data=res.read(limit+1)
        if len(data)>limit:raise ValueError('Tamaño')
        return data

def latest():
    info=json.loads(fetch('https://api.github.com/repos/'+REPO+'/releases/latest',1024*1024))
    if info.get('draft') or info.get('prerelease'):return None
    tag=info['tag_name']
    if not tag.startswith('v') or number(tag[1:])<=number(VERSION):return None
    names={f['name'] for f in info['assets'] if f.get('state')=='uploaded'}
    archive='ACX-Auto-Raids-'+tag+'.zip'
    if not {archive,archive+'.sig'}<=names:raise ValueError('Faltan archivos de la versión.')
    return tag[1:]

def install(ver):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if number(ver)<=number(VERSION):raise ValueError('Versión anterior.')
    url='https://github.com/'+REPO+'/releases/download/v'+ver+'/ACX-Auto-Raids-v'+ver+'.zip'
    signature=fetch(url+'.sig',64)
    data=fetch(url,MAX)
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(KEY)).verify(signature,b'ACX-Auto-Raids/v'+ver.encode()+b'\0'+data)
    STORE.mkdir(parents=True,exist_ok=True,mode=0o700)
    dst=STORE/ver
    work=Path(tempfile.mkdtemp(dir=STORE))
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files=archive.infolist()
            if len(files)>300 or sum(f.file_size for f in files)>MAX*3:raise ValueError('Tamaño')
            for f in files:
                name=f.filename.split('/')
                if (len(name)<2 or name[0]!='ACX-Auto-Raids' or stat.S_ISLNK(f.external_attr>>16)
                    or any(not re.fullmatch(r'[A-Za-z0-9_ .-]+',n) or n.endswith((' ','.')) for n in name)):
                    raise ValueError('Ruta')
                path=work.joinpath(*name[1:])
                path.parent.mkdir(parents=True,exist_ok=True)
                with path.open('xb') as stream:stream.write(archive.read(f))
        for filename in ['ACX Auto Raids.py','app/version.py','app/studio.py','app/win_host.py','app/Curse.html','app/updates.py','app/ocr/eng.traineddata']:
            if not (work/filename).is_file():raise ValueError('Paquete incompleto')
        if (work/'app/version.py').read_text(encoding='utf-8').strip()!="VERSION = '"+ver+"'":raise ValueError('Versión')
        work.rename(dst)
        return dst
    finally:
        if work.exists():shutil.rmtree(work)

class Updater:
    def __init__(self,publish):
        self.publish=publish
        self.lock=threading.Lock()
        self.available=None
        self.ready=None
    def request(self,action):
        import diagnostics as diag
        if not self.lock.acquire(False):return
        diag.event("update.start",install=action=="install")
        def work():
            msg='Ya tienes la última versión.'
            try:
                if self.ready:msg='Actualización instalada. Cierra y vuelve a abrir ACX Auto Raids.'
                elif action=='install' and self.available:
                    install(self.available)
                    self.ready=self.available
                    self.available=None
                    msg='Versión '+self.ready+' instalada. Cierra y vuelve a abrir ACX Auto Raids.'
                else:
                    self.available=latest()
                    if self.available:msg='Ya puedes instalar la versión '+self.available+'.'
            except Exception:
                diag.fault('update',level='warning')
                msg=('No se pudo verificar o instalar la actualización. Se conserva tu versión.'
                    if action=='install' else 'No se pudo comprobar GitHub. Puedes seguir usando la aplicación.')
            finally:
                self.lock.release()
            diag.event('update.finish',available=self.available,ready=self.ready)
            self.publish(kind='updates',version=VERSION,available=self.available,ready=self.ready,text=msg)
        threading.Thread(target=work,daemon=True).start()
