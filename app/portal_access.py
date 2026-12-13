"""One GNOME consent per compatible device set, shared by local playbacks."""
from pathlib import Path
import diagnostics as diag
import os
import tempfile
import threading

from card_session import Desktop,Stop,GLib,Gst,V


class PortalAccess:
    def __init__(self,home=None):
        state=Path(os.environ.get('XDG_STATE_HOME',Path.home()/'.local/state'))
        self.home=Path(home) if home else state/'raid-studio-curse'/'portal'
        self.idle=None
        self.lock=threading.Lock()
        self.closed=False

    def device_options(self,types):
        # A combined session takes persistence options on RemoteDesktop only.
        opts={'persist_mode':V('u',2)}
        path=self.home/('restore-%d'%types)
        try:
            token=path.read_text(encoding='utf-8').strip()
            if token:opts['restore_token']=V('s',token)
        except (OSError,ValueError):pass
        return opts

    def remember(self,types,token):
        # A successful Start consumes the old grant. Replace it atomically.
        path=self.home/('restore-%d'%types)
        with self.lock:
            if self.closed:return False
            if not token:
                try:path.unlink(missing_ok=True)
                except OSError:pass
                return False
            try:
                self.home.mkdir(mode=0o700,parents=True,exist_ok=True)
                fd,tmp=tempfile.mkstemp(dir=self.home)
                try:
                    with os.fdopen(fd,'w') as stream:stream.write(token)
                    os.replace(tmp,path)
                finally:Path(tmp).unlink(missing_ok=True)
                return True
            except OSError:return False

    def acquire(self,stop,target=None,*,keyboard=False,pointer=True,video=True):
        diag.event('portal.request',keyboard=keyboard,pointer=pointer,video=video)
        types=int(keyboard) | (2 if pointer else 0)
        with self.lock:
            if self.closed:raise Stop('Raid Studio se ha cerrado.')
            d,self.idle=self.idle,None
        if d:
            if not d.cancelled and d.types&types==types:
                d.stop=stop
                d.target=target
                try:
                    d.check()
                    if video and pointer:d.start_capture()
                    diag.event("portal.reused")
                    return d
                except (GLib.Error,Stop):
                    d.close()
                    if stop.is_set():raise
            else:d.close()
        d=Desktop(stop)
        d.target=target
        try:
            diag.event("portal.open")
            d.open(keyboard=keyboard,pointer=pointer,video=video,access=self)
            return d
        except Exception:
            d.close()
            raise

    def release(self,d):
        diag.event("portal.release",cancelled=d.cancelled,restorable=d.restorable)
        d.observer=None
        d.target=None
        d.__dict__.pop('frame_rect',None)
        # When GNOME provides a restore grant, completely close the live
        # session. Otherwise keep one approved session with video paused.
        if not d.cancelled and not d.restorable:
            paused=not d.pipe or d.pipe.set_state(Gst.State.PAUSED)!=Gst.StateChangeReturn.FAILURE
            if paused:
                with self.lock:
                    if not self.closed and self.idle is None:
                        self.idle=d
                        return
        d.close()

    def clear(self,*,shutdown=False):
        with self.lock:
            if shutdown:self.closed=True
            d,self.idle=self.idle,None
        if d:d.close()
        if not shutdown:
            for types in (1,2,3):
                (self.home/('restore-%d'%types)).unlink(missing_ok=True)
