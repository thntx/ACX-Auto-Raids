"""Timed playback of a validated project snapshot, with a single GNOME session."""
import diagnostics as diag
import time
import threading
from card_session import GLib
from recorder import GAME_KEYS, BUTTONS
from geometry import is_game, valid_rect, project
from recovery import RaidRecovery, TimedOut, OPPOSITE
from labels import finished_stage, stage_number, team_panel, confirm_retry
from zones import watch, PointGate, ClearGate, CheckpointHUD, read_hud
from buffs import UNKNOWN, bounds, inspect_cards, offer_header, transition
from card_session import Desktop, CardSession, Stop, V, RD

MOUSE={name:code for code,name in BUTTONS.items()}
LIMIT=86400_000_000


def validate(parts):
    if not isinstance(parts,list) or not 1<=len(parts)<=6:
        raise ValueError('Invalid section count.')
    total=0
    keyboard=pointer=video=False
    for index,part in enumerate(parts):
        events=part['events']
        if part.get('sourceRect') is not None and not valid_rect(part['sourceRect']):
            raise ValueError('Invalid window reference.')
        if not isinstance(events,list) or len(events)>65000:raise ValueError('Section too long.')
        duration=part['duration']
        if type(duration)!=int or duration<0 or type(part['cards'])!=bool:raise ValueError('Invalid time.')
        for key in ('stageStops','finalClear','bossClear'):
            if type(part.get(key,False))!=bool:raise ValueError('Invalid combat wait.')
        if part.get('bossClear') and (part['cards'] or part.get('zones') or part.get('finalClear') or part.get('stageStops')):
            raise ValueError('The boss needs a separate section.')
        video |= bool(part['cards'] or part.get('zones') is True or part.get('bossClear') or part.get('finalClear'))
        total+=duration
        held=set()
        prev=0
        for e in events:
            t,op,*args=e
            if type(t)!=int or not prev<=t<=duration:raise ValueError('Invalid action time.')
            prev=t
            if op in ('KP','KR'):
                if len(args)!=1 or type(args[0])!=int or args[0] not in GAME_KEYS:
                    raise ValueError('Unsupported key.')
                keyboard=True
                key=args[0]
            elif op in ('M','P','R'):
                if (len(args)!=(3 if op=='M' else 4) or args[0]!='abs'
                    or any(type(v)!=int or abs(v)>65535 for v in args[1:3])):
                    raise ValueError('Invalid coordinates.')
                pointer=True
                if op=='M':continue
                key=MOUSE[args[3]]
            else:raise ValueError('Action not allowed.')
            down=op in ('KP','P')
            if down==(key in held):raise ValueError('Unpaired key press.')
            if down:held.add(key)
            else:held.remove(key)
        if held:raise ValueError('A control is still held.')
        marks=part.get('points')
        waits=part.get('waitRules')
        if 'waitRules' in part:
            standard=part.get('stageStops')
            routes=3 if standard else 2
            if (not part['cards'] or index>=routes or len(parts)!=routes+3
                or not isinstance(waits,list) or not waits or not isinstance(marks,list)
                or len(waits)!=len(marks) or len(waits)>65000 or 'zoneLimits' in part
                or 'pointRules' in part or not (standard or part.get('finalClear'))):
                raise ValueError('Invalid checkpoints.')
            first,last=(1,3) if standard else ((1,4) if index==0 else (5,9))
            room=first
            for rule in waits:
                if (not isinstance(rule,list) or len(rule)!=2 or any(type(n)!=int for n in rule)
                    or rule[0]!=room or room>last or not 0<=rule[1]<=99):
                    raise ValueError('Check the room and enemy count at the checkpoint.')
                if rule[1]==0:room+=1
            if room!=last+1:raise ValueError('Invalid checkpoints.')
        elif part.get('stageStops') and (not isinstance(marks,list) or len(marks)!=2
                                    or not all(type(t)==int and 0<t<prev for t in marks)):
            raise ValueError('The route needs two checkpoints between movements.')
        if 'zoneLimits' in part:
            limits=part['zoneLimits']
            if (not part.get('stageStops') or not isinstance(limits,list) or len(limits)!=2 or
                    any(type(n)!=int or not 0<=n<=99 for n in limits)):
                raise ValueError('Check the two zone limits.')
        if marks is not None:
            if (not isinstance(marks,list) or not events or not marks
                or part.get('zones') is not True
                or not all(type(t)==int and 0<=t<=prev for t in marks)
                or sorted(marks if waits else set(marks))!=marks):
                raise ValueError('Invalid checkpoints.')
            mouse=set()
            for item in timeline(events,marks):
                if item[1]=='P':mouse.add(item[5])
                elif item[1]=='R':mouse.discard(item[5])
                elif item[1]=='ZONE' and mouse:raise ValueError('A checkpoint is inside a click.')
        if 'pointRules' in part:
            rules=part['pointRules']
            if (not isinstance(rules,dict) or index>1 or len(parts)!=5 or not marks
                    or not part.get('finalClear') or part.get('stageStops')):
                raise ValueError('Limits require Holiday checkpoints.')
            keys={str(t) for t in marks}
            for t,rule in rules.items():
                if (t not in keys or type(rule)!=list or len(rule)!=2
                    or any(type(n)!=int for n in rule) or not 0<=rule[1]<=99
                    or (rule[0]!=0 and rule[0] not in (range(1,5) if index==0 else range(5,10)))):
                    raise ValueError('Check the room and enemy count at the checkpoint.')
    if not (keyboard or pointer) or total>LIMIT:raise ValueError('No valid actions.')
    return keyboard,pointer or video,video


def timeline(events,marks):
    """A marker on an action boundary follows releases and precedes new presses."""
    pos=0
    for event in events:
        while pos<len(marks) and (marks[pos]<event[0] or
            (marks[pos]==event[0] and event[1] in ('KP','P'))):
            yield (marks[pos],'ZONE')
            pos+=1
        yield event
    for t in marks[pos:]:yield (t,'ZONE')


def route_suffix(part,cut,*,passed=None):
    """Use a private first-lap timeline. A key crossing a stop resumes for its remainder."""
    held={}
    stream=timeline(part['events'],[cut])
    for _,op,*args in stream:
        if op=='ZONE':break
        if op=='KP':held[args[0]]=None
        if op=='KR':del held[args[0]]
        # validate() excludes markers in mouse drags.
    events=[[0,'KP',key] for key in held]
    events.extend([t-cut,*action] for t,*action in stream)
    if not events and passed is None:raise Stop('No movement after the checkpoint. Check the end of the section.')
    points=part['points']
    marks=([t-cut for t in points if t>cut] if passed is None else
           [t-cut for t in points[passed:]])
    result=dict(part,events=events,duration=part['duration']-cut,points=marks or None,zones=bool(marks))
    if passed is not None:
        result['waitRules']=part['waitRules'][passed:]
    elif part.get('stageStops'):
        result['zoneOffset']=points.index(cut)+1
    if 'pointRules' in part:
        rules=result.pop('pointRules')
        if marks:result['pointRules']={str(t):rules.get(str(t+cut),[0,0]) for t in marks}
    diag.event('route.resume',offset_us=cut,remaining=len(events),held=len(held),markers=marks)
    return result


def room_suffix(part,room):
    # Partial checks never complete a room. Several rooms can end at the
    # same action, so preserve the remaining rules at the cut timestamp.
    for index,(target,limit) in enumerate(part['waitRules']):
        if target==room-1 and not limit:
            return route_suffix(part,part['points'][index],passed=index+1)
    return part


def holiday_part(part,room):
    """Keep the first possible movement in the live room, including partial waits."""
    if not part['events']:
        raise Stop('Holiday · record the path for room %d.'%room)
    first,last=(1,4) if room<=4 else (5,9)
    if room==first:return part
    if part.get("waitRules"):return room_suffix(part,room)
    # Assign unnamed full stops backwards. A final separator with no movement
    # after it can belong to the last room. A partial wait does not end a room.
    rules=part.get('pointRules',{})
    following=last+1
    cut=None
    for t in reversed(part.get('points') or []):
        target,limit=rules.get(str(t),[0,0])
        latest=min(last,following if limit else following-1)
        if not limit and not target and t<part['events'][-1][0]:latest=min(last-1,latest)
        target=target or latest
        if not first<=target<=latest:
            raise Stop('Holiday · check checkpoint order in rooms %d–%d.'%(first,last))
        following=target
        if target<room and cut is None and t<part['events'][-1][0]:
            cut=t
    return route_suffix(part,cut) if cut is not None else part


def chest_span(events):
    """Return the inclusive group of chest interactions with all controls up at its edges."""
    use_key=any(e[1]=='KP' and e[2]==18 for e in events)
    held=0
    start=finish=None
    for i,e in enumerate(events):
        if not held:boundary=i
        opening=(e[1]=='KP' and e[2]==18) if use_key else (e[1]=='P' and e[5]=='Left')
        if opening:
            if start is None:start=boundary
            finish=None
        if e[1] in ('KP','P'):held+=1
        elif e[1] in ('KR','R'):held-=1
        if start is not None and finish is None and not held:finish=i
    return start,finish


class CombatWait:
    """Track only confirmed live enemies in one uninterrupted combat wait."""
    def __init__(self,player):
        self.player=player
        self.direction=getattr(player,'last_movement',None)
        self.previous=None
        self.attempt=0
        self.since=self.last=None
        self.delay=player.delay

    def observe(self,hud,limit=0):
        p=self.player
        if self.direction not in OPPOSITE:return
        now=time.monotonic()
        if not hud or hud[2] is None or hud[2]<=limit or p.paused.is_set():
            self.previous=None
            return
        if hud!=self.previous or p.delay!=self.delay or now-self.last>1.5:
            self.previous=hud
            self.delay=p.delay
            self.since=now
            self.attempt=0
        self.last=now
        if now-self.since<10 or p.held or p.stop.is_set() or p.skip_zone.is_set():return
        key=self.direction if self.attempt%2==0 else OPPOSITE[self.direction]
        self.attempt+=1
        duration=self.attempt*.5
        p.screen.check_focus(p.rect)
        diag.event('combat.reposition',hud=hud,duration_s=duration,attempt=self.attempt,
                   direction={17:'W',31:'S',30:'A',32:'D'}[key])
        try:
            p.button(key,True)
            start=time.monotonic()
            # Both jumps fit inside even the first half-second movement.
            # Keep the direction down through the entire pair.
            for offset,down in ((.05,True),(.13,False),(.24,True),(.32,False),(duration,None)):
                while True:
                    if p.stop.is_set() or p.paused.is_set() or p.skip_zone.is_set():return
                    if getattr(p,'zone_error',None):raise p.zone_error
                    left=start+offset-time.monotonic()
                    if left<=0:break
                    if p.raid and duration>1 and offset==duration:
                        p.raid.finish_scan()
                        if left>getattr(type(p.screen),'motion_margin',0):p.raid.poll()
                    p.stop.wait(min(.05,left))
                    p.screen.check_focus(p.rect)
                if down is not None:p.button(57,down)
        finally:
            try:
                if 57 in p.held:p.button(57,False)
            finally:
                if key in p.held:p.button(key,False)
            if p.raid and duration>1:p.raid.finish_scan(wait=True)
        self.since=self.last=time.monotonic()


class Playback(CardSession):
    def __init__(self,msg,send,window=None,*,victories_path=None):
        self.theme=diag.theme(msg.get('theme'))
        self.window=window
        super().__init__(msg['token'],msg['mode'],msg['order'],send)
        self.parts=msg['parts']
        self.keyboard,self.pointer,self.video=validate(self.parts)
        if msg['mode']=='macro' and self.video:raise ValueError('Macros do not analyse the screen.')
        self.loop=msg.get('loop') is True
        self.routes=2 if msg['mode']=='holiday' else 3
        self.structured=(msg.get('structured') is True and msg['mode'] in ('standard','holiday')
                         and len(self.parts)==self.routes+3)
        self.raid=RaidRecovery(self,msg.get('guard') is True,victories_path) if self.structured else None
        if self.raid:
            self.raid.configure(msg.get('raidTeam',1),msg.get('chestTeam',4),msg.get('keyChest',False))
        if self.raid and (self.loop or self.raid.teams or self.parts[-1].get('visualEnding')):
            self.video=self.pointer=True
            if self.raid.teams:self.keyboard=True
        self.paused=threading.Event()
        self.pause_count=0
        self.held=[]
        self.points=None
        self.zone=None
        self.zone_error=None
        self.skip_zone=threading.Event()
        self.watcher=None
        self.started=False
        self.lap=0
        self.measured={}
        self.last_movement=None
        self.pending_stage=None
        self.pending_offer=False
        self.index=0
        self.delay=0

    def show(self,msg,*,done=False,result=None):
        wins=self.raid.victories.label() if self.raid else None
        measured=self.measured.copy()
        def publish():
            self.send(kind='player',token=self.token,text=msg,done=done,
                      lap=lap,index=index,paused=paused,running=running,result=result,wins=wins,measured=measured)
        lap,index,paused,running=self.lap,self.index,self.paused.is_set(),self.started
        diag.event('player.status',text=diag.clean(msg) if not done else 'done',done=done,
                   lap=lap,part=index,paused=paused,running=running,wins=wins)
        GLib.idle_add(publish)

    def measure(self,kind,seconds):
        self.measured[kind]=max(0,round(seconds*1e6))
        diag.event('wait.measured',category=kind,duration_us=self.measured[kind])

    def toggle_pause(self):
        if not self.started or self.stop.is_set():return
        if self.paused.is_set():self.paused.clear()
        else:
            self.paused.set()
            self.pause_count+=1

    def run(self):
        diag.begin('play',theme=self.theme,structured=self.structured,loop=self.loop,
                   video=self.video,pointer=self.pointer,keyboard=self.keyboard,parts=len(self.parts),
                   raid_team=self.raid.raid_slot if self.raid else None,chest_team=self.raid.chest_slot if self.raid else None,
                   key_chest=self.raid.key_chest if self.raid else False,priority=self.order if self.raid else None)
        self.screen=None
        outcome='stopped'
        reason='Playback stopped.'
        try:
            if self.raid:self.raid.wait_limit()
            self.show('Preparing playback…')
            self.screen=self.acquire_screen(self.window,keyboard=self.keyboard,pointer=self.pointer,video=self.video)
            self.show('Focus the selected window within 30 seconds.')
            deadline=time.monotonic()+30
            while not self.stop.wait(.07):
                self.screen.check()
                self.rect=self.screen.active()
                if self.rect:break
                if time.monotonic()>=deadline:raise Stop('The selected window is not in the foreground.')
            self.screen.check()
            if is_game(self.window):self.rect=list(self.rect)
            diag.event('window.ready',size=self.rect[3:],desktop=getattr(self.screen,'size',None),game=is_game(self.window))
            self.preflight()
            self.show('Window ready. Playback starts in one second.')
            self.wait_until(time.monotonic()+1)
            self.started=True
            if self.raid and self.video:
                frame=self.screen.frame(self.rect)
                chest=self.parts[-2]['events']
                direct_chest=(self.raid.teams and self.parts[-1].get('visualEnding')
                              and len(chest)==2 and chest[0][1:]==['KP',18]
                              and chest[1][1:]==['KR',18])
                if direct_chest and team_panel(frame):
                    frame=self.raid.reveal_chest_room()
                result=self.raid.result_at(frame)
                confirmation=self.loop and self.parts[-1].get('visualEnding') and confirm_retry(frame)
                reading=read_hud(frame,allow_partial=True) if direct_chest and not result and not confirmation else None
                if direct_chest and not result and not confirmation:
                    result=self.raid.resolve_banner(frame,reading)
                if confirmation:
                    self.raid.resume_confirmation()
                elif result and self.loop and self.parts[-1].get('visualEnding'):
                    # F9 from a finished raid must not play the first route
                    # on top of the results screen. restart rechecks the UI.
                    self.raid.restart(result[0],initial=True)
                elif result:
                    raise Stop('Raid already finished. Enable looping to retry.')
                elif reading==(1,1,0):
                    self.pending_stage='chest'
                elif self.parts[self.routes]['events'] and self.raid.live_boss(frame):
                    self.show('Room 1/1 · checking if the boss is already visible…')
                    self.wait_until(time.monotonic()+.2-self.delay)
                    if not self.raid.live_boss(self.screen.frame(self.rect)):
                        raise Stop('Boss room changed. Resume when room 1/1 is visible.')
                    self.pending_stage='boss'
                elif self.count==2 and self.parts[0].get('stageStops') and self.parts[0]['cards']:
                    self.pending_stage='standard'
                elif self.count==2 and self.parts[0]['cards']:
                    ready=finished_stage(frame)
                    if ready and self.parts[ready[0]-1]['cards']:self.pending_stage=ready[0]
                    elif not ready and self.offer_on_screen(frame,read_hud(frame,allow_partial=True)):
                        self.pending_offer=True
                elif self.count==3 and any(p['cards'] for p in self.parts[:self.routes]):
                    # Resolve Holiday inside play() so a timeout during the
                    # initial card or boss check uses normal retry handling.
                    self.pending_stage='holiday'
                # A partially covered result can still show the empty boss HUD.
                # Only a live room can clear a persisted win on resume.
                if not result and reading and reading[2] is not None and reading[2]>0:
                    self.raid.victories.new_raid()
            if self.raid and self.loop:self.screen.observer=self.raid.observe
            self.play()
            outcome='complete'
            reason='Playback finished.'
        except Stop as e:
            if not self.stop.is_set():
                outcome='blocked'
                diag.fault('playback',e)
            reason='Playback stopped.' if self.stop.is_set() else str(e).replace('Assistant stopped.', 'Playback stopped.')
        except GLib.Error as e:
            outcome='error'
            diag.fault('playback.platform',e)
            reason='GNOME error. '+str(e)[:130]
        except Exception as e:
            outcome='error'
            diag.fault('playback',e)
            reason='Playback failed. '+str(e)[:130]
        finally:
            self.started=False
            if self.screen:
                self.release()
                if self.raid:self.raid.finish_scan(wait=True,discard=True)
                self.end_zones()
                self.release_screen(self.screen)
            diag.end(outcome=outcome,lap=self.lap,part=self.index,held=len(self.held))
            self.show(reason,done=True)

    def preflight(self):
        if not self.pointer:return
        _,x,y,w,h=self.rect
        ox,oy=self.screen.origin
        sw,sh=self.screen.size
        if x<ox or y<oy or x+w>ox+sw or y+h>oy+sh:
            raise Stop('Move the entire window to the shared display.')
        for part in self.parts:
            if self.raid and part.get('visualEnding'):continue
            for e in part['events']:
                if e[1] in ('P','M','R'):self.pointer_point(part,e[3:5])

    def pointer_point(self,part,point):
        _,x,y,w,h=self.rect
        source=part.get('sourceRect') if is_game(self.window) else None
        if source:
            try:return project(point,source,(x,y,w,h))
            except ValueError as exc:raise Stop('Check the reference size for this section. '+str(exc)) from exc
        if not (x<=point[0]<x+w and y<=point[1]<y+h):
            raise Stop('Point outside the window. Check the recording reference.')
        return point

    def button(self,key,down):
        if down:self.held.append(key)
        self.screen.call(RD,'NotifyPointerButton' if key in BUTTONS else 'NotifyKeyboardKeycode',
                         V('(oa{sv}iu)',(self.screen.session,{},key,int(down))),timeout=700)
        if not down:self.held.remove(key)
        label={17:'W',30:'A',31:'S',32:'D',18:'E',35:'H',46:'C',28:'Enter',57:'Space',
               103:'Up',105:'Left',106:'Right',108:'Down'}.get(key,'other')
        diag.event('input.sent',device='mouse' if key in BUTTONS else 'keyboard',down=down,
                   control=(BUTTONS.get(key) or label) if self.structured else None,held=len(self.held))

    def release(self):
        for key in reversed(self.held.copy()):
            try:self.button(key,False)
            except Exception:diag.fault("input.release")

    def motion(self,point,verify=False):
        self.screen.check_focus(self.rect)
        x,y=self.pointer_point(self.parts[self.index],point)
        ox,oy=self.screen.origin
        self.screen.call(RD,'NotifyPointerMotionAbsolute',
                         V('(oa{sv}udd)',(self.screen.session,{},self.screen.node,x-ox,y-oy)),timeout=700)
        if verify:
            diag.event('pointer.target',point=[x-self.rect[1],y-self.rect[2]] if self.structured else None)
            for i in range(10):
                if self.stop.wait(.009):self.screen.check()
                ax,ay=self.screen.track('GetPosition')
                if abs(ax-x)<=5 and abs(ay-y)<=5:return
            raise Stop('The pointer missed the recorded point. Click cancelled.')

    @property
    def waiting(self):
        return self.points.gate.current if self.points else self.zone

    def start_zones(self,marked=False):
        self.zone_sample=None
        self.points=PointGate() if marked else None
        finished=threading.Event()
        self.skip_zone.clear()
        self.seek_cards=threading.Event()
        self.cards_ready=threading.Event()
        self.zone_error=None
        def report(current,reading):
            self.zone_sample=(time.monotonic(),reading)
            self.zone=current
        def task():
            try:watch(self.screen,self.rect,self.count,finished,self.skip_zone,report,self.seek_cards,self.cards_ready,self.points)
            except Exception as e:
                if not finished.is_set():self.zone_error=e
        worker=threading.Thread(target=task,daemon=True)
        self.watcher=(finished,worker)
        worker.start()

    def end_zones(self):
        if self.watcher:
            ready,worker=self.watcher
            ready.set()
            worker.join()
            self.watcher=None
        self.zone=None
        self.points=None

    def marked_wait(self,t):
        self.skip_zone.clear()
        if not self.points.ready.is_set() and not self.held:
            self.points.ready.wait(.35)
        self.checkpoint()
        if self.points.enter(time.monotonic()):
            self.checkpoint()
        elif self.points.sample is None:
            self.show('Could not read the counter at %.2f s. Continuing the route.'%(t/1e6))

    def finish_boss(self):
        """Read the live boss room at the boundary, never latch an earlier zero."""
        if self.held:raise Stop('Controls still held at the end of the boss route.')
        self.skip_zone.clear()
        diag.event('boss.wait')
        gate=ClearGate('boss')
        combat=CombatWait(self)
        first=last=None
        previous=None
        while True:
            delay=self.delay
            self.checkpoint()
            sample=read_hud(self.screen.frame(self.rect),allow_partial=True)
            now=time.monotonic()
            if (delay!=self.delay or self.paused.is_set() or
                (last is not None and now-last>1.0)):
                gate.observe(None)
                first=None
            last=now
            if self.paused.is_set():continue
            combat.observe(sample if sample and sample[:2]==(1,1) else None)
            confirmed=gate.observe(sample)
            diag.event("boss.sample",hud=sample,confirmed=confirmed)
            if sample==(1,1,0):
                if first is None:first=now
                if confirmed and now-first>=1.0:
                    self.checkpoint()
                    if delay!=self.delay:
                        gate.observe(None)
                        first=None
                        continue
                    self.show('Room 1/1 cleared · starting chest route.')
                    return
                status='confirming zero enemies'
            else:
                first=None
                status=('enemies remaining · %d'%sample[2] if sample and sample[:2]==(1,1)
                        and sample[2] is not None else 'waiting for the room 1/1 counter')
            if status!=previous:self.show('Boss · '+status+'. Chests locked.')
            previous=status
            self.stop.wait(.17)

    def offer_on_screen(self,frame,reading):
        if reading and (reading[:2]!=(3,3) or reading[2] not in (0,None)):
            if not offer_header(frame):return False
        # A possible offer is enough to withhold movement. Actual clicks
        # still require the stronger checks in the card monitor.
        return bool(bounds(frame,self.count))

    def resume_offer(self):
        # F9 over an open offer must not replay the approach. Determine
        # the completed stage from the HUD once the cards have closed.
        def active():
            self.checkpoint()
            return True
        self.monitor(self.screen,self.rect,during=active,advance=False)
        self.show('Cards closed · checking the completed stage…')
        def stage(im):
            found=finished_stage(im)
            if found:return (found[0],*found[1][1:])
        return self.raid.find(stage,'the completed stage after card selection',12)[0]

    def resume_standard(self):
        """Use a stable location, never elapsed recording time or an isolated digit."""
        self.show('Checking raid stage and zone…')
        shared=all(p['events']==self.parts[0]['events'] and p.get('points')==self.parts[0].get('points')
                   for p in self.parts[1:self.routes])
        def locate(frame):
            hud=read_hud(frame,allow_partial=True)
            if not hud or hud[:2]==(3,3):
                ready=finished_stage(frame)
                if ready:return (('finished',ready[0]),0,0)
            if self.offer_on_screen(frame,hud):return (('cards',0),0,0)
            if not hud:return None
            room,total,n=hud
            if total==1 and self.raid.live_boss(frame):return (('boss',0),0,0)
            if total!=3 or not 1<=room<=3 or n is None:return None
            if n==0:
                if room==3:return None
                room+=1
            stage=stage_number(frame)
            if not stage and not shared:return None
            # The first field of a vision match is compared exactly. Never
            # compare stage/room as pixel coordinates with a click tolerance.
            return (('route',stage,room),0,0)
        target=self.raid.find(locate,'the stage, zone or cards',35,stable=.32)[0]
        diag.event('standard.resume',target=target)
        if target[0]=='boss':return self.routes,None
        if target[0] in ('cards','finished'):
            stage=self.resume_offer() if target[0]=='cards' else target[1]
            self.index=stage-1
            self.raid.resume_stage(stage)
            return stage,None
        _,stage,room=target
        index=(stage or 1)-1
        part=self.parts[index]
        if not part.get('stageStops') or not part.get('events'):
            raise Stop('Check the route and both checkpoints for the detected stage.')
        if room>1:
            part=room_suffix(part,room) if part.get('waitRules') else route_suffix(part,part['points'][room-2])
        if not stage:
            # The three paths are identical. Resolve the real stage after
            # the cards, before deciding between Next Stage and Fight Boss.
            part=dict(part,checkStage=True)
        self.show(('Stage %d'%stage if stage else 'Shared route')+' · resuming in zone %d.'%room)
        return index,part

    def resume_holiday(self):
        """The first offer loads room five directly. Only the last leads to Fight Boss."""
        self.show('Holiday · checking room, cards and boss access…')
        chosen=False
        def locate(frame):
            hud=read_hud(frame,allow_partial=True)
            if bounds(frame,3):
                if chosen:return None
                return ('cards',0,0)
            if not hud or hud[:2] in ((9,9),(5,5)):
                button=transition(frame,'Fight Boss')
                if button:return button
            if not hud:return None
            room,total,n=hud
            if total==1:
                if self.raid.live_boss(frame):return ('boss',0,0)
                return None
            if total not in (4,5,9) or not 1<=room<=total or n is None:return None
            if total==5:room+=4
            if chosen and (room!=5 or n==0):return None
            if n==0:
                # The overlay may lag behind the last enemy. Never take a
                # cleared 4/9 or 9/9 as permission to start walking again.
                if room in (4,9):return None
                room+=1
            return (room,0,0)
        def active():
            self.checkpoint()
            return True
        while True:
            target=self.raid.find(locate,'the room, cards or Fight Boss in Holiday',35,
                                  press=lambda hit:hit[0]=='Fight Boss',stable=.32)[0]
            diag.event('holiday.resume',target=target,after_cards=chosen)
            if target=='cards':
                chosen=True
                # If a manual choice wins the race, locate can recognise
                # the next screen. find still verifies it before any action.
                self.monitor(self.screen,self.rect,during=active,advance=False,passed=locate)
                self.show('Holiday · waiting for room 5 or Fight Boss…')
                continue
            if target=='Fight Boss':
                self.raid.wait_start(boss=True,holiday=True)
                return self.routes,None
            if target=='boss':return self.routes,None
            index=int(target>=5)
            part=holiday_part(self.parts[index],target)
            self.show('Holiday · resuming from room %d.'%target)
            return index,part

    def wait_clear(self,kind,point=None):
        """Require a confirmed threshold or a later room. Never advance on a timer."""
        gate=ClearGate(kind,holiday_first=self.count==3 and self.index==0,point=point)
        self.skip_zone.clear()
        combat=CombatWait(self)
        numbered=kind in (1,2)
        guard=None
        if point is not None or numbered:
            totals=(3,) if numbered or self.count==2 else ((4,9) if self.index==0 else (5,9))
            guard=getattr(self,'checkpoint_hud',None)
            if not guard or guard.totals!=totals:
                guard=self.checkpoint_hud=CheckpointHUD(totals)
            guard.limit=point[1] if point else 0
        diag.event("zone.wait",gate=kind,point=point)
        first=None
        if numbered:
            # Decide before releasing a held key or extending the movement clock.
            # An unrelated or unreadable room must not arm this separator.
            while True:
                frame=self.screen.frame(self.rect)
                first=read_hud(frame,allow_partial=True)
                if not self.paused.is_set():break
                self.checkpoint()
            if not gate.applies(first):
                diag.event('zone.skipped',gate=kind,hud=first)
                return
            # This first sample only decides whether the stop applies.
            if guard.limit:first=None
        before=time.monotonic()
        old_delay=self.delay
        held=self.held.copy()
        self.release()
        if self.held:raise Stop('Some controls could not be released.')
        # Never wait on capture while a movement key is held. Time spent
        # draining the last scan belongs to this wait, not the next step.
        if getattr(self,'raid',None) and not numbered:self.raid.finish_scan(wait=True)
        if point is not None:
            room,limit=point
            title=(('Zone ' if numbered else 'Room ')+str(room) if room else 'Current room')+' · target ≤ '+str(limit)
        else:
            title=('End of stage · waiting for the room to clear' if kind=='final' else
                   'Zone %d · waiting for the room to clear'%kind)
        previous=None
        last_offer=None
        while True:
            self.checkpoint()
            if self.skip_zone.is_set():break
            if first is not None:
                reading,first=first,None
            else:
                frame=self.screen.frame(self.rect)
                reading=read_hud(frame,allow_partial=numbered,guard=guard)
            offer=None
            # A dimmed HUD can retain a plausible but stale room or enemy
            # count. Only override it with the English heading and a verified
            # row on two consecutive frames. The monitor verifies again.
            overlay=reading is not None and offer_header(frame)
            if reading is None or overlay:
                # The offer can replace the HUD before the second zero frame.
                # This is read-only. Only monitor() can click after clearance.
                row=inspect_cards(frame,self.count,self.order,recover=bool(self.raid and time.monotonic()-before>2))
                if row and ((not overlay and row.get('partial')) or any(c['name']!=UNKNOWN for c in row['cards'])):
                    offer=tuple(c['name'] for c in row['cards'])
            if self.paused.is_set():
                gate=ClearGate(kind,holiday_first=self.count==3 and self.index==0,point=point)
                previous=last_offer=None
                continue
            diag.image_event(frame,'zone.sample',gate=kind,hud=reading,overlay=bool(overlay),
                             offer=offer,streak=gate.streak,elapsed_ms=round((time.monotonic()-before)*1000))
            if (numbered or point is not None or overlay) and offer and offer==last_offer:
                self.delay=old_delay+time.monotonic()-before
                self.show('Cards confirmed. Route finished.')
                return True
            last_offer=offer
            cleared=gate.observe(reading,offer)
            if guard and guard.limit:
                diag.image_event(frame,'zone.confirm',point=point,hud=reading,consecutive=gate.streak,
                                 required=gate.required,accepted=cleared)
            if cleared:
                if guard:guard.confirm()
                break
            # A changed room, card overlay or unreadable count never triggers movement.
            valid=reading and not (offer or overlay) and reading[1]>1
            if valid and point and point[0]:
                actual=reading[0]+(4 if kind=='point' and self.index==1 and reading[1]==5 else 0)
                # An earlier Holiday room with live enemies can also block
                # arrival at the next checkpoint. Never nudge a later room.
                valid=actual<=point[0]
            combat.observe(reading if valid else None,point[1] if point else 0)
            if kind=='final' and not offer and time.monotonic()-before>4:
                retry=getattr(self.screen,'retry_capture',None)
                if retry:retry()
            if reading and reading[1]>1:
                state='Room %d/%d'%reading[:2]
                state+=' · Remaining %d'%reading[2] if reading[2] is not None else ' · Reading enemies'
            else:
                state='Checking counters'
            if guard and guard.limit and gate.streak:
                state+=' · Confirming %d/%d'%(gate.streak,gate.required)
            status=title+' · '+state+'. Use the wait shortcut to skip.'
            if status!=previous:self.show(status)
            previous=status
            self.stop.wait(.15)
        if not self.skip_zone.is_set() and hasattr(self,'measure'):
            self.measure('zone',time.monotonic()-before-(self.delay-old_delay))
        diag.event("zone.released",gate=kind,manual=self.skip_zone.is_set())
        self.skip_zone.clear()
        self.checkpoint()
        for key in held:
            self.screen.check_focus(self.rect)
            self.button(key,True)
        # Combat extends the route without consuming any of the movement or
        # card budget. Include any manual pause exactly once.
        self.delay=old_delay+(time.monotonic()-before)
        self.show('Playback resumed.')

    def checkpoint(self):
        self.screen.check_focus(self.rect)
        if self.zone_error:raise self.zone_error
        if self.raid:self.raid.finish_scan()
        if not self.paused.is_set() and not self.waiting:return
        before=time.monotonic()
        down=self.held.copy()
        self.release()
        if self.held:raise Stop('Some controls could not be released.')
        previous=None
        combat=CombatWait(self)
        observed=None
        while self.paused.is_set() or self.waiting:
            zone=self.waiting
            state=(self.paused.is_set(),zone)
            if state!=previous:
                if state[0]:self.show('Paused. All controls released.')
                elif zone:self.show('Room %d/%d · waiting until no enemies remain. Use the wait shortcut to skip.'%zone)
                previous=state
            if self.zone_error:raise self.zone_error
            # Older recordings use a separate HUD watcher. Only the player
            # sends inputs, and a cached sample cannot extend a streak.
            if zone and not state[0]:
                if self.points:
                    with self.points.lock:sample=(self.points.sampled,self.points.sample)
                else:sample=self.zone_sample
                if sample and sample[0]!=observed:
                    observed,reading=sample
                    combat.observe(reading if reading and reading[:2]==zone else None)
            else:combat.observe(None)
            self.stop.wait(.04)
            self.screen.check_focus(self.rect)
        if self.raid:self.raid.finish_scan(wait=True)
        if any(k in BUTTONS for k in down):
            self.motion(self.last_point,True)
        for key in down:
            self.screen.check_focus(self.rect)
            self.button(key,True)
        self.delay+=time.monotonic()-before
        self.show('Playback resumed.')

    def wait_until(self,end,*,motion=False):
        while True:
            self.checkpoint()
            left=end+self.delay-time.monotonic()
            if left<=0:return
            if motion and self.raid and left>getattr(type(self.screen),'motion_margin',0):
                self.raid.poll()
                left=max(0,end+self.delay-time.monotonic())
            self.stop.wait(min(left,.055))

    def event(self,e):
        op=e[1]
        if op in ('KP','KR'):
            opening=(op=='KP' and e[2]==18 and self.raid and self.raid.teams
                     and self.index==self.routes+1)
            if opening:
                if self.raid.slot!=self.raid.chest_slot:
                    raise Stop('Chests · CHEST team not confirmed.')
                self.screen.check_focus(self.rect)
            self.button(e[2],op=='KP')
            if op=='KP' and e[2] in OPPOSITE:self.last_movement=e[2]
            if opening:
                # The prompt can be hidden behind effects. Play the recorded
                # press and release on time, then wait for the real outcome.
                self.raid.first_attempt_at=time.monotonic()
                diag.event('loot.open_attempt',team=self.raid.slot)
        else:
            self.last_point=e[3:5]
            previous=tuple(self.rect)
            self.motion(self.last_point,op=='P')
            if op!='M':
                self.checkpoint()
                if previous!=tuple(self.rect):
                    previous=tuple(self.rect)
                    self.motion(self.last_point,op=='P')
                    self.screen.check_focus(self.rect)
                    if previous!=tuple(self.rect):raise Stop('Window still moving. Click cancelled.')
                self.button(MOUSE[e[5]],op=='P')

    def play(self):
        # A timeout invalidates the entire timeline, including pending key
        # releases, card selections and the room watcher. Never resume mid-route.
        while True:
            try:
                return self.play_runs()
            except TimedOut:
                diag.event('raid.timeout',level='warning',lap=self.lap,part=self.index)
                self.release()
                if self.raid:self.raid.finish_scan(wait=True,discard=True)
                self.end_zones()
                if self.held:raise Stop('Some controls could not be released.')
                if not self.raid or not self.loop:raise Stop('Time ran out.')
                self.skip_zone.clear()
                self.zone_error=None
                self.delay=0
                self.raid.restart('timeout')

    def chest_step(self,opening=False,final=False):
        # Freeze the recording during visual checks as well as team changes.
        # Never stretch a key press or replay a burst of overdue input.
        if self.held:raise Stop('Controls still held while checking the chest.')
        before=time.monotonic()-self.delay
        completed=False
        if opening:
            self.raid.begin_loot()
            completed=self.raid.prepare_chest(self.last_movement)
        else:
            completed=self.raid.loot_result(final)
        if final or completed:
            self.raid.restore_combat()
            if self.raid.slot!=self.raid.raid_slot:raise Stop('RAID team not confirmed. Ending locked.')
        self.delay=time.monotonic()-before
        self.checkpoint()
        return completed

    def play_runs(self):
        while True:
            self.lap+=1
            diag.stage(self.lap,0)
            diag.event('lap.begin',pending_stage=self.pending_stage,offer=self.pending_offer)
            self.delay=0
            start=0
            resumed=None
            if self.lap==1 and self.pending_offer:
                self.pending_stage=self.resume_offer()
            if self.lap==1 and self.pending_stage=='chest':
                self.index=self.routes
                self.finish_boss()
                start=self.routes+1
            elif self.lap==1 and self.pending_stage=='boss':
                start=self.routes
            elif self.lap==1 and self.pending_stage=='standard':
                start,resumed=self.resume_standard()
            elif self.lap==1 and self.pending_stage=='holiday':
                start,resumed=self.resume_holiday()
            elif self.lap==1 and self.pending_stage:
                start=self.pending_stage
                self.index=start-1
                self.raid.resume_stage(start)
            lap_start=time.monotonic()-self.delay
            base=lap_start
            next_index=start
            while next_index<len(self.parts):
                self.index=next_index
                next_index+=1
                part=self.parts[self.index]
                if self.index==start and resumed is not None:part=resumed
                diag.stage(self.lap,self.index)
                events=part['events']
                diag.event('stage.begin',duration_us=part['duration'],actions=len(events),
                           zones=bool(part.get('zones')),markers=part.get('points'),cards=part['cards'],
                           boss=bool(part.get('bossClear')),automatic_ending=bool(part.get('visualEnding')))
                self.checkpoint_hud=None
                # Only the chest immediately following a recorded boss route
                # can use that route's last direction. F9 on a clear has none.
                if not (self.raid and self.index==self.routes+1 and start<=self.routes):
                    self.last_movement=None
                marks=part.get('points') or []
                sequence=list(timeline(events,marks)) if marks else events
                first_use=last_use=None
                attempted=False
                if self.raid and self.index==self.routes+1 and self.raid.teams:
                    first_use,last_use=chest_span(sequence)
                if self.raid and self.index==self.routes+2:
                    if part.get('visualEnding'):
                        # Legacy presses in saved projects must never be
                        # replayed on an unknown result screen or on Next Tier.
                        self.show('Ending · waiting for the raid result…')
                        first=next((e[0] for e in events if e[1]=='P'),0)
                        self.wait_until(base+first/1e6)
                        reason=self.raid.wait_result() if self.loop else 'completed'
                        tail=(part['duration']-(events[-1][0] if events else 0))/1e6
                        self.raid.restart(reason,tail=tail if reason=='completed' else 0)
                        continue
                self.show('Boss · playing recorded route.' if self.index==self.routes and self.raid else 'Playing…')
                rules=part.get('pointRules')
                waits=part.get('waitRules')
                separate=part.get('stageStops')
                zone=part.get('zoneOffset',0) if part is resumed else 0
                early_cards=False
                if part.get('zones') is True and not separate and not rules and not waits:self.start_zones(marked=bool(marks))
                # Legacy room monitors already consume their own stream.
                # Explicit room waits and boss movement use one background
                # sampler, joined only after releasing the movement keys.
                motion=bool(self.raid and self.index<=self.routes and
                            (not separate or waits) and not self.watcher)
                for step,e in enumerate(sequence):
                    target=base+e[0]/1e6
                    self.wait_until(target,motion=motion)
                    late=time.monotonic()-self.delay-target
                    if e[1]!='M' or step%40==0:
                        diag.event('timeline.step',step=step,action=e[1],expected_us=e[0],
                                   late_ms=round(late*1000,2),
                                   delay_ms=round(self.delay*1000),held=len(self.held))
                    # An OS stall must not make the next key-up or the next
                    # jump immediately overdue. Preserve the remaining gaps.
                    if motion and e[1] in ('KP','KR') and late>.005:
                        self.delay+=late
                        diag.event('timeline.rebased',step=step,late_ms=round(late*1000,2))
                    if step==first_use and self.chest_step(opening=True):break
                    if e[1]=='ZONE':
                        zone+=1
                        if waits or separate or rules:
                            if waits:
                                early_cards=self.wait_clear('point',waits[zone-1])
                            elif separate:
                                limit=part.get('zoneLimits',[0,0])[zone-1]
                                early_cards=self.wait_clear(zone,[zone,limit]) if limit else self.wait_clear(zone)
                            else:
                                early_cards=self.wait_clear('point',rules.get(str(e[0]),[0,0]))
                            if early_cards:break
                        else:self.marked_wait(e[0])
                    else:self.event(e)
                    if first_use is not None and first_use<=step<=last_use:
                        if (e[1]=='KR' and e[2]==18) or (e[1]=='R' and e[5]=='Left'):
                            attempted=True
                        # Check at a rest between groups, never inside a rapid
                        # series of E presses or a held movement.
                        final_use=step==last_use
                        if final_use or (attempted and not self.held and
                            not (sequence[step+1][1]=='KP' and sequence[step+1][2]==18)):
                            attempted=False
                            if self.chest_step(final=final_use):break
                if motion:self.raid.finish_scan(wait=True)
                final=separate or part.get('finalClear')
                if marks or final:self.end_zones()
                if final and not waits and not early_cards:self.wait_clear('final')
                end=base+part['duration']/1e6
                if early_cards and events:end-=max(0,events[-1][0]-e[0])/1e6
                if self.watcher:
                    # Keep watching the last zone through the planned wait.
                    # Only one consumer reads PipeWire at a time.
                    if part['cards']:self.seek_cards.set()
                    while not self.cards_ready.is_set():
                        self.checkpoint()
                        left=end+self.delay-time.monotonic()
                        if left<=0:break
                        self.stop.wait(min(left,.048))
                    self.end_zones()
                if part['cards']:
                    if final:
                        # Even a new recording with a zero tail needs a card window.
                        end=max(end,base+(e[0] if early_cards else events[-1][0] if events else 0)/1e6+3)
                    def in_window():
                        self.checkpoint()
                        return bool(self.raid and final) or time.monotonic()<end+self.delay
                    if part is resumed and part.get('checkStage'):
                        next_index=self.resume_offer()
                        self.index=next_index-1
                        self.raid.resume_stage(next_index)
                        end=time.monotonic()-self.delay
                    elif in_window():
                        boss=self.index==self.routes-1
                        target=('Fight Boss' if boss else 'Next Stage') if self.raid else None
                        self.monitor(self.screen,self.rect,during=in_window,
                                     advance=not (self.count==3 and self.index==0),expected=target)
                        if self.raid and final:
                            self.raid.wait_start(boss=boss,holiday=self.count==3)
                            # The next room is already active. The recorded
                            # card interval is only for fixed playback.
                            end=time.monotonic()-self.delay
                if part.get('bossClear'):
                    remaining=end+self.delay-time.monotonic()
                    if remaining>.1:
                        self.show('Boss · recorded pause of %.2f s before reading the counter.'%remaining)
                self.wait_until(end)
                if part.get('bossClear'):self.finish_boss()
                base=max(end,time.monotonic()-self.delay)
            diag.event("lap.end",elapsed_s=round(time.monotonic()-lap_start,2))
            if not self.loop:return
            self.wait_until(lap_start+.1)
