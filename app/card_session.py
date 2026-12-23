"""User-started, pointer-only card assistant. Uses the GNOME permission picker.

Never start a session by importing a file or opening a project. No raw screen data
are written out. All recognition uses the foreground game rectangle.
"""
import diagnostics as diag
import os
import threading
import time
import json
import secrets

if os.name=='nt':
    from win_native import GLib
else:
    import gi
    gi.require_version('Gst','1.0')
    from gi.repository import Gio, GLib, Gst
from PIL import Image

from buffs import UNKNOWN, bounds, inspect_cards, transition, order_of
from recorder import TRACKER, TRACKER_PATH, focused
from geometry import is_game

BUS='org.freedesktop.portal.Desktop'
PATH='/org/freedesktop/portal/desktop'
RD='org.freedesktop.portal.RemoteDesktop'
SC='org.freedesktop.portal.ScreenCast'
REQ='org.freedesktop.portal.Request'
SESSION='org.freedesktop.portal.Session'
V=GLib.Variant


class Stop(Exception):
    pass


class ReleaseDrift(Stop):
    """The button was released over the same client, but acceptance is unknown."""


class PointerMiss(Stop):
    """The target was still visible but the pointer never reached it."""


class Desktop:
    def __init__(self, stop):
        self.stop=stop
        self.bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
        self.pipe=self.session=self.fd=self.sub=None
        self.cancelled=False

    def check(self):
        if self.stop.is_set():raise Stop('Assistant stopped.')
        if self.cancelled:raise Stop('Screen access was closed.')

    def call(self,api,method,params=None,path=PATH,timeout=3000,target=BUS):
        return self.bus.call_sync(target,path,api,method,params,None,
                    Gio.DBusCallFlags.NONE,timeout,None).unpack()

    def track(self,method):
        return self.call(TRACKER,method,path=TRACKER_PATH,timeout=500,target=TRACKER)

    def active(self):
        w=json.loads(self.track('GetActiveWindow')[0])
        if not focused(w,getattr(self,'target',None)):return None
        return (w['Address'],w['X'],w['Y'],w['Width'],w['Height'])

    def request(self,api,method,options):
        self.check()
        token='raid'+secrets.token_hex(10)
        sender=self.bus.get_unique_name()[1:].replace('.','_')
        expected=PATH+'/request/'+sender+'/'+token
        options=dict(options,handle_token=V('s',token))
        response=[];ready=threading.Event()
        def received(conn,name,path,iface,signal,args,*_):
            if path==expected:
                response.extend(args.unpack())
                ready.set()
        sub=self.bus.signal_subscribe(BUS,REQ,'Response',expected,None,Gio.DBusSignalFlags.NONE,received)
        path=None
        try:
            if method=='CreateSession':params=V('(a{sv})',(options,))
            elif method=='Start':params=V('(osa{sv})',(self.session,'',options))
            else:params=V('(oa{sv})',(self.session,options))
            path=self.call(api,method,params)[0]
            if path!=expected:raise Stop('Unexpected portal response.')
            deadline=time.monotonic()+90
            while not ready.wait(.1):
                self.check()
                if time.monotonic()>deadline:raise Stop('Permission was not confirmed in time.')
            if len(response)!=2 or response[0]:raise Stop('Permission cancelled or unavailable.')
            return response[1]
        finally:
            self.bus.signal_unsubscribe(sub)
            if path and not ready.is_set():
                try:self.call(REQ,'Close',path=path)
                except GLib.Error:pass

    def open(self,*,keyboard=False,pointer=True,video=True,access=None):
        types=int(keyboard) | (2 if pointer else 0)
        self.types=types
        self.restorable=False
        self.session=self.request(RD,'CreateSession',{'session_handle_token':V('s','rs'+secrets.token_hex(10))})['session_handle']
        def closed(*_):self.cancelled=True
        self.sub=self.bus.signal_subscribe(BUS,SESSION,'Closed',self.session,None,Gio.DBusSignalFlags.NONE,closed)
        options={'types':V('u',types)}
        if access:options.update(access.device_options(types))
        self.request(RD,'SelectDevices',options)
        if pointer:self.request(SC,'SelectSources',{'types':V('u',1),'multiple':V('b',False),'cursor_mode':V('u',1)})
        result=self.request(RD,'Start',{})
        if result.get('devices',0)&types!=types:
            raise Stop('GNOME did not allow all requested controls.')
        if access:self.restorable=access.remember(types,result.get('restore_token'))
        if not pointer:return
        if len(result.get('streams',[]))!=1:
            raise Stop('Single-display pointer access unavailable.')
        self.node,props=result['streams'][0]
        self.origin=props.get('position',(0,0))
        self.size=props.get('logical_size',props.get('size'))
        if not self.size:
            self.size=self.track('GetResolution')
        if min(self.size)<=0:raise Stop('Could not determine display scale.')
        self.props=props
        if video:self.start_capture()

    def start_capture(self):
        self.check()
        if self.pipe:
            self.sink.emit('try-pull-sample',0)
            if self.pipe.set_state(Gst.State.PLAYING)==Gst.StateChangeReturn.FAILURE:
                raise Stop('Unable to resume screen capture.')
            return
        props=self.props
        result,fds=self.bus.call_with_unix_fd_list_sync(BUS,PATH,SC,'OpenPipeWireRemote',
            V('(oa{sv})',(self.session,{})),None,Gio.DBusCallFlags.NONE,4000,None,None)
        self.fd=fds.get(result.unpack()[0])
        Gst.init(None)
        src='pipewiresrc name=capture do-timestamp=true keepalive-time=300'
        self.pipe=Gst.parse_launch(src+' ! queue max-size-buffers=1 leaky=downstream ! videoconvert ! video/x-raw,format=RGB ! appsink name=frames emit-signals=false sync=false max-buffers=1 drop=true')
        source=self.pipe.get_by_name('capture')
        source.set_property('fd',self.fd)
        if 'pipewire-serial' in props:source.set_property('target-object',str(props['pipewire-serial']))
        else:source.set_property('path',str(self.node))
        self.sink=self.pipe.get_by_name('frames')
        if self.pipe.set_state(Gst.State.PLAYING)==Gst.StateChangeReturn.FAILURE:
            raise Stop('Could not start screen capture.')

    def check_focus(self,rect):
        self.check()
        active=self.active()
        if not active or active[0]!=rect[0]:
            diag.event('window.focus_lost',level='warning')
            raise Stop('Window changed. Assistant stopped.')
        if tuple(active)!=tuple(rect):
            if not isinstance(rect,list) or not is_game(getattr(self,'target',None)):
                raise Stop('The macro window moved or changed size.')
            diag.event("window.changed",old_size=rect[3:],size=active[3:])
            rect[:]=active
        if getattr(self,'size',None):
            _,x,y,w,h=rect
            ox,oy=self.origin
            sw,sh=self.size
            if min(w,h)<2 or x<ox or y<oy or x+w>ox+sw or y+h>oy+sh:
                raise Stop('Window extends outside the shared display.')

    def frame(self,rect):
        began=time.monotonic()
        self.check_focus(rect)
        ox,oy=self.origin;lw,lh=self.size
        snapshot=tuple(rect)
        _,x,y,w,h=snapshot;x-=ox;y-=oy
        if x<0 or y<0 or x+w>lw or y+h>lh:
            raise Stop('Roblox extends outside the shared display.')
        end=time.monotonic()+4
        while True:
            sample=self.sink.emit('try-pull-sample',200*Gst.MSECOND)
            if sample:break
            self.check_focus(rect)
            if time.monotonic()>end:raise Stop('No frames received from the shared display.')
        s=sample.get_caps().get_structure(0)
        fw,fh=s.get_value('width'),s.get_value('height')
        if abs(fw/fh-lw/lh)>.04:raise Stop('The capture and display aspect ratios differ.')
        b=sample.get_buffer()
        stride=(fw*3+3)&~3
        im=Image.frombytes('RGB',(fw,fh),bytes(b.extract_dup(0,b.get_size())),'raw','RGB',stride,1)
        self.frame_rect=snapshot
        visible=im.crop((round(x*fw/lw),round(y*fh/lh),round((x+w)*fw/lw),round((y+h)*fh/lh)))

        diag.captured(self,visible,'pipewire',time.monotonic()-began)
        observer=getattr(self,'observer',None)
        if observer:observer(visible)
        return visible

    def scroll_teams(self, rect, steps):
        self.scroll_at(rect, (.5, .5), steps)

    def scroll_at(self, rect, position, steps):
        self.check_focus(rect)
        _, x, y, w, h = rect
        px, py = x+round(w*position[0]), y+round(h*position[1])
        motion = V('(oa{sv}udd)', (self.session, {}, self.node, px-self.origin[0], py-self.origin[1]))
        self.call(RD, 'NotifyPointerMotionAbsolute', motion)
        self.stop.wait(.07)
        self.check_focus(rect)
        ax, ay = self.track('GetPosition')
        if max(abs(ax-px), abs(ay-py)) > 5:
            raise Stop('Pointer moved outside the scroll target.')
        self.call(RD, 'NotifyPointerAxisDiscrete', V('(oa{sv}ui)', (self.session, {}, 0, steps)))

    def leave_advance(self,rect):
        """Clear a hover only if our pointer is still on the same game window."""
        last=getattr(self,'advance_hover',None)
        self.advance_hover=None
        if not last:return
        snapshot,(fw,fh),(px,py)=last
        self.check_focus(rect)
        if tuple(rect)!=snapshot:return
        _,x,y,w,h=rect
        gx=x+px*w/fw
        gy=y+py*h/fh
        ax,ay=self.track('GetPosition')
        if max(abs(ax-gx),abs(ay-gy))>5:return
        # The advance button is in the upper centre. No click is sent here.
        tx,ty=gx,y+.48*h
        self.check_focus(rect)
        if tuple(rect)!=snapshot or not (x+5<tx<x+w-5 and y+5<ty<y+h-5):return
        motion=V('(oa{sv}udd)',(self.session,{},self.node,tx-self.origin[0],ty-self.origin[1]))
        self.call(RD,'NotifyPointerMotionAbsolute',motion)
        diag.event('stage.hover_cleared')

    def click_card(self,rect,frame_size,pt,allowed,attempt):
        self.card_attempt=attempt
        try:
            return self.click(rect,frame_size,pt,allowed)
        finally:
            self.card_attempt=None

    def click(self,rect,frame_size,pt,allowed):
        self.advance_hover=None
        diag.event('click.request',point=pt,size=frame_size,frame=getattr(self,'log_frame',None))
        ok=self._click(rect,frame_size,pt,allowed)
        diag.event('click.result',sent=ok,level='info' if ok else 'warning')
        return ok

    def _click(self,rect,frame_size,pt,allowed):
        """Use the accepted frame once. Never capture or read text on hover."""
        snapshot=tuple(rect)
        def active():
            self.check_focus(rect)
            if tuple(rect)!=snapshot or getattr(self,'frame_rect',snapshot)!=snapshot:
                diag.event('click.cancelled',reason='window_changed')
                return False
            if not allowed():
                diag.event('click.cancelled',reason='playback_interrupted')
                return False
            return True

        if not active():return False
        _,x,y,w,h=snapshot
        gx=x+pt[0]*w/frame_size[0];gy=y+pt[1]*h/frame_size[1]
        if not (x+5<gx<x+w-5 and y+5<gy<y+h-5):raise Stop('Point outside Roblox.')
        self.click_point=(round(gx),round(gy))
        motion=V('(oa{sv}udd)',(self.session,{},self.node,gx-self.origin[0],gy-self.origin[1]))
        stationary=False
        if getattr(self,'card_attempt',None) is not None:
            ax,ay=self.track('GetPosition')
            stationary=max(abs(ax-gx),abs(ay-gy))<=5
        for attempt in range(3):
            if attempt and not active():return False
            if stationary and not attempt:
                diag.event('cards.stationary',attempt=self.card_attempt+1)
            else:
                diag.event('click.move',attempt=attempt+1)
                self.call(RD,'NotifyPointerMotionAbsolute',motion)
                self.stop.wait(.055)
            if not active():return False
            ax,ay=self.track('GetPosition')
            distance=max(abs(ax-gx),abs(ay-gy))
            diag.event('click.distance',pixels=round(distance,2),accepted=distance<=5)
            if distance<=5:break
            if attempt<2:self.stop.wait(.06)
        else:
            raise PointerMiss('Pointer missed by %.0f px after three attempts. Click cancelled.'%distance)
        self.check()
        if not allowed():return False
        try:
            self.call(RD,'NotifyPointerButton',V('(oa{sv}iu)',(self.session,{},272,1)))
            diag.event('click.down')
            self.stop.wait(.14)
        finally:
            self.call(RD,'NotifyPointerButton',V('(oa{sv}iu)',(self.session,{},272,0)))
        diag.event('click.up')
        self.stop.wait(.12)
        return True

    def close(self):
        if self.pipe:self.pipe.set_state(Gst.State.NULL)
        if self.fd is not None:
            try:os.close(self.fd)
            except OSError:pass
        if self.sub:self.bus.signal_unsubscribe(self.sub)
        if self.session:
            try:self.call(SESSION,'Close',path=self.session,timeout=1000)
            except GLib.Error:pass


def same_offer(a,b):
    return bool(a and b and a['chosen']==b['chosen'] and
                [c['name'] for c in a['cards']]==[c['name'] for c in b['cards']])


def same_row(a,b):
    # Only the selected card needs a stable centre. Animated borders on
    # neighbouring cards do not change the click target.
    if not a or not b or len(a['cards'])!=len(b['cards']) or a['chosen']!=b['chosen']:return False
    x,y=(row['cards'][row['chosen']] for row in (a,b))
    return (x['name']==y['name'] and
            max(abs(x[k]-y[k]) for k in ('x','y'))<=max(6,min(x['width'],y['width'])*.10))


def clear_offer(row):
    return bool(row and not row.get('partial') and row['cards'] and
                all(c['name']!=UNKNOWN and c.get('confidence',0)>=.90 for c in row['cards']))


def refined_offer(before,after):
    """Allow an unreadable title to resolve, without replacing any known card."""
    if not before or not after or len(before['cards'])!=len(after['cards']):return False
    return all((a['name']==UNKNOWN or a['name']==b['name']) and
               abs(a['x']-b['x'])<=a['width']*.18 and
               abs(a['y']-b['y'])<=a['width']*.18 and
               abs(a['width']-b['width'])<=a['width']*.16
               for a,b in zip(before['cards'],after['cards']))


def card_point(result,attempt=0,boxes=None):
    card=result['cards'][result['chosen']]
    x,y=card['x'],card['y']
    if not attempt or not boxes:return x,y
    # Stay in the same card. The centre is left alone on the first attempt.
    left,right,bottom=boxes[result['chosen']]
    width=right-left
    dx,dy=((0,-.22),(-.19,-.10),(.19,-.10),(0,.17))[attempt-1]
    return (round(max(left+.23*width,min(right-.23*width,x+dx*width))),
            round(max(bottom-.95*width,min(bottom-.16*width,y+dy*width))))


def same_button(a,b):
    return bool(a and b and a[0]==b[0] and abs(a[1]-b[1])+abs(a[2]-b[2])<10)


def click_allowed(player):
    """Only playback controls can invalidate a decision while the pointer moves."""
    generation=getattr(player,'pause_count',0)
    delay=getattr(player,'delay',0)
    def allowed():
        return (not player.stop.is_set() and not getattr(player,'paused',player.stop).is_set()
                and generation==getattr(player,'pause_count',0) and delay==getattr(player,'delay',0))
    return allowed


def press_advance(screen,rect,frame,button,allowed,attempt=1):
    point=button[1:]
    snapshot=tuple(rect) if rect is not None else None
    sent=screen.click(rect,frame.size,point,allowed)
    diag.image_event(frame,'stage.press',target=button[0],point=point,attempt=attempt,sent=sent)
    if sent and isinstance(screen,Desktop):
        screen.advance_hover=(snapshot,frame.size,point)
    return sent


class CardSession:
    def __init__(self,token,mode,order,send):
        self.token=token
        self.count=3 if mode=='holiday' else 2
        self.order=order_of(order)
        self.send=send
        self.stop=threading.Event()
        self.status=''
        self.access=None
        self.thread=threading.Thread(target=self.run,daemon=True)

    def acquire_screen(self,target=None,**options):
        if self.access:return self.access.acquire(self.stop,target,**options)
        if os.name=='nt':
            from win_capture import WindowsDesktop
            screen=WindowsDesktop(self.stop)
        else:
            screen=Desktop(self.stop)
        screen.target=target
        try:
            screen.open(**options)
            return screen
        except Exception:
            screen.close()
            raise

    def release_screen(self,screen):
        if self.access:self.access.release(screen)
        else:screen.close()

    def show(self,msg,*,done=False,result=None):
        if msg==self.status and not done and not result:return
        self.status=msg
        if not done:diag.event("cards.status",text=diag.clean(msg))
        GLib.idle_add(lambda:self.send(kind='buffLive',token=self.token,text=msg,done=done,result=result))

    def run(self):
        diag.begin('cards',count=self.count,priority=self.order)
        screen=None
        reason='Assistant stopped.'
        try:
            self.show('Connecting to the Roblox display…')
            screen=self.acquire_screen()
            self.show('Waiting for Roblox…')
            deadline=time.monotonic()+30
            while not self.stop.wait(.15):
                screen.check()
                rect=screen.active()
                if rect:
                    self.monitor(screen,list(rect))
                    break
                if time.monotonic()>deadline:raise Stop('Roblox is not in the foreground.')
        except Stop as e:
            if not self.stop.is_set():diag.fault('cards',e)
            reason=str(e)
        except GLib.Error as e:
            diag.fault('cards.platform',e)
            reason='Unable to access the desktop. '+str(e.message)[:135]
        except Exception as e:
            diag.fault('cards',e)
            reason='Read failed. '+str(e)[:135]
        finally:
            if screen:self.release_screen(screen)
            diag.end(cancelled=self.stop.is_set())
            self.show(reason,done=True)

    def monitor(self,screen,rect,*,during=None,advance=True,expected=None,passed=None):
        mode='scan';prev=None;missing=0;rearm=0
        pending=None
        attempts=0
        integrated=bool(during and getattr(self,'raid',None))
        def clock():return time.monotonic()-getattr(self,'delay',0)
        opened=phase_start=clock()
        seen_since=None
        def press(frame,button):
            sent=press_advance(screen,rect,frame,button,click_allowed(self))
            if sent and integrated and hasattr(self,'measure'):self.measure('button',clock()-phase_start)
            return sent
        partial_streak=0
        saw_cards=False
        saw_titles=False
        self.show('Active · waiting '+str(self.count)+' cards in Roblox.')
        # On resume read immediately, using a fresh frame in case the user
        # selected a card during the handoff from the room detector.
        interval=.24 if advance else 0
        while not self.stop.wait(interval):
            interval=.24
            if during and not during():return
            frame=screen.frame(rect)
            boxes=bounds(frame,self.count)
            now=clock()
            diag.image_event(frame,'cards.scan',state=mode,expected=expected,boxes=boxes,attempts=attempts,
                             elapsed_ms=round((now-phase_start)*1000),missing=missing,partial=partial_streak)
            saw_cards=saw_cards or bool(boxes)
            if integrated and mode=='scan' and now-phase_start>4 and not boxes:
                retry=getattr(screen,'retry_capture',None)
                if retry:retry()
            if integrated and now-phase_start>35:
                if mode=='advance':issue='Advance button missing'
                elif mode=='chosen':issue='The offer is still visible after clicking'
                elif saw_titles:issue='Selection changed before the click was confirmed'
                elif saw_cards:issue='Cards are visible but titles are unreadable'
                else:issue='Cannot locate cards'
                raise Stop(f'{issue} in 35 s · {frame.width} × {frame.height}.')
            if integrated and not advance and mode=='scan' and not boxes:
                # The user may already have picked the card while resuming.
                if passed and passed(frame):return
                if self.count==2:
                    from labels import finished_stage
                    if finished_stage(frame,getattr(self,'stage_rooms',3)):return
            # A manual selection or a missed animation can leave the advance
            # button on screen without ever passing through "chosen".
            if integrated and advance and expected and mode=='scan' and not boxes:
                button=transition(frame,expected)
                if button and press(frame,button):
                    self.show(button[0]+' · waiting for loading…')
                    return
            if mode=='chosen':
                if boxes:
                    missing=0
                    if now-clicked_at<.85:continue
                    # A known offer can survive a full set of five click
                    # positions. Back off, then rank it again without a prompt.
                    if attempts>=5:
                        if not integrated or not self.loop:
                            if now-clicked_at<4:continue
                            raise Stop('Offer still open. Selection not confirmed in Roblox.')
                        if now-clicked_at<4:continue
                    again=inspect_cards(frame,self.count,self.order,boxes,recover=integrated)
                    if not refined_offer(pending,again):
                        prev=None
                        continue
                    if not same_row(prev,again):
                        prev=again
                        continue
                    # A newly readable buff may itself win. Re-rank only
                    # after two matching reads, before moving the pointer.
                    same=same_offer(pending,again)
                    if not same:
                        diag.image_event(frame,'cards.refined',previous=pending['chosen'],chosen=again['chosen'])
                    pending=again
                    pt=card_point(again,attempts%5 if same else 0,boxes)
                    self.show('Card still visible. Retrying · '+again['cards'][again['chosen']]['name'])
                    if self.press_card(screen,rect,frame,again,pt,attempts):
                        attempts+=1
                        clicked_at=phase_start=clock()
                        rearm=clicked_at+3
                    prev=None
                    continue
                prev=None
                missing+=1
                if missing<2:continue
                if integrated and hasattr(self,'measure'):self.measure('cards',clock()-opened)
                self.show('Offer closed · '+pending['cards'][pending['chosen']]['name'])
                if not advance:return
                mode='advance';prev=None;advance_since=phase_start=now
            if mode=='advance':
                if boxes:
                    # A brief animation must not reset the attempt limit.
                    mode='chosen';missing=0;prev=None
                    continue
                if not during and now-advance_since>18:
                    mode='scan';prev=None
                    self.show('Waiting for the next choice.')
                    continue
                target=expected or ('Fight Boss' if self.count==3 else None)
                button=transition(frame,target)
                if button and press(frame,button):
                    self.show(button[0]+' · waiting for the next choice.')
                    if during:return
                    mode='scan'
                prev=None
                continue
            if not boxes or now<rearm:
                prev=None
                seen_since=None
                partial_streak=0
                continue
            if seen_since is None:seen_since=now
            recover=integrated and now-phase_start>=2
            result=inspect_cards(frame,self.count,self.order,boxes,recover=recover)
            if not result or (not result.get('partial') and all(card['name']==UNKNOWN for card in result['cards'])):
                self.show('Cards detected. Waiting for readable titles…')
                prev=None
                partial_streak=0
                continue
            saw_titles=True
            if not clear_offer(result) and not same_row(prev,result):
                prev=result
                partial_streak=1
                continue
            if result.get('partial'):
                partial_streak+=1
                if partial_streak<3 or now-seen_since<3:continue
                self.show('Stable selection · using unknown card priority.')
            card=result['cards'][result['chosen']]
            if self.press_card(screen,rect,frame,result,card_point(result)):
                self.show('Click sent · '+card['name']+' · waiting for the offer to close.',result=result)
                pending=result
                attempts=1
                mode='chosen';clicked_at=phase_start=clock();missing=0
                rearm=clicked_at+3
            prev=None

        if self.stop.is_set():raise Stop('Playback stopped.')

    def press_card(self,screen,rect,frame,result,pt,attempt=0):
        allowed=click_allowed(self)
        diag.image_event(frame,'cards.decision',point=pt,attempt=attempt+1,index=result['chosen'],selected=result['cards'][result['chosen']]['name'])
        if hasattr(screen,'click_card'):
            clicked=screen.click_card(rect,frame.size,pt,allowed,attempt)
        else:
            clicked=screen.click(rect,frame.size,pt,allowed)
        diag.event('cards.click',sent=clicked)
        return clicked
