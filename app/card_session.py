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
            raise Stop('Share just one screen and allow pointer access.')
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
                raise Stop('Keep the whole window inside the shared display.')

    def frame(self,rect):
        began=time.monotonic()
        self.check_focus(rect)
        ox,oy=self.origin;lw,lh=self.size
        snapshot=tuple(rect)
        _,x,y,w,h=snapshot;x-=ox;y-=oy
        if x<0 or y<0 or x+w>lw or y+h>lh:
            raise Stop('Keep all of Roblox inside the shared display.')
        end=time.monotonic()+4
        while True:
            sample=self.sink.emit('try-pull-sample',200*Gst.MSECOND)
            if sample:break
            self.check_focus(rect)
            if time.monotonic()>end:raise Stop('No frames received. Check the shared display.')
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

    def click_card(self,rect,frame_size,pt,verify,attempt):
        self.card_attempt=attempt
        try:
            return self.click(rect,frame_size,pt,verify)
        finally:
            self.card_attempt=None

    def click(self,rect,frame_size,pt,verify):
        self.advance_hover=None
        diag.event('click.request',point=pt,size=frame_size,frame=getattr(self,'log_frame',None))
        ok=self._click(rect,frame_size,pt,verify)
        diag.event('click.result',sent=ok,level='info' if ok else 'warning')
        return ok

    def _click(self,rect,frame_size,pt,verify):
        self.check_focus(rect)
        snapshot=tuple(rect)
        if getattr(self,'frame_rect',snapshot)!=snapshot:return False
        _,x,y,w,h=rect
        gx=x+pt[0]*w/frame_size[0];gy=y+pt[1]*h/frame_size[1]
        if not (x+5<gx<x+w-5 and y+5<gy<y+h-5):raise Stop('Point outside Roblox.')
        px=gx-self.origin[0];py=gy-self.origin[1]
        motion=V('(oa{sv}udd)',(self.session,{},self.node,px,py))
        # A compositor update can lag behind a delivered motion. Reposition
        # only while the same target is visible. Never repeat a button press.
        for attempt in range(3):
            self.check_focus(rect)
            if snapshot!=tuple(rect):return False
            if attempt:
                if not verify(self.frame(rect)):return False
                self.check_focus(rect)
                if snapshot!=tuple(rect):return False
            # Hovering can shift the measured centre by a few pixels.
            # Keep the pointer still if it already meets the click tolerance.
            stationary=False
            if getattr(self,'card_attempt',None) is not None:
                ax,ay=self.track('GetPosition')
                stationary=max(abs(ax-gx),abs(ay-gy))<=5
                self.click_point=(round(gx),round(gy))
            if stationary:
                diag.event('cards.stationary',attempt=self.card_attempt+1)
            else:
                diag.event('click.move',attempt=attempt+1)
                self.call(RD,'NotifyPointerMotionAbsolute',motion)
                self.stop.wait(.105)
            self.check_focus(rect)
            if snapshot!=tuple(rect):return False
            fresh=self.frame(rect)
            if fresh.size!=frame_size or not verify(fresh):
                diag.image_event(fresh,'click.cancelled',reason='size' if fresh.size!=frame_size else 'target')
                return False
            self.check_focus(rect)
            if snapshot!=tuple(rect):return False
            ax,ay=self.track('GetPosition')
            distance=max(abs(ax-gx),abs(ay-gy))
            diag.event('click.distance',pixels=round(distance,2),accepted=distance<=5)
            if distance<=5:break
            if attempt<2:self.stop.wait(.06)
        else:
            raise PointerMiss('Pointer missed by %.0f px after three attempts. Click cancelled.'%distance)
        self.check()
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
    if not same_offer(a,b):return False
    return all(x['name']==y['name'] and max(abs(x[k]-y[k]) for k in ('x','y','width'))<=max(6,x['width']*.04)
               for x,y in zip(a['cards'],b['cards']))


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


class AdvanceClick:
    """Bound pre-press retries separately from sent clicks awaiting a load."""
    def __init__(self):
        self.misses=0
        self.after=0

    def ready(self,now):
        return self.misses<3 and now>=self.after

    def press(self,screen,rect,frame,button,verify,clock):
        from labels import advance_point
        point=advance_point(frame,button,self.misses)
        snapshot=tuple(rect) if rect is not None else None
        sent=screen.click(rect,frame.size,point,verify)
        diag.image_event(frame,'stage.press',target=button[0],point=point,
                         attempt=self.misses+1,sent=sent)
        if isinstance(screen,Desktop):
            screen.advance_hover=(snapshot,frame.size,point)
            if not sent:screen.leave_advance(rect)
        if not sent:
            self.misses+=1
            self.after=clock()+2.5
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
            self.show('Focus Roblox within 30 seconds.')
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
        notified=False
        integrated=bool(during and getattr(self,'raid',None))
        def clock():return time.monotonic()-getattr(self,'delay',0)
        opened=phase_start=clock()
        seen_since=None
        previous_button=None
        advance_click=AdvanceClick()
        manual_streak=0
        def press(frame,button):
            delay=getattr(self,'delay',0)
            def verify(new):
                if self.stop.is_set() or (during and not during()):return False
                if delay!=getattr(self,'delay',0) or bounds(new,self.count):return False
                current=transition(new,button[0])
                return (same_button(button,current) and not self.stop.is_set()
                        and not getattr(self,'paused',self.stop).is_set())
            sent=advance_click.press(screen,rect,frame,button,verify,clock)
            if not sent and advance_click.misses==3:
                self.show('Could not verify the button. Press '+button[0]+' in Roblox to continue.')
            return sent
        partial_streak=0
        saw_cards=False
        saw_titles=False
        self.show('Active · waiting '+str(self.count)+' cards in Roblox.')
        while not self.stop.wait(.24):
            if during and not during():return
            frame=screen.frame(rect)
            boxes=bounds(frame,self.count)
            now=clock()
            diag.image_event(frame,'cards.scan',state=mode,expected=expected,boxes=boxes,attempts=attempts,
                             elapsed_ms=round((now-phase_start)*1000),missing=missing,partial=partial_streak)
            saw_cards=saw_cards or bool(boxes)
            if integrated and advance_click.misses and expected and not boxes:
                # A manual click can win the race between detection and hover.
                # wait_start will confirm the new room again before any movement.
                from zones import read_hud
                loaded=self.raid.loaded_room(read_hud(frame),expected=='Fight Boss',self.count==3)
                manual_streak=manual_streak+1 if loaded else 0
                if manual_streak>=2:
                    diag.image_event(frame,'stage.advanced_without_press',expected=expected)
                    return
            else:manual_streak=0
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
                    if finished_stage(frame):return
            # A manual selection or a missed animation can leave the advance
            # button on screen without ever passing through "chosen".
            if integrated and advance and expected and mode=='scan' and not boxes:
                if not advance_click.ready(now):
                    previous_button=None
                    continue
                button=transition(frame,expected)
                if same_button(previous_button,button):
                    if press(frame,button):
                        if integrated and hasattr(self,'measure'):self.measure('button',clock()-phase_start)
                        self.show(button[0]+' · waiting for loading…')
                        return
                    button=None
                previous_button=button
            else:previous_button=None
            if mode=='chosen':
                if boxes:
                    missing=0
                    if now-clicked_at<.85:continue
                    if attempts>=5:
                        if now-clicked_at<4:continue
                        if getattr(self,'raid',None) and self.loop:
                            if not notified:
                                diag.image_event(frame,'cards.unconfirmed',attempts=attempts,level='warning')
                                self.show('Offer still open. Choose a card in Roblox to continue.')
                                notified=True
                            continue
                        raise Stop('Offer still open. Selection not confirmed in Roblox.')
                    again=inspect_cards(frame,self.count,self.order,boxes,recover=integrated)
                    if not refined_offer(pending,again):
                        prev=None
                        continue
                    if not same_row(prev,again):
                        prev=again
                        continue
                    # A newly readable buff may itself win. Re-rank only
                    # after two matching reads, then verify once more at click.
                    same=same_offer(pending,again)
                    if not same:
                        diag.image_event(frame,'cards.refined',previous=pending['chosen'],chosen=again['chosen'])
                    pending=again
                    pt=card_point(again,attempts if same else 0,boxes)
                    self.show('Card still visible. Retrying · '+again['cards'][again['chosen']]['name'])
                    if self.press_card(screen,rect,frame,again,pt,during,attempts):
                        attempts+=1
                        clicked_at=clock()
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
                if not advance_click.ready(now):
                    prev=None
                    continue
                target=expected or ('Fight Boss' if self.count==3 else None)
                button=transition(frame,target)
                if same_button(prev,button):
                    if press(frame,button):
                        if integrated and hasattr(self,'measure'):self.measure('button',clock()-phase_start)
                        self.show(button[0]+' · waiting for the next choice.')
                        if during:return
                        advance_click=AdvanceClick()
                        mode='scan'
                    prev=None
                else:prev=button
                continue
            if not boxes or now<rearm:
                prev=None
                seen_since=None
                partial_streak=0
                continue
            if seen_since is None:seen_since=now
            recover=integrated and now-seen_since>=2
            result=inspect_cards(frame,self.count,self.order,boxes,recover=recover)
            if not result or (not result.get('partial') and all(card['name']==UNKNOWN for card in result['cards'])):
                self.show('Cards detected. Waiting for readable titles…')
                prev=None
                partial_streak=0
                continue
            saw_titles=True
            if not same_row(prev,result):
                prev=result
                partial_streak=1
                continue
            if result.get('partial'):
                partial_streak+=1
                if partial_streak<3 or now-seen_since<3:continue
                self.show('Stable selection · using unknown card priority.')
            card=result['cards'][result['chosen']]
            if self.press_card(screen,rect,frame,result,card_point(result),during):
                self.show('Click sent · '+card['name']+' · waiting for the offer to close.',result=result)
                pending=result
                attempts=1
                notified=False
                mode='chosen';clicked_at=phase_start=clock();missing=0
                rearm=clicked_at+3
            prev=None

        if self.stop.is_set():raise Stop('Playback stopped.')

    def press_card(self,screen,rect,frame,result,pt,during,attempt=0):
        delay=getattr(self,'delay',0)
        def confirm(new):
            if new.size!=frame.size or self.stop.is_set():return False
            current=inspect_cards(new,self.count,self.order,recover=bool(during and getattr(self,'raid',None)))
            if not current or result['chosen']!=current['chosen']:return False
            if attempt or not same_row(result,current):
                # A hover may enlarge a card. Check the actual interior on
                # every retry, even when title and centre have not moved.
                if not refined_offer(result,current):return False
                i=result['chosen']
                card=current['cards'][i]
                boxes=bounds(new,self.count)
                if len(boxes)!=self.count:return False
                l,r,b=boxes[i]
                if (abs(pt[0]-card['x'])>.32*card['width'] or
                    not l+.12*(r-l)<pt[0]<r-.12*(r-l) or
                    not b-1.08*(r-l)<pt[1]<b-.08*(r-l) or
                    abs(card['width']/result['cards'][i]['width']-1)>.15):return False
            return ((not during or during()) and not self.stop.is_set()
                    and not getattr(self,'paused',self.stop).is_set()
                    and delay==getattr(self,'delay',0))
        diag.image_event(frame,'cards.decision',point=pt,attempt=attempt+1,index=result['chosen'],selected=result['cards'][result['chosen']]['name'])
        if hasattr(screen,'click_card'):
            clicked=screen.click_card(rect,frame.size,pt,confirm,attempt)
        else:
            clicked=screen.click(rect,frame.size,pt,confirm)
        diag.event('cards.click',sent=clicked)
        return clicked
