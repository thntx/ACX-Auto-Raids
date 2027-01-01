"""Local diagnostics. Only pass known game labels, counters and app events.
No screenshots, arbitrary OCR, raw UI payloads, window titles or recorded keys.
"""
import atexit
import json
import os
import platform
import queue
import re
import secrets
import sys
import tempfile
import threading
import time
import zipfile
from collections import Counter, deque
from datetime import datetime, timezone
from pathlib import Path
from version import VERSION

APP=Path(__file__).resolve().parent
LIMIT=4*1024*1024
KEEP=10
FORMAT=1
_current=None
_hooks=False
_files=re.compile(r'acx-\d{8}-\d{12}-[0-9a-f]{8}\.jsonl')
_CLEAN=re.compile(r'(?i)https?://\S+|(?:[A-Z]:[\\/]|[/]home/|/Users/|/tmp/|\\\\)\S+|\S+@\S+|[\w-]{30,}')

def clean(value):
    return _CLEAN.sub('[redacted]',str(value).replace('\n',' ').replace('\r',' '))[:280]

def frames(frame):
    result=[]
    while frame and len(result)<14:
        code=frame.f_code
        if Path(code.co_filename).parent==APP:
            result.append(f'{Path(code.co_filename).name}:{frame.f_lineno} {code.co_name}')
        frame=frame.f_back
    return result

def fault(where,exc=None,level='error'):
    if not _current:return
    try:
        if exc is None:exc=sys.exc_info()[1]
        tb=getattr(exc,'__traceback__',None)
        stack=[]
        while tb:
            code=tb.tb_frame.f_code
            if Path(code.co_filename).parent==APP:
                stack.append(f'{Path(code.co_filename).name}:{tb.tb_lineno} {code.co_name}')
            tb=tb.tb_next
        # A third-party exception can include a command line or file name.
        details=dict(error=type(exc).__name__,where=where,stack=stack[-15:])
        if isinstance(exc,OSError):details.update(errno=exc.errno,winerror=getattr(exc,'winerror',None))
        if type(exc).__name__ in ('Stop','PointerMiss'):details['reason']=clean(exc)
        event('exception',level=level,**details)
    except Exception:pass

def _line(data):
    return (json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n').encode('utf-8')

def _atomic(path,write):
    fd,name=tempfile.mkstemp(prefix='.acx-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:
            write(out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)

class Journal:
    """A bounded queue keeps compression and file writes off the input thread."""
    def __init__(self,home,limit=LIMIT,keep=KEEP):
        self.home=Path(home)/'logs'
        self.limit=limit
        self.keep=keep
        self.queue=queue.Queue(16384)
        self.lock=threading.Lock()
        self.session=secrets.token_hex(4)
        self.zero=time.perf_counter()
        self.seq=self.dropped=self.errors=self.run=0
        self.last_error=None
        self.io_error=None
        self.context={}
        self.recent=deque(maxlen=1500)
        self.stream=None
        self.size=0
        self.closed=False
        self.activity=None
        self.team_aliases={}
        self.worker=threading.Thread(target=self._writer,name='ACX-Log',daemon=True)
        self.worker.start()
        self.put('app.start',version=VERSION,schema=FORMAT,os=sys.platform,
                 system=platform.release(),python=platform.python_version(),bits=64 if sys.maxsize>2**32 else 32,
                 packaged=bool(getattr(sys,'frozen',False)),local_time=datetime.now().astimezone().isoformat(timespec='seconds'))

    def put(self,name,level='info',**fields):
        with self.lock:
            if self.closed:return
            self.seq+=1
            now=time.perf_counter()
            data=dict(time=datetime.now(timezone.utc).isoformat(timespec='milliseconds'),seq=self.seq,
                      ms=round((now-self.zero)*1000,1),session=self.session,event=name,level=level,
                      **self.context)
            # Team labels come from personal settings. Export roles only.
            if self.team_aliases:
                for key in ('team','slot','raid_team','chest_team'):
                    value=fields.get(key)
                    if isinstance(value,str):fields[key]=self.team_aliases.get(value,value)
                for key in ('text','reason'):
                    value=fields.get(key)
                    if isinstance(value,str):
                        for label,role in self.team_aliases.items():
                            if value in ('Checking '+label,'Skipping tired team · '+label,
                                         'Could not verify '+label+' in Teams.'):
                                fields[key]=value.replace(label,'['+role+']')
                                break
            data['data']=fields
            if level=='error':
                self.errors+=1
                self.last_error=(name,fields.get('reason') or fields.get('where') or fields.get('error'))
            try:self.queue.put_nowait(data)
            except queue.Full:self.dropped+=1

    def files(self):
        if not self.home.is_dir():return []
        return sorted(p for p in self.home.iterdir() if _files.fullmatch(p.name)
                      and not p.is_symlink() and p.is_file())[-self.keep:]

    def _open(self):
        if self.stream:self.stream.close()
        self.home.mkdir(mode=0o700,parents=True,exist_ok=True)
        stamp=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S%f')
        file=self.home/f'acx-{stamp}-{self.session}.jsonl'
        fd=os.open(file,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        self.stream=os.fdopen(fd,'wb',buffering=0)
        self.size=0
        logs=sorted(p for p in self.home.iterdir() if _files.fullmatch(p.name) and not p.is_symlink() and p.is_file())
        for old in logs[:-self.keep]:
            if old!=file:old.unlink(missing_ok=True)

    def _write(self,row):
        data=_line(row)
        if self.stream is None or self.size+len(data)>self.limit:self._open()
        self.stream.write(data)
        self.size+=len(data)
        self.recent.append(data)
        if row['level']=='error':
            _atomic(self.home/'last-error.jsonl',lambda f:f.writelines(self.recent))
        self.io_error=None

    def _heartbeat(self):
        active=self.activity
        if active:
            ident,kind,started=active
            stack=frames(sys._current_frames().get(ident))
            self.put('worker.heartbeat',kind=kind,elapsed_s=round(time.perf_counter()-started,1),
                     stack=stack,queued=self.queue.qsize(),dropped=self.dropped)

    def _writer(self):
        next_check=time.perf_counter()+10
        while True:
            try:row=self.queue.get(timeout=1)
            except queue.Empty:row=None
            try:
                if row is False:break
                if isinstance(row,threading.Event):row.set()
                elif row is not None:self._write(row)
                if time.perf_counter()>=next_check:
                    next_check=time.perf_counter()+10
                    self._heartbeat()
            except Exception as exc:
                self.io_error=type(exc).__name__
                self.dropped+=1
                if self.stream:
                    try:self.stream.close()
                    except OSError:pass
                self.stream=None
        if self.stream:self.stream.close()

    def flush(self):
        barrier=threading.Event()
        self.queue.put(barrier,timeout=2)
        if not barrier.wait(4):raise TimeoutError()

    def close(self):
        if self.closed:return
        self.put('app.exit',dropped=self.dropped,errors=self.errors)
        with self.lock:self.closed=True
        try:self.queue.put(False,timeout=1)
        except queue.Full:return
        self.worker.join(2)

    def info(self):
        self.flush()
        files=self.files()
        return dict(version=VERSION,session=self.session,count=self.seq,dropped=self.dropped,
                    errors=self.errors,ioError=self.io_error,files=len(files),size=sum(p.stat().st_size for p in files),
                    lastFailure=(self.home/'last-error.jsonl').is_file(),active=bool(self.activity))

    def export(self,destination):
        dest=Path(destination)
        if dest.suffix.lower()!='.zip' or dest.is_symlink() or self.home.resolve() in dest.resolve().parents:
            raise ValueError('Invalid report destination.')
        self.put('report.request')
        self.flush()
        files=self.files()
        if not files:raise OSError('No logs')
        # Snapshot only our own complete JSON records. Never include a project
        # file or any other file the user may have placed next to the logs.
        def pack(out):
            totals=Counter()
            sessions={}
            alerts=deque(maxlen=35)
            tail=deque(maxlen=45)
            with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
                last=self.home/'last-error.jsonl'
                for p in files+([last] if last.is_file() and not last.is_symlink() else []):
                    if p.is_symlink():continue
                    rows=[]
                    with p.open('rb') as f:
                        for line in f:
                            try:
                                row=json.loads(line)
                                if not isinstance(row,dict) or not {'time','session','event','data','seq','ms','level'}<=row.keys():continue
                                if not isinstance(row['data'],dict) or not isinstance(row['event'],str):continue
                            except (ValueError,TypeError):continue
                            rows.append(line)
                            if p==last:continue
                            sid=row['session']
                            totals[row['event']]+=1
                            sessions.setdefault(sid,[row['time'],row['time'],0,False])
                            sessions[sid][1]=row['time']
                            sessions[sid][2]+=1
                            if row['event']=='app.exit':sessions[sid][3]=True
                            if row['level'] in ('error','warning') or row['event'] in (
                                'player.status','cards.status','run.begin','run.end','stage.begin','raid.timeout',
                                'team.equipped','victory.count','app.start','app.exit','probe.result'):
                                desc=f"{row['time']}  {sid}  #{row['seq']}  {row['event']}  "+json.dumps(row['data'],ensure_ascii=False)[:420]
                                tail.append(desc)
                                if row['level'] in ('error','warning'):alerts.append(desc)
                    if rows:z.writestr(('last-error.jsonl' if p==last else 'logs/'+p.name),b''.join(rows))
                summary=[f'ACX Auto Raids v{VERSION} · Diagnostics', 'Times are UTC. Milliseconds are measured from app startup.',
                    'last-error.jsonl may contain events from the original logs.',
                    f'Session events omitted due to a write error or full queue · {self.dropped}',
                    '', 'SESSIONS']
                for sid,(first,end,n,closed) in sessions.items():
                    status='active' if sid==self.session else 'closed' if closed else 'no shutdown recorded'
                    summary.append(f'{sid}   {first} → {end}   {n} events   {status}')
                summary+=['','RECENT WARNINGS AND ERRORS',*(list(alerts) or ['No warnings in the retained files.']),
                          '','LATEST CHANGES',*tail,'','EVENTS BY TYPE']
                summary.extend(f'{name}   {count}' for name,count in totals.most_common())
                z.writestr('summary.txt','\n'.join(summary)+'\n')
        _atomic(dest,pack)
        self.put('report.saved',size=dest.stat().st_size)


def start(home):
    global _current,_hooks
    if _current:return
    try:
        _current=Journal(home)
        if not _hooks:
            old_main,old_worker=sys.excepthook,threading.excepthook
            def main(typ,value,tb):
                fault('main',value)
                old_main(typ,value,tb)
            def worker(args):
                fault('thread',args.exc_value)
                old_worker(args)
            sys.excepthook=main
            threading.excepthook=worker
            atexit.register(stop)
            _hooks=True
    except Exception:pass

def stop():
    global _current
    active,_current=_current,None
    if active:active.close()

def event(name,level='info',**fields):
    try:
        if _current:_current.put(name,level,**fields)
    except Exception:pass

def begin(kind,*,team_names=None,**settings):
    if not _current:return
    with _current.lock:
        _current.team_aliases={label:role for role,label in (team_names or {}).items()}
        _current.run+=1
        _current.context={'run':_current.run}
        _current.activity=(threading.get_ident(),kind,time.perf_counter())
    event('run.begin',kind=kind,**settings)

def stage(lap,index):
    if _current:
        with _current.lock:_current.context.update(lap=lap,part=index)

def end(**result):
    if not _current:return
    event('run.end',**result)
    with _current.lock:
        _current.activity=None
        _current.context={}
        _current.team_aliases={}

def captured(owner,im,method,elapsed):
    if not _current:return
    try:
        frame=getattr(owner,'log_frame',0)+1
        owner.log_frame=frame
        # An aggregate brightness range and a change flag distinguish a black
        # or frozen capture without storing pixels or image fingerprints.
        sample=im.resize((24,14),0).convert('L')
        pixels=sample.tobytes()
        same=pixels==getattr(owner,'log_pixels',None)
        owner.log_pixels=pixels
        im.info['_acx_frame']=frame
        event('capture.frame',frame=frame,method=method,size=im.size,light=sample.getextrema(),
              unchanged=same,elapsed_ms=round(elapsed*1000,1))
    except Exception:pass

def image_event(im,name,**fields):
    if _current:event(name,frame=getattr(im,'info',{}).get('_acx_frame'),**fields)

def command(host,msg):
    """Handle only fixed app verbs. Never serialize the incoming message."""
    op=msg.get('op')
    if op=='uiTrace':
        action=msg.get('action')
        if isinstance(action,str) and re.fullmatch('[a-zA-Z]{1,28}',action):
            event('ui.action',action=action,part=msg.get('part') if type(msg.get('part'))==int else None,
                  theme=theme(msg.get('theme')),level='warning' if action in ('uiError','unhandled') else 'info',
                  line=msg.get('line') if type(msg.get('line'))==int else None)
        return True
    if op in ('logInfo','exportLogs'):
        try:
            if not _current:raise RuntimeError()
            if op=='logInfo':
                host.send(kind='logInfo',**_current.info())
            else:
                if host.busy() or (host.card_session and host.card_session.thread.is_alive()):
                    host.report(kind='report',text='Stop the session before exporting the log.')
                    return True
                name='ACX-Log-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip'
                path=host.choose(True,name)
                if not path:
                    host.report(kind='report',text='Export cancelled.')
                    return True
                if not path.suffix:path=path.with_suffix('.zip')
                def save():
                    try:
                        _current.export(path)
                        host.report(kind='report',text='ZIP saved. You can attach it to the chat.',ok=True)
                    except Exception:
                        fault('report.export',level='warning')
                        host.report(kind='report',text='Could not save. Choose a .zip file in a different folder.')
                threading.Thread(target=save,daemon=True).start()
        except Exception:
            fault('report.dialog',level='warning')
            host.report(kind='report',text='Log unavailable. Check disk space and permissions.')
        return True
    if op in ('load','save','play','record','stop','stopPlay','pausePlay','buffStart','screenProbe',
              'buffPng','buffStop','zonePng','import','export','updates','forgetAccess','vision',
              'shortcuts','pickWindow','resetWindow'):
        event('host.request',operation=op)
    return False

def theme(name):
    return name if name in ('curse','marine','ants','holiday','desert','ninja','tower','cycle') else 'custom'

def library(db):
    try:
        projects=db.get('projects',[]) if isinstance(db,dict) else []
        current=next((x for x in projects if x.get('id')==db.get('current')),{})
        event('library.saved',count=len(projects),theme=theme(current.get('theme')),
              key_chest=current.get('keyChest') is True,parts=len(current.get('parts',[])))
    except Exception:pass
