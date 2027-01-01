"""Read the enemy count and room fraction from three aligned HUD counters."""
import diagnostics as diag
import json
import time
import re
from functools import lru_cache
from itertools import combinations
from pathlib import Path
from PIL import Image,ImageChops,ImageFilter

@lru_cache(maxsize=1)
def numbers():
    return json.loads((Path(__file__).parent/'numbers.json').read_text(encoding='utf-8'))

def digit(im):
    ratio=im.width/im.height
    small=im.resize((9,13),Image.Resampling.BILINEAR)
    bits=int(''.join('1' if v>=115 else '0' for v in small.tobytes()),2)
    scores={}
    for n,r,v in numbers():
        error=abs(ratio-r)
        if error>.32:continue
        loss=(bits^v).bit_count()+error*10
        scores[n]=min(loss,scores.get(n,999))
    if not scores:return None
    ranked=sorted((d,n) for n,d in scores.items())
    loss,n=ranked[0]
    if n<0 or loss>24 or len(ranked)>1 and ranked[1][0]-loss<1.6:return None
    return n

def group_boxes(mask,minh,maxh):
    # Bound the amount of work in textured scenes by scanning only long runs.
    w,h=mask.size
    rows=mask.tobytes()
    run=re.compile(b'\xff{%d,}'%max(2,round(minh*.23)))
    prev=[];groups=[]
    for y in range(h):
        current=[]
        for match in run.finditer(rows,y*w,(y+1)*w):
            a,b=match.start()-y*w,match.end()-y*w
            overlaps=[z for x,r,z in prev if a<r and x<b]
            if overlaps:
                g=overlaps[0]
                for alt in overlaps[1:]:
                    if alt is g:continue
                    g[0]=min(alt[0],g[0]);g[1]=min(alt[1],g[1]);g[2]=max(alt[2],g[2])
                    g[4]+=alt[4];alt[4]=0
                    for entry in prev+current:
                        if entry[2] is alt:entry[2]=g
                g[0]=min(g[0],a);g[2]=max(g[2],b);g[3]=y+1;g[4]+=b-a
            else:
                g=[a,y,b,y+1,b-a];groups.append(g)
            current.append([a,b,g])
        prev=current
    return [(x,y,r,b) for x,y,r,b,k in groups if minh<=b-y<=maxh and
            1.55*(b-y)<=r-x<=5.4*(b-y) and k>.31*(r-x)*(b-y)]

def bars(rgb,*,with_clock=False,tinted=False):
    w,h=rgb.size
    r,g,b=rgb.split()
    low,high,sub=ImageChops.darker,ImageChops.lighter,ImageChops.subtract
    def band(ch,a,z):
        return ch.point([255 if a<=v<=z else 0 for v in range(256)])
    navy=low(low(band(r,0,40),band(g,20 if tinted else 24,80)),low(band(b,32,105),low(band(sub(g,r),8 if tinted else 12,255),band(sub(g,b),0,2))))
    peak=high(high(r,g),b)
    black=low(band(peak,0,50),band(sub(peak,low(low(r,g),b)),0,16))
    unit=min(h/.24,w*.5625/.76)
    masks=[navy,black]
    if w<600:
        masks.append(navy.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3)))
    for mask in masks:
        boxes=sorted(group_boxes(mask,max(6,unit*.013),unit*.085))
        # At small sizes a slash can split the navy capsule into two pieces.
        fragments=[(l,t,r2,b) for (l,t,r,b),(l2,t2,r2,b2) in zip(boxes,boxes[1:])
                   if 0<=l2-r<=2 and abs(t2-t)+abs(b2-b)<=2 and r2-l<5.4*(b-t)]
        boxes=sorted(boxes+fragments)
        if not 3<=len(boxes)<=24:continue
        seen=False
        for a,b,c in combinations(boxes,3):
            # With a tiny HUD one of the symbols can split the capsule.
            # Reconstruct its width only when the timer and both outer
            # edges agree with the spacing of the three counters.
            clock=b[2]-b[0]
            if (w<600 and .065*w<clock<.09*w and abs(b[0]+b[2]-w)<.035*w
                and 1.15*clock<b[0]-a[0]<1.34*clock
                and .3*clock<c[0]-b[2]<.5*clock):
                if a[2]-a[0]<.74*clock:a=(a[0],a[1],a[0]+round(.86*clock),a[3])
                if c[2]-c[0]<.74*clock:c=(c[0],c[1],c[0]+round(.86*clock),c[3])
            width=a[2]-a[0];height=a[3]-a[1]
            if abs(a[0]+c[2]-w)>.17*w or not .44*(c[2]-c[0])<=width<=1.40*(c[2]-c[0]):continue
            if abs(b[0]+b[2]-w)>.09*w:continue
            if not 0<=b[0]-a[2]<=max(width,c[2]-c[0]) or not 0<=c[0]-b[2]<=max(width,c[2]-c[0]):continue
            if abs(b[1]-a[1])+abs(b[3]-a[3])>.63*height:continue
            if abs(c[1]-a[1])+abs(c[3]-a[3])>.49*height:continue
            seen=True
            yield (a,b,c) if with_clock else (a,c)
        if seen:return

def read_box(bw,box,right,*,check_icon=False):
    x,y,r,b=box;h=b-y
    patch=bw.crop((x+1,y+round(h*.15),r-1,b-round(h*.15)))
    glyphs=[]
    # Slash and numbers may share columns at small scales. Follow the strokes.
    points={(i%patch.width,i//patch.width) for i,v in enumerate(patch.tobytes()) if v}
    strokes=[]
    while points:
        todo=[points.pop()];stroke=[]
        while todo:
            u,v=todo.pop();stroke.append((u,v))
            for neighbor in ((u-1,v),(u+1,v),(u,v+1),(u,v-1)):
                if neighbor in points:
                    points.remove(neighbor)
                    todo.append(neighbor)
        xs,ys=zip(*stroke)
        left,top=min(xs),min(ys)
        width,height=max(xs)-left+1,max(ys)-top+1
        if height<h*.32 or width<2:continue
        glyph=Image.new('L',(width,height))
        for u,v in stroke:glyph.putpixel((u-left,v-top),255)
        strokes.append((left,glyph))
    strokes.sort(key=lambda pair:pair[0])
    glyphs=[im for _,im in strokes]
    # First symbol is an icon. Never reinterpret the last digit of 10 as zero.
    if right:
        if len(glyphs)!=4:return None
        a,b=digit(glyphs[1]),digit(glyphs[3])
        if not a or not b or not 1<=a<=b:return None
        return a,b
    if not check_icon and len(glyphs)==1 and box[2]-box[0]<2.55*h and strokes[0][0]>.30*patch.width:
        # The Roblox menu can occlude the skull on a narrow window.
        return digit(glyphs[0])
    if not 2<=len(glyphs)<=4:return None
    if check_icon:
        # Without the skull, two digits can masquerade as an icon and a
        # single digit. Do not silently drop the tens place.
        if strokes[0][0]>.33*patch.width:return None
        if strokes[1][0]<.30*patch.width:return None
        if len(strokes)==2 and strokes[1][0]<.40*patch.width and box[2]-box[0]>=2.55*h:return None
    values=[digit(im) for im in glyphs[1:]]
    if any(v is None for v in values):return None
    if len(values)>1 and not values[0]:return None
    return int(''.join(map(str,values)))

def hud_shape(gray,box,right):
    x,y,r,b=box
    w=r-x
    # Ignore the left-hand icon. Match only rendered digits and the slash.
    part=(.42,.89) if right else ((.28,.86) if w<2.55*(b-y) else (.51,.87))
    mask=gray.crop((x+round(w*part[0]),y,x+round(w*part[1]),b))
    mask=mask.point([max(0,min(255,(i-63)*2)) for i in range(256)])
    extent=mask.point([0 if i<62 else 255 for i in range(256)]).getbbox()
    if not extent:return None
    l,t,r,b=extent
    if b-t<4 or r-l<2:return None
    ratio=(r-l)/(b-t)
    if not right and ratio>1.17:return None
    small=mask.crop(extent).resize((20 if right else 9,10),Image.Resampling.BILINEAR)
    return ratio,small.tobytes()

@lru_cache(maxsize=1)
def hud_samples():
    raw=json.loads((Path(__file__).parent/'hud_shapes.json').read_text(encoding='utf-8'))
    return [(tuple(n) if isinstance(n,list) else n,r,bytes.fromhex(v)) for n,r,v in raw]

def match_reading(gray,box,right):
    desc=hud_shape(gray,box,right)
    if desc is None:return None
    ratio,vec=desc
    values={}
    for n,r,ref in hud_samples():
        if isinstance(n,tuple)!=right or abs(ratio/r-1)>.38:continue
        loss=sum(abs(a-b) for a,b in zip(vec,ref))/(255*len(vec))+.10*abs(ratio/r-1)
        values[n]=min(loss,values.get(n,1))
    ranked=sorted((loss,n) for n,loss in values.items())
    if not ranked:return None
    loss,n=ranked[0]
    if loss<(.117 if right else .152) and (len(ranked)<2 or ranked[1][0]-loss>.023):return n
    return None

class CheckpointHUD:
    """Check the three capsules as a unit, relative to the game window."""
    def __init__(self,totals):
        self.totals=totals
        self.anchor=None
        self.candidate=None
        self.limit=0

    def aligned(self,size,left,clock,right):
        w,h=size
        x,y,r,b=clock
        height=b-y
        cx,cy=(x+r)/2,(y+b)/2
        if abs(cx-w/2)>max(height*.85,w*.017):return False
        if not .02*h<cy<.205*h:return False
        if not .03*w<r-x<.17*w:return False
        if abs((x-left[2])-(right[0]-r))>height*.7:return False
        if abs((right[3]+right[1])/2-cy)>height*.28:return False
        if abs((left[3]+left[1])/2-cy)>height*.28:return False
        if self.anchor and self.anchor[0]==size:
            # The left capsule can grow for double digits. The clock stays put.
            ref=self.anchor[1]
            if max(abs(u-v) for u,v in zip(ref,clock))>max(3,height*.45):return False
            if abs(self.anchor[2][2]-left[2])>max(3,height*.55):return False
        return True

    def confirm(self):
        if self.candidate:self.anchor=self.candidate


def checked_count(pale,left,white,tiny):
    """For a partial stop, compare independent contrast levels inside the enemy capsule."""
    votes=[read_box(mask,left,False,check_icon=True) for mask in (white,tiny)]
    x,y,r,b=left
    # A third vote on the small crop avoids treating a fading digit as a match.
    crop=pale.crop(left)
    bright=crop.point([255 if v>=180 else 0 for v in range(256)])
    votes.append(read_box(bright,(0,0,r-x,b-y),False,check_icon=True))
    values={v for v in votes if v is not None}
    if len(values)!=1:return None,votes
    n=values.pop()
    if votes.count(n)<2 and match_reading(pale,left,False)!=n:return None,votes
    return n,votes


def read_hud(image,*,allow_partial=False,guard=None):
    found=_read_hud(image,allow_partial=allow_partial,guard=guard)
    if found is None and not (guard and guard.limit) and image.width>=1400:
        # Only the top band contains the HUD. Require agreement at two
        # scales, never infer a cleared room or a dead boss from a fallback.
        band=image.crop((0,0,image.width,round(image.height*.24)+1))
        readings=[]
        for width in (1100,1292):
            h=round(image.height*width/image.width)
            scaled=Image.new('RGB',(width,h))
            scaled.paste(band.resize((width,round(h*.24)),Image.Resampling.BICUBIC))
            reading=_read_hud(scaled,tinted=True)
            if not reading or not reading[2] or reading[1] not in (7,9):break
            readings.append(reading)
        if len(readings)==2 and readings[0]==readings[1]:
            found=readings[0]
            diag.image_event(image,'hud.scaled',hud=found)
    diag.image_event(image,'hud.read',partial=allow_partial,room=found[0] if found else None,
                     rooms=found[1] if found else None,enemies=found[2] if found else None)
    return found

def room_fraction(pale,white,tiny,box):
    """Read the icon, both room digits and separator at the detected scale."""
    height=box[3]-box[1]
    mask=tiny if height<18 else white
    room=read_box(mask,box,True)
    if height<14 or not room:
        alternate=match_reading(pale,box,True)
        if alternate is not None:room=alternate
    room=room or read_box(tiny if mask is white else white,box,True)
    if room:return room
    # Anti-aliased strokes can join the slash and room digit. Re-read
    # only the actual capsule and require agreement at two higher levels.
    patch=pale.crop(box)
    votes=[]
    for threshold in (165,180,200):
        ink=patch.point([255 if v>=threshold else 0 for v in range(256)])
        value=read_box(ink,(0,0,*patch.size),True)
        if value:votes.append(value)
    if len(votes)>=2 and len(set(votes))==1:return votes[0]


def boss_count(pale,box):
    """Retry a merged boss digit on its own capsule, with the skull present."""
    x,y,r,b=box
    votes=[]
    def vote(area,levels):
        patch=pale.crop(area)
        for threshold in levels:
            ink=patch.point([255 if v>=threshold else 0 for v in range(256)])
            value=read_box(ink,(0,0,*patch.size),False,check_icon=True)
            if value is not None:votes.append(value)
    vote(box,(165,180,200))
    # A bright effect can erase the top of both outer borders at once.
    # Recover only height, keeping the original horizontal bounds so
    # neither the timer nor the boss health text can supply a digit.
    width,height=r-x,b-y
    if len(votes)<2 and 3.55*height<width<5*height:
        pad=round((width/3.1-height)/2)
        vote((x,y-pad,r,b+pad),(117,150,180))
    if len(votes)>=2 and len(set(votes))==1:return votes[0]


def restore_room_border(left,right):
    """Only expand a clipped outer capsule if the opposite edge still lines up."""
    _,top,_,bottom=left
    x,y,r,b=right
    height=bottom-top
    if not .65*height<=b-y<height:return None
    if not .75*(left[2]-left[0])<=r-x<=1.3*(left[2]-left[0]):return None
    tolerance=max(1,round(.08*height))
    if y>top and abs(b-bottom)<=tolerance:return (x,top,r,b)
    if b<bottom and abs(y-top)<=tolerance:return (x,y,r,bottom)
    return None


def _read_hud(image,*,allow_partial=False,guard=None,tinted=False):
    """A numbered separator can identify its room even if the enemy count is blurry."""
    w,h=image.size
    band=image.crop((round(w*.12),0,round(w*.88),round(h*.24)))
    r,g,b=band.split()
    pale=ImageChops.darker(r,ImageChops.darker(g,b))
    white=pale.point([255 if v>=150 else 0 for v in range(256)])
    tiny=pale.point([255 if v>=117 else 0 for v in range(256)])
    rooms=set()
    answers=set()
    positions=set()
    if guard:guard.candidate=None
    for left,clock,right in bars(band,with_clock=True,tinted=tinted):
        if guard:
            dx=round(w*.12)
            enemy=(left[0]+dx,left[1],left[2]+dx,left[3])
            timer=(clock[0]+dx,clock[1],clock[2]+dx,clock[3])
            location=(right[0]+dx,right[1],right[2]+dx,right[3])
            aligned=guard.aligned(image.size,enemy,timer,location)
            if guard.limit and not aligned:
                diag.image_event(image,'hud.checkpoint',enemy_box=enemy,timer_box=timer,reason='alignment')
                continue
        # Tiny text suffers from aliasing. Cross-check the fraction against
        # normalized digit shapes and read the two fields independently.
        mask=tiny if right[3]-right[1]<18 else white
        room=room_fraction(pale,white,tiny,right)
        if not room:
            # Transparent HUD backgrounds sometimes hide a few rows of the
            # navy border. Recover the crop, never reuse the previous digits.
            expanded=restore_room_border(left,right)
            if expanded:
                room=room_fraction(pale,white,tiny,expanded)
                if room:diag.image_event(image,'hud.border_restored',before=right,after=expanded,room=room)
        if not room:continue
        if guard and guard.limit and room[1] not in guard.totals:
            diag.image_event(image,'hud.checkpoint',enemy_box=enemy,timer_box=timer,room=room,reason='room')
            continue
        rooms.add(room)
        votes=None
        if guard and guard.limit:
            count,votes=checked_count(pale,left,white,tiny)
        else:
            count=read_box(mask,left,False)
            if count is None:count=match_reading(pale,left,False)
            if count is None:count=read_box(tiny if mask is white else white,left,False)
            if count is None and room==(1,1):count=boss_count(pale,left)
        if guard:
            if aligned and room[1] in guard.totals:positions.add((timer,enemy))
            diag.image_event(image,'hud.checkpoint',enemy_box=enemy,timer_box=timer,room=room,
                             votes=votes,count=count,reason='read' if count is not None else 'uncertain')
        if count is not None:answers.add((*room,count))
    if guard:
        if len(positions)==1 and len(rooms)==1:
            guard.candidate=(image.size,*positions.pop())
        elif guard.limit:
            diag.image_event(image,'hud.checkpoint',candidates=len(positions),reason='ambiguous' if positions else 'missing')
            return None
    if allow_partial:
        if len(rooms)!=1:return None
        if len(answers)!=1:return (*next(iter(rooms)),None)
    return next(iter(answers)) if len(answers)==1 else None


class ZoneGate:
    """A missing counter is not evidence that the room is clear."""
    def __init__(self):
        self.current=None
        self.last=None
        self.streak=0
        self.cleared=set()
        self.cards=0

    def update(self,reading,offer=False):
        self.cards=self.cards+1 if offer else 0
        if self.cards>=2:
            self.skip()
            return
        if reading is None:
            self.last=None;self.streak=0
            return
        room,total,n=reading
        signature=(room,total,n==0)
        self.streak=self.streak+1 if self.last==signature else 1
        self.last=signature
        if self.streak<2:return
        if self.current and (room,total)!=self.current:
            if room<=self.current[0] or total!=self.current[1]:return
            self.skip()
            self.last=None;self.streak=0
            return
        if n==0:
            self.skip()
        elif (room,total) not in self.cleared:
            self.current=(room,total)

    def skip(self):
        if self.current:self.cleared.add(self.current)
        self.current=None


def watch(screen,rect,count,finished,skip,report,seek_cards,cards_ready,points=None):
    """Own the video stream only during a route. The player owns all inputs."""
    from buffs import bounds,inspect_cards
    gate=ZoneGate()
    while not finished.is_set():
        frame=screen.frame(rect)
        if finished.is_set():break
        received=time.monotonic()
        reading=read_hud(frame)
        if reading and reading[1]==1:reading=None  # The boss room has a separate gate.
        offer=False
        if points is not None:gate=points.gate
        if seek_cards.is_set() or (gate.current and not reading):
            boxes=bounds(frame,count)
            if boxes:offer=not gate.current or bool(inspect_cards(frame,count,boxes=boxes))
        if points is not None:
            skipped=skip.is_set()
            if skipped:skip.clear()
            points.observe(reading,offer,skipped,received)
        else:
            if skip.is_set():
                skip.clear()
                gate.skip()
            gate.update(reading,offer)
            report(gate.current,reading)
        if seek_cards.is_set() and gate.cards>=2:
            cards_ready.set()
            return
        if finished.wait(.15):break


class PointGate:
    """Cache readings while moving. Only a timeline marker can start a wait."""
    def __init__(self):
        import threading
        self.lock=threading.Lock()
        self.ready=threading.Event()
        self.sample=None
        self.sampled=0
        self.gate=ZoneGate()

    def enter(self,now):
        with self.lock:
            if not self.sample or now-self.sampled>.45:return None
            room,total,n=self.sample
            if n>0:
                # A new marker is an independent decision, even in the same room.
                self.gate=ZoneGate()
                self.gate.current=(room,total)
            return self.gate.current

    def observe(self,reading,offer,skip,now):
        with self.lock:
            self.sample=reading
            self.sampled=now
            self.ready.set()
            if skip:self.gate.skip()
            if self.gate.current:self.gate.update(reading,offer)
            return self.gate.current


SEVEN_ROOM_MAPS=('desert','curse','ninja','ants','marine')


def raid_rooms(theme):
    return 7 if theme in SEVEN_ROOM_MAPS else 9


class ClearGate:
    # Each stop needs its own fresh set of observations. Unknown frames reset it.
    def __init__(self,kind,*,holiday_first=False,point=None,rooms=9):
        self.rooms=rooms
        self.point=point
        self.current_room=None
        self.above=set()
        self.previous_count=None
        self.required=2
        self.kind=kind
        self.holiday_first=holiday_first
        self.last=None
        self.streak=0

    def applies(self,reading):
        """Only arm a numbered stop when that exact zone is visible."""
        if self.kind not in (1,2):return True
        return reading is not None and reading[1]>1 and reading[0]==self.kind

    def observe(self,reading,offer=None):
        evidence=None
        self.required=3 if self.kind=='boss' else 2
        if self.kind=='boss':
            if reading==(1,1,0):evidence=reading
        elif reading and reading[1]>1:
            room,total,n=reading
            if self.point is not None:
                # A continuous counter and separate counters for each section
                # both describe the same route. Do not mix their readings.
                target,limit=self.point
                if self.kind in (1,2) and not self.applies(reading):return True
                actual=room+4 if self.kind=='point' and not self.holiday_first and total==self.rooms-4 else room
                if not target:
                    # An unnumbered checkpoint belongs to the room in which
                    # we stopped, even if the HUD skips its last zero frame.
                    if self.current_room is None:self.current_room=actual
                    target=self.current_room
                if actual>target:
                    evidence=('passed',room,total)
                elif actual==target and n is not None:
                    if n>limit:
                        self.above.add((room,total))
                    else:
                        evidence=('threshold',room,total)
                        # Entering a room can briefly show a low count before
                        # its enemies load. An initial low needs a longer run
                        # of consistent samples than an observed crossing.
                        if limit:
                            if (room,total) not in self.above:self.required=6
                            if self.last==evidence and n>self.previous_count:self.streak=0
                            self.previous_count=n
            elif self.kind=='final':
                # The first section always ends in room four.
                end=room==total or (self.holiday_first and (room,total)==(4,self.rooms))
                if end and n==0:evidence=reading
            elif not self.applies(reading):
                # The counter changed while waiting. Ignore the other zone's enemies.
                return True
            elif n==0:evidence=reading
        elif self.kind=='final' and reading is None and offer:
            evidence=offer
        self.streak=(self.streak+1 if evidence==self.last else 1) if evidence else 0
        self.last=evidence
        return self.streak>=self.required
