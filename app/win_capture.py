"""Use Windows client coordinates. Never activate or resize a window."""
import diagnostics as diag
import base64
import io
import time
from PIL import Image,ImageGrab
from card_session import CardSession,Desktop,Stop,same_row
from win_native import (u,active_window,cursor,send,physical_pixels,restore_pixels,
                        move_pointer,game_under_pointer)


def normalised_point(point,origin,size):
    """Map a physical screen pixel to the centre of its virtual desktop interval."""
    result=[]
    for value,offset,span in zip(point,origin,size):
        local=value-offset
        if not 0<=local<span:raise Stop('El punto queda fuera del escritorio.')
        result.append(((2*local+1)*32768)//span)
    return tuple(result)


class WindowsDesktop(Desktop):
    def __init__(self,stop):
        self.stop=stop
        self.cancelled=False
        self.node=0
        self.session=None
        self.bound=None
        self.pressed=set()
        self.previous_dpi=None
        self.layered=True
        self.next_retry=0
        self.card_attempt=None
    def open(self,**kwargs):
        self.previous_dpi=physical_pixels()
        diag.event("capture.open",platform="windows",physical=bool(self.previous_dpi))
        self.origin=tuple(u.GetSystemMetrics(k) for k in (76,77))
        self.size=tuple(u.GetSystemMetrics(k) for k in (78,79))
    def active(self):
        w=active_window()
        if not w:return None
        rect=tuple(w[k] for k in ('Address','X','Y','Width','Height'))
        if self.bound is None:self.bound=rect[0]
        if self.bound==rect[0]:return rect
    def retry_capture(self):
        # If a menu is expected but absent, try a different compositor mode.
        now=time.monotonic()
        if now>=self.next_retry:
            self.layered=not self.layered
            diag.event("capture.switch",layered=self.layered)
            self.next_retry=now+3

    def frame(self,rect):
        self.check_focus(rect)
        snapshot=tuple(rect)
        _,x,y,w,h=snapshot
        began=time.monotonic()
        deadline=began+2.5
        while True:
            for layered in (self.layered,not self.layered):
                self.check_focus(rect)
                if snapshot!=tuple(rect):raise Stop('La ventana cambió durante la captura.')
                try:
                    im=ImageGrab.grab(bbox=(x,y,x+w,y+h),all_screens=True,
                                      include_layered_windows=layered).convert('RGB')
                except OSError:
                    diag.fault('capture.grab',level='warning')
                    issue='Windows no pudo capturar la ventana de Roblox'
                    continue
                self.check_focus(rect)
                if snapshot!=tuple(rect) or im.size!=(w,h):raise Stop('La ventana cambió durante la captura.')
                # Never interpret a uniform desktop capture as an empty room.
                tiny=im.resize((96,54),Image.Resampling.NEAREST)
                if max(hi-lo for lo,hi in tiny.getextrema())<9:
                    diag.event('capture.blank',level='warning',layered=layered,size=im.size)
                    issue='Windows devolvió una imagen negra o uniforme'
                    continue
                self.layered=layered
                self.frame_rect=snapshot
                diag.captured(self,im,"windows.layers" if layered else "windows",time.monotonic()-began)
                if getattr(self,'observer',None):self.observer(im)
                return im
            if time.monotonic()>=deadline:
                raise Stop(f'{issue} ({w} × {h}). Prueba Roblox en ventana y usa Comprobar pantalla.')
            self.stop.wait(.12)
            self.check()

    def click_card(self,rect,frame_size,pt,verify,attempt):
        # Only the two retries of an unchanged offer use absolute motion.
        # Other actions and the first attempt retain their usual delivery.
        self.card_attempt=attempt
        try:
            return self.click(rect,frame_size,pt,verify)
        finally:
            self.card_attempt=None

    def track(self,method):
        if method=='GetPosition':return cursor()
        raise ValueError(method)
    def call(self,api,method,params,**kwargs):
        if method=='NotifyPointerMotionAbsolute':
            self.check()
            current=self.active()
            x,y=[round(n+a) for n,a in zip(params[-2:],self.origin)]
            if not current:raise Stop('Roblox perdió el foco.')
            _,l,t,w,h=current
            if not (l<=x<l+w and t<=y<t+h):raise Stop('Punto fuera de Roblox.')
            if self.card_attempt:
                move_pointer(*normalised_point((x,y),self.origin,self.size))
            elif not u.SetCursorPos(x,y):raise Stop('No se pudo mover el puntero.')
            return
        if method not in ('NotifyKeyboardKeycode','NotifyPointerButton'):raise ValueError(method)
        code,down=params[-2:]
        if down:
            self.check()
            active=self.active()
            if not active:raise Stop('Roblox perdió el foco.')
            if code==272 and self.card_attempt is not None:
                point=cursor()
                target=game_under_pointer(active[0],point)
                diag.event('cards.pointer',attempt=self.card_attempt+1,on_game=target,
                           motion='absolute' if self.card_attempt else 'position')
                if not target:
                    raise Stop('Otra ventana cubre la carta. Despeja Roblox y pulsa F9 para reanudar.')
            send(code,True)
            self.pressed.add(code)
        elif code in self.pressed:
            send(code,False)
            self.pressed.remove(code)
    def close(self):
        for code in self.pressed.copy():
            try:send(code,False)
            except OSError:pass
        self.pressed.clear()
        restore_pixels(self.previous_dpi)
        self.previous_dpi=None


class ScreenProbe(CardSession):
    """Explicit read-only foreground check. No mouse, keys, files or network."""
    def run(self):
        from buffs import bounds,inspect_cards,offer_header,UNKNOWN
        from zones import read_hud
        diag.begin('probe',count=self.count)
        screen=None
        report={}
        try:
            self.show('Vuelve a Roblox en los próximos 30 segundos. Mantén visibles las cartas.')
            screen=self.acquire_screen(pointer=False,keyboard=False,video=True)
            deadline=time.monotonic()+30
            while True:
                screen.check()
                active=screen.active()
                if active:break
                if time.monotonic()>deadline:raise Stop('No se encontró Roblox en primer plano.')
                self.stop.wait(.12)
            rect=list(active)
            self.stop.wait(.45)
            best=-1
            previous=None
            for i in range(4):
                if i==2:
                    screen.retry_capture()
                    previous=None
                frame=screen.frame(rect)
                boxes=bounds(frame,self.count)
                row=inspect_cards(frame,self.count,self.order,boxes,recover=True)
                named=row and any(c['name']!=UNKNOWN for c in row['cards'])
                stable=named and same_row(previous,row)
                previous=row
                header=bool(offer_header(frame))
                hud=read_hud(frame,allow_partial=True)
                rank=10*bool(stable)+5*bool(named)+2*bool(boxes)+int(header)+int(bool(hud))
                diag.image_event(frame,'probe.sample',header=header,boxes=boxes,hud=hud,stable=bool(stable),rank=rank)
                if rank>best:
                    best=rank
                    caption=f'{frame.width} × {frame.height} · '+('Con capas' if screen.layered else 'Sin capas')
                    if hud:caption+=f' · Sala {hud[0]}/{hud[1]}'
                    if header:caption+=' · Choose a card'
                    if stable:msg='Selección estable · '+row['cards'][row['chosen']]['name']
                    elif named:msg='Se leen cartas, pero la selección todavía cambia.'
                    elif boxes:msg='Se ven las cartas, pero faltan títulos legibles.'
                    elif header:msg='Se lee el rótulo, pero falta la fila de cartas.'
                    else:msg='Hay imagen. No se detecta una selección de cartas.'
                    frame.thumbnail((700,365),Image.Resampling.LANCZOS)
                    buf=io.BytesIO()
                    frame.save(buf,format='JPEG',quality=84)
                    report=dict(text=msg,detail=caption,result=row if named else None,
                                preview=base64.b64encode(buf.getvalue()).decode('ascii'))
                if stable:break
                self.stop.wait(.28)
        except Stop as exc:
            if not self.stop.is_set():diag.fault('probe',exc)
            report=dict(text=str(exc))
        except Exception as exc:
            diag.fault('probe',exc)
            report=dict(text='Fallo de lectura · '+str(exc)[:155])
        finally:
            if screen:self.release_screen(screen)
            if self.stop.is_set():report=dict(text='Comprobación detenida.')
            diag.event('probe.result',detected=bool(report.get('result')),detail=report.get('detail'))
            diag.end(cancelled=self.stop.is_set())
            self.send(kind='buffLive',token=self.token,done=True,**report)
