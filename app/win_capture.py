"""Use Windows client coordinates. Never activate or resize a window."""
import diagnostics as diag
import base64
import io
import time
from PIL import Image,ImageGrab
from card_session import CardSession,Desktop,Stop,same_row
from win_native import (u,active_window,cursor,send,physical_pixels,restore_pixels,
                        move_pointer,game_under_pointer,press_at,left_down)


def normalised_point(point,origin,size):
    """Map a physical screen pixel to the centre of its virtual desktop interval."""
    result=[]
    for value,offset,span in zip(point,origin,size):
        local=value-offset
        if not 0<=local<span:raise Stop('Point outside the desktop.')
        result.append(((2*local+1)*32768)//span)
    return tuple(result)


class WindowsDesktop(Desktop):
    # Avoid starting a desktop copy just before a scheduled key transition.
    # Some versions of ImageGrab can hold the GIL during a multi-monitor copy.
    motion_margin=.45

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
        self.verified_click=False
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

    def motion_frame(self,rect):
        # Windows DPI awareness is thread-local on mixed-scale desktops.
        previous=physical_pixels()
        try:return self.frame(rect)
        finally:restore_pixels(previous)

    def frame(self,rect):
        self.check_focus(rect)
        snapshot=tuple(rect)
        _,x,y,w,h=snapshot
        began=time.monotonic()
        deadline=began+2.5
        while True:
            for layered in (self.layered,not self.layered):
                self.check_focus(rect)
                if snapshot!=tuple(rect):raise Stop('Window changed during capture.')
                try:
                    im=ImageGrab.grab(bbox=(x,y,x+w,y+h),all_screens=True,
                                      include_layered_windows=layered).convert('RGB')
                except OSError:
                    diag.fault('capture.grab',level='warning')
                    issue='Windows could not capture the Roblox window'
                    continue
                self.check_focus(rect)
                if snapshot!=tuple(rect) or im.size!=(w,h):raise Stop('Window changed during capture.')
                # Never interpret a uniform desktop capture as an empty room.
                tiny=im.resize((96,54),Image.Resampling.NEAREST)
                if max(hi-lo for lo,hi in tiny.getextrema())<9:
                    diag.event('capture.blank',level='warning',layered=layered,size=im.size)
                    issue='Windows returned a black or uniform image'
                    continue
                self.layered=layered
                self.frame_rect=snapshot
                diag.captured(self,im,"windows.layers" if layered else "windows",time.monotonic()-began)
                if getattr(self,'observer',None):self.observer(im)
                return im
            if time.monotonic()>=deadline:
                raise Stop(f'{issue} ({w} × {h}). Try windowed Roblox and use Check screen.')
            self.stop.wait(.12)
            self.check()

    def click(self,rect,frame_size,pt,verify):
        # Only verified UI targets. A recorded move uses its own path.
        self.verified_click=True
        try:
            return super().click(rect,frame_size,pt,verify)
        finally:
            self.verified_click=False

    def track(self,method):
        if method=='GetPosition':return cursor()
        raise ValueError(method)
    def call(self,api,method,params,**kwargs):
        if method=='NotifyPointerMotionAbsolute':
            self.check()
            current=self.active()
            x,y=[round(n+a) for n,a in zip(params[-2:],self.origin)]
            if not current:raise Stop('Roblox lost focus.')
            _,l,t,w,h=current
            if not (l<=x<l+w and t<=y<t+h):raise Stop('Point outside Roblox.')
            if self.verified_click:self.click_point=(x,y)
            if self.verified_click and self.card_attempt!=0:
                move_pointer(*normalised_point((x,y),self.origin,self.size))
            elif not u.SetCursorPos(x,y):raise Stop('Could not move the pointer.')
            return
        if method not in ('NotifyKeyboardKeycode','NotifyPointerButton'):raise ValueError(method)
        code,down=params[-2:]
        if down:
            self.check()
            active=self.active()
            if not active:raise Stop('Roblox lost focus.')
            if code==272 and self.verified_click:
                point=cursor()
                target=game_under_pointer(active[0],point)
                card=self.card_attempt is not None
                diag.event('cards.pointer' if card else 'click.pointer',on_game=target,
                           attempt=self.card_attempt+1 if card else None,
                           motion='position' if self.card_attempt==0 else 'absolute')
                if not target:
                    item='the card' if card else 'the button'
                    raise Stop('Another window covers '+item+'. Uncover Roblox and resume playback.')
                if max(abs(a-b) for a,b in zip(point,self.click_point))>5:
                    raise Stop('The pointer moved before the click.')
                if left_down():
                    raise Stop('Release the left mouse button and resume playback.')
                absolute=not card or self.card_attempt>0
                if absolute:
                    press_at(*normalised_point(self.click_point,self.origin,self.size))
                else:send(code,True)
                self.pressed.add(code)
                # SendInput success only confirms insertion into the OS queue.
                # Sample the button separately, then let Desktop release it in finally.
                self.stop.wait(.035)
                held=left_down()
                diag.event('click.state',down=held,expected=True,method='absolute' if absolute else 'button',
                           level='info' if held else 'warning')
                return
            send(code,True)
            self.pressed.add(code)
        elif code in self.pressed:
            send(code,False)
            self.pressed.remove(code)
            if code==272 and self.verified_click:
                self.stop.wait(.025)
                held=left_down()
                diag.event('click.state',down=held,expected=False,level='warning' if held else 'info')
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
            self.show('Return to Roblox within 30 seconds. Keep cards visible.')
            screen=self.acquire_screen(pointer=False,keyboard=False,video=True)
            deadline=time.monotonic()+30
            while True:
                screen.check()
                active=screen.active()
                if active:break
                if time.monotonic()>deadline:raise Stop('Roblox was not in the foreground.')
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
                    caption=f'{frame.width} × {frame.height} · '+('With layers' if screen.layered else 'Without layers')
                    if hud:caption+=f' · Room {hud[0]}/{hud[1]}'
                    if header:caption+=' · Choose a card'
                    if stable:msg='Stable selection · '+row['cards'][row['chosen']]['name']
                    elif named:msg='Cards are readable but the selection is still changing.'
                    elif boxes:msg='Cards visible, titles unreadable.'
                    elif header:msg='Heading visible, card row missing.'
                    else:msg='Image received. No card selection detected.'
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
            report=dict(text='Read failed · '+str(exc)[:155])
        finally:
            if screen:self.release_screen(screen)
            if self.stop.is_set():report=dict(text='Check stopped.')
            diag.event('probe.result',detected=bool(report.get('result')),detail=report.get('detail'))
            diag.end(cancelled=self.stop.is_set())
            self.send(kind='buffLive',token=self.token,done=True,**report)
