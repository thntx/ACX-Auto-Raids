"""One user-initiated take. Check focus first; sample only game control states.
The recorder has no output-device code, service, network or file storage.
"""

import diagnostics as diag
import json
import os
import time
from pathlib import Path
if os.name=='nt':
    from win_native import GLib, active_window, cursor, Controls as WinControls
else:
    import fcntl
    from gi.repository import Gio, GLib

TRACKER = 'io.github.alper_han.crossmacro.Tracker'
TRACKER_PATH = '/io/github/alper_han/crossmacro/Tracker'
GAME_KEYS = (*range(2,12), *range(16,26), *range(30,39), *range(44,51), 42, 43, 57, 28, 103, 105, 106, 108)
BUTTONS = {272: 'Left', 273: 'Right', 274: 'Middle'}
CONTROLS = GAME_KEYS + tuple(BUTTONS)
SOBER = {'sober', 'org.vinegarhq.sober', 'roblox', 'robloxplayerbeta.exe'}


def focused(w, target=None):
    if target:
        return bool(w and w.get('IsFocused') and not w.get('IsHidden')
                    and all(w.get(k)==target[k] for k in ('Address','Class','Pid')))
    return bool(w and w.get('IsFocused') and not w.get('IsHidden')
                and str(w.get('Class', '')).casefold() in SOBER)


def mask_for(keys):
    return sum(1 << k for k in keys)


class Controls:
    """Poll a small allow-list of control states without consuming input events."""
    def __init__(self, keys=CONTROLS):
        self.keys = keys
        self.fds = []
        allowed = mask_for(keys)
        for path in Path('/dev/input').glob('event[0-9]*'):
            fd = None
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                # EVIOCGBIT(EV_KEY, 40) enumerates capabilities on Linux x86_64.
                caps = int.from_bytes(fcntl.ioctl(fd, 0x80284521, bytes(40)), 'little')
                if caps & allowed:
                    self.fds.append((fd, caps & allowed))
                    fd = None
            except OSError:
                continue
            finally:
                if fd is not None:
                    os.close(fd)
        if not self.fds:
            raise OSError('Sin acceso a controles')

    def down(self):
        result = 0
        for fd, bits in self.fds:
            # EVIOCGKEY(40). Only the allow-listed control bits are retained.
            result |= int.from_bytes(fcntl.ioctl(fd, 0x80284518, bytes(40)), 'little') & bits
        return {key for key in self.keys if result & (1 << key)}

    def close(self):
        for fd, _ in self.fds:
            os.close(fd)
        self.fds.clear()


if os.name=='nt':Controls=WinControls

class Take:
    def __init__(self, token, send, window=None):
        self.window=window
        self.token, self.send = token, send
        self.bus = None if os.name=='nt' else Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.start = time.monotonic()
        self.target = None
        self.controls = None
        self.prev = set()
        self.mouse_at = None
        self.source_rect = None
        self.zero = None
        self.idle = False
        self.events = []
        self.points = []
        self.bindings = None
        self.stage = False
        self.feedback = 0
        self.done = False
        diag.event('record.start',custom_window=getattr(self,"window",None) is not None)
        self.timer = None if os.name=='nt' else GLib.timeout_add(9, self.tick)

    def call(self, method):
        if os.name=='nt':
            return cursor() if method=='GetPosition' else (json.dumps(active_window()),)
        return self.bus.call_sync(TRACKER, TRACKER_PATH, TRACKER, method, None,
                                  None, Gio.DBusCallFlags.NO_AUTO_START, 180, None).unpack()

    def tick(self):
        try:
            return self.step()
        except GLib.Error:
            diag.fault("record.tick")
            return self.finish('No se pudo consultar la ventana activa. Comprueba la extensión de GNOME de CrossMacro.')
        except OSError:
            diag.fault("record.tick")
            return self.finish('No se pudieron leer los controles. Puedes usar el panel de prueba.')
        except Exception:
            diag.fault("record.tick")
            return self.finish('Se interrumpió la toma. Revisa las acciones antes de guardar.')

    def step(self):
        w = json.loads(self.call('GetActiveWindow')[0])
        now = time.monotonic()
        window=getattr(self,'window',None)
        if self.target is None:
            if now - self.start >= 15:
                return self.finish('La ventana elegida no se activó en 15 segundos.')
            if not focused(w,window):
                return True
            self.target = w['Address']
            if w.get('Class','').casefold() in SOBER:
                self.source_rect = [w[k] for k in ('X','Y','Width','Height')]
            diag.event('record.focus',size=[w.get('Width'),w.get('Height')],stage=self.stage)
            keys=set(CONTROLS)
            if self.bindings:keys.update(self.bindings.watch)
            self.controls = Controls(keys)
        if not focused(w,window) or w['Address'] != self.target:
            return self.finish('Toma detenida al cambiar de ventana.')
        state = self.controls.down()
        if self.bindings:state=self.bindings.recorded(state)
        state.intersection_update(CONTROLS)
        if now-self.start >= 600 or len(self.events) >= 30000:
            return self.finish('Se alcanzó el límite de la toma.')
        # Ignore the click used to put the target window in front.
        if not self.idle:
            self.idle = not state
            return True
        if self.zero is None and not state:
            return True
        if self.zero is None:
            self.zero = now
        t = round((now-self.zero)*1e6)
        position = self.mouse_at
        if (state | self.prev) & BUTTONS.keys():
            position = self.call('GetPosition')
            x,y = position
            if not (w['X'] <= x < w['X']+w['Width'] and w['Y'] <= y < w['Y']+w['Height']):
                return self.finish('El puntero salió de la ventana durante un clic.')
            if getattr(self,'source_rect',None):
                from geometry import project
                current=[w[k] for k in ('X','Y','Width','Height')]
                position=project(position,current,self.source_rect)
                x,y=position
            if state == self.prev and position != self.mouse_at:
                self.events.append([t, 'M', 'abs', x, y])
            self.mouse_at = position
        for k in sorted(self.prev-state):
            self.edge(t,k,False)
        for k in sorted(state-self.prev):
            self.edge(t,k,True)
        self.prev = state
        if now-self.feedback > .25:
            self.feedback=now
            self.send(kind='record', token=self.token, time=t, message='Grabando')
        return True

    def mark(self):
        if not self.stage or self.done or self.zero is None:return
        if getattr(self,"shared",False) and len(self.points)>=2:return
        t=round((time.monotonic()-self.zero)*1e6)
        self.points.append(t)
        diag.event('record.marker',time_us=t,number=len(self.points))
        self.send(kind='record', token=self.token,time=t,message='Punto de espera añadido',
                  pointCount=len(self.points))

    def edge(self,t,k,down):
        if k in BUTTONS:
            self.events.append([t,'P' if down else 'R','abs',*self.mouse_at,BUTTONS[k]])
        elif k in GAME_KEYS:
            self.events.append([t,'KP' if down else 'KR',k])

    def finish(self,reason,notify=True):
        if self.done:
            return False
        self.done=True
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer=None
        if self.controls:
            self.controls.close()
        t=0
        if self.zero is not None:
            t=round((time.monotonic()-self.zero)*1e6)
            for k in sorted(self.prev):
                self.edge(t,k,False)
        diag.event('record.finish',reason=diag.clean(reason),events=len(self.events),duration_us=t,
                   markers=len(getattr(self,'points',[])),notify=notify)
        if notify:
            self.send(kind='record',token=self.token,done=True,events=self.events,reason=reason,duration=t,points=getattr(self,'points',[]),sourceRect=getattr(self,'source_rect',None))
        return False
