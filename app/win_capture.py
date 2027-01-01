"""Use Windows client coordinates. Never activate or resize a window."""
import diagnostics as diag
import base64
import io
import time
from PIL import Image,ImageGrab
from card_session import CardSession,Desktop,ReleaseDrift,Stop,same_row
from win_native import (u,active_window,cursor,send,physical_pixels,restore_pixels,
                        move_pointer,game_under_pointer,left_down)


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
        self.timer=None

    def open(self,**kwargs):
        self.previous_dpi=physical_pixels()
        diag.event("capture.open",platform="windows",physical=bool(self.previous_dpi))
        self.origin=tuple(u.GetSystemMetrics(k) for k in (76,77))
        self.size=tuple(u.GetSystemMetrics(k) for k in (78,79))
        # Match the timer request to the lifetime of timed key playback.
        # A read-only screen probe does not need the higher resolution.
        if kwargs.get('keyboard') and not self.timer:
            import ctypes
            try:
                winmm=ctypes.WinDLL('winmm')
                if winmm.timeBeginPeriod(1)==0:
                    self.timer=winmm
                    diag.event('clock.resolution',requested_ms=1)
            except (AttributeError,OSError):
                diag.event('clock.default')
    def active(self):
        w=active_window()
        if not w:return None
        rect=tuple(w[k] for k in ('Address','X','Y','Width','Height'))
        if self.bound is None:self.bound=rect[0]
        if self.bound==rect[0]:return rect
    def scroll_teams(self, rect, steps):
        self.scroll_at(rect, (.5, .5), steps)

    def scroll_at(self, rect, position, steps):
        from win_native import wheel
        self.check_focus(rect)
        hwnd, x, y, w, h = rect
        point = x+round(w*position[0]), y+round(h*position[1])
        if not u.SetCursorPos(*point):
            raise Stop('Could not move the pointer.')
        self.stop.wait(.07)
        self.check_focus(rect)
        if cursor() != point or not game_under_pointer(hwnd, point):
            raise Stop('Pointer moved outside the scroll target.')
        wheel(steps)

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
                raise Stop(f'{issue} ({w} × {h}). Capture stopped.')
            self.stop.wait(.12)
            self.check()

    def click(self,rect,frame_size,pt,allowed):
        # Only verified UI targets. A recorded move uses its own path.
        self.verified_click=True
        self.click_rect=tuple(rect)
        try:
            return super().click(rect,frame_size,pt,allowed)
        finally:
            self.verified_click=False

    def sample_click(self,phase):
        """Compare physical pixels from the same client, never logical DPI units."""
        point=cursor()
        _,x,y,w,h=self.click_rect
        local=(point[0]-x,point[1]-y)
        expected=(self.click_point[0]-x,self.click_point[1]-y)
        error=max(abs(a-b) for a,b in zip(local,expected))
        unchanged=self.active()==self.click_rect
        on_game=unchanged and game_under_pointer(self.click_rect[0],point)
        ok=on_game and 0<=local[0]<w and 0<=local[1]<h and error<=5
        diag.event('click.sample',phase=phase,point=local,expected=expected,size=(w,h),
                   error_px=error,unchanged=unchanged,on_game=on_game,accepted=ok,
                   level='info' if ok else 'warning')
        if not unchanged:raise Stop('Window changed. Assistant stopped.')
        if not on_game:
            item='the card' if self.card_attempt is not None else 'the button'
            raise Stop('Another window covers '+item+'. Click cancelled.')
        if not ok:
            # A small drift at release is ambiguous. Only an opener with
            # independent evidence of the resulting menu may recover from it.
            inside=(0<=local[0]<w and 0<=local[1]<h)
            near=abs(local[0]-expected[0])<=.02*w and abs(local[1]-expected[1])<=.01*h
            error_type=ReleaseDrift if phase in ('before_up','up') and inside and near else Stop
            raise error_type('The pointer moved during the click. Playback stopped.')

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
                self.sample_click('before')
                card=self.card_attempt is not None
                diag.event('cards.pointer' if card else 'click.pointer',on_game=True,
                           attempt=self.card_attempt+1 if card else None,motion='button_only')
                if left_down():
                    raise Stop('Left mouse button already held. Playback stopped.')
                # Desktop already moved and verified the pointer on a fresh
                # frame. A second absolute move here could change the target.
                send(code,True)
                self.pressed.add(code)
                self.sample_click('down')
                self.stop.wait(.035)
                held=left_down()
                diag.event('click.state',down=held,expected=True,method='button',
                           level='info' if held else 'warning')
                return
            send(code,True)
            self.pressed.add(code)
        elif code in self.pressed:
            verified=code==272 and self.verified_click
            try:
                if verified:self.sample_click('before_up')
            finally:
                # A cancelled press or lost focus still needs its button-up.
                send(code,False)
                self.pressed.remove(code)
            if verified:
                self.sample_click('up')
                self.stop.wait(.025)
                held=left_down()
                diag.event('click.state',down=held,expected=False,level='warning' if held else 'info')
    def close(self):
        for code in self.pressed.copy():
            try:send(code,False)
            except OSError:pass
        self.pressed.clear()
        if self.timer:
            timer,self.timer=self.timer,None
            timer.timeEndPeriod(1)
        restore_pixels(self.previous_dpi)
        self.previous_dpi=None


class ScreenProbe(CardSession):
    """Explicit read-only foreground check. No mouse, keys, files or network."""
    def run(self):
        from buffs import bounds,inspect_cards,offer_header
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
                row=inspect_cards(frame,self.count,boxes=boxes)
                named=bool(row)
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
                    elif named:msg='Waiting for the card row to settle.'
                    elif boxes:msg='Card row not confirmed.'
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
