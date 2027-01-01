"""Small English labels read from colour-located game buttons, at native scale."""
from functools import lru_cache
import re
import diagnostics as diag
from PIL import Image,ImageChops,ImageOps

def masks(rgb,colour):
    r,g,b=rgb.split()
    low,sub=ImageChops.darker,ImageChops.subtract
    def above(ch,v):return ch.point([255 if x>=v else 0 for x in range(256)])
    if colour=='green':return low(above(g,132),above(sub(g,b),82))
    if colour=='bright_green':return low(above(g,188),above(sub(g,b),121))
    if colour in ('yellow','gold'):
        yellow=low(low(above(r,155),above(g,105)),low(above(sub(g,b),70),above(sub(r,b),100)))
        # Next Tier has a lime gradient. Its brightest strip passes the
        # broad yellow test, but green there is much stronger than red.
        if colour=='gold':return sub(yellow,above(sub(g,r),13))
        return yellow
    if colour in ('red','result_red'):
        # The city skyline behind the translucent result can meet the
        # broad red mask all the way down to the edge of Return.
        return low(above(r,171 if colour=='result_red' else 115),above(sub(r,g),70))
    if colour=='blue':return low(above(b,134),above(sub(b,r),75))
    raise ValueError('color')

def bars(im,colour,area,minimum,maximum):
    """Use uninterrupted stretches on either side of the text to find the bar."""
    from buffs import spans
    w,h=im.size
    x0,y0,x1,y1=map(round,(area[0]*w,area[1]*h,area[2]*w,area[3]*h))
    mask=masks(im.crop((x0,y0,x1,y1)),colour)
    width,height=mask.size
    buf=mask.tobytes()
    rows=[y for y in range(height) if buf.count(255,y*width,(y+1)*width)>=minimum*.42*w]
    results=[]
    for a,z in spans(rows,1):
        if z-a<6 or z-a>.105*h:continue
        region=mask.crop((0,a,width,z)).transpose(Image.Transpose.TRANSPOSE).tobytes()
        cols=[x for x in range(width) if region.count(255,x*(z-a),(x+1)*(z-a))>=(z-a)*.22]
        bridge=.30 if colour=='gold' else .85
        for l,r in spans(cols,max(3,round((z-a)*bridge))):
            if minimum*w<=r-l<=maximum*w and 2.6*(z-a)<r-l<24*(z-a):
                results.append((x0+l,y0+a,x0+r,y0+z))
    return results

@lru_cache(maxsize=256)
def _text(ink,size):
    from buffs import read_words,code
    mask=Image.frombytes('L',size,ink)
    box=mask.getbbox()
    if not box or box[2]-box[0]<8 or box[3]-box[1]<4:return ('',0)
    ratio=(box[2]-box[0])/(box[3]-box[1])
    if not .9<ratio<19:return ('',0)
    scaled=mask.crop(box).resize((max(5,int(50*ratio)),50),Image.Resampling.BICUBIC)
    words=list(read_words(ImageOps.expand(ImageOps.invert(scaled),15,fill=255),7))
    if len(words)!=1:return ('',0)
    return code(words[0][0]),words[0][1]

def signature(mask):
    region=mask.getbbox()
    if not region:return None
    x,y,r,b=region
    if r-x<8 or b-y<4:return None
    glyph=mask.crop(region).resize((60,14),Image.Resampling.BILINEAR)
    return (r-x)/(b-y),int(''.join('1' if c>123 else '0' for c in glyph.tobytes()),2)

@lru_cache(maxsize=1)
def bank():
    import json
    from pathlib import Path
    raw=json.loads(Path(__file__).with_name('labels.json').read_text(encoding='utf-8'))
    return {k:(r,int(s,16)) for k,(r,s) in raw.items()}

def recognise(mask,labels):
    sig=signature(mask)
    if not sig:return None
    ratio,n=sig
    candidates={}
    for variant,(aspect,ref) in bank().items():
        name=variant.split('_')[0]
        loss=(n^ref).bit_count()/840+.19*min(1,abs(ratio/aspect-1))
        candidates[name]=min(loss,candidates.get(name,2.0))
    scores=sorted((loss,name) for name,loss in candidates.items())
    score,name=scores[0]
    # Both samples spell "Teams". At small sizes they can be closer to
    # each other than to the same button on a larger screen. The panel
    # rails and close button distinguish the title from the inventory tab.
    if name in ('teams','teamstab') and name in labels:
        other=min(s for s,k in scores if k not in ('teams','teamstab'))
        if score<.25 and other-score>.065:return name
    if score<.18 and scores[1][0]-score>.065 and name in labels:return name
    return None

@lru_cache(maxsize=7)
def _letter_shapes(height):
    # Keep antialiased edges when comparing very small words. Hard thresholding
    # a six-pixel-high label can remove the crossbar or fuse adjacent letters.
    items=[]
    for variant,(aspect,bits) in bank().items():
        mask=Image.frombytes('L',(60,14),bytes(255*int(bit) for bit in f'{bits:0840b}'))
        if height<10:
            mask=mask.resize((round(height*aspect),height),Image.Resampling.BICUBIC)
        items.append((variant.split('_')[0],aspect,_unit_ink(mask)))
    return items


def _unit_ink(image):
    small=image.resize((40,10),Image.Resampling.BILINEAR).tobytes()
    mean=sum(small)/len(small)
    weights=[x-mean for x in small]
    norm=sum(a*a for a in weights)**.5
    return tuple(a/max(1,norm) for a in weights)


@lru_cache(maxsize=512)
def _small_word(pixels,size,names):
    """Match one white label at a time, never the surrounding icon or border."""
    gray=Image.frombytes('L',size,pixels)
    w,h=size
    if w<8 or h<4 or gray.getextrema()[1]<105:return None
    seen=set()
    for level in (150,110,190,75):
        ink=gray.point([255 if x>level else 0 for x in range(256)])
        # Keep the text baseline. A bright speck on a nearby HUD row must
        # not change the height of the whole word.
        rows=ink.tobytes()
        ys=[y for y in range(h) if rows.count(255,y*w,(y+1)*w)>=max(1,w//15)]
        if len(ys)<4:continue
        y,b=ys[0],ys[-1]+1
        xs=ink.crop((0,y,w,b)).getprojection()[0]
        columns=[i for i,v in enumerate(xs) if v]
        if len(columns)<6:continue
        # After scaling, a circular icon can enter the right side of the crop.
        # Compare the complete label and a version without a detached edge.
        spans=[(columns[0],columns[-1]+1)]
        for a,z in zip(columns,columns[1:]):
            if z-a<=max(1,(b-y)*.25):continue
            if a<w*.2:spans.append((z,columns[-1]+1))
            if z>w*.76:spans.append((columns[0],a+1))
        for x,r in spans:
            box=(x,y,r,b)
            if box in seen or r-x<max(7,w*.48):continue
            seen.add(box)
            aspect=(r-x)/(b-y)
            targets=[(name,ratio,ref) for name,ratio,ref in _letter_shapes(min(b-y,10)) if abs(aspect/ratio-1)<.27]
            if not any(name in names for name,_,_ in targets):continue
            sample=_unit_ink(gray.crop(box))
            scores={}
            for name,ratio,ref in targets:
                score=sum(u*v for u,v in zip(sample,ref))-.16*abs(aspect/ratio-1)
                scores[name]=max(score,scores.get(name,-1))
            best=max(scores,key=scores.get)
            if best not in names or scores[best]<.64:continue
            if any(score>scores[best]-.075 for name,score in scores.items() if name not in names):continue
            return best
    return None


def small_label(frame,box,names,*,ocr=False):
    """Enlarge only a measured text region. Points always stay in game pixels."""
    crop=frame.crop(tuple(round(a) for a in box))
    if crop.width<7 or crop.height<4:return None
    r,g,b=crop.split()
    gray=ImageChops.darker(r,ImageChops.darker(g,b))
    hit=_small_word(gray.tobytes(),gray.size,tuple(sorted(names)))
    if hit or not ocr:return hit
    # Interpolate before binarizing. The ordinary OCR path does the opposite.
    scale=min(6,84/gray.height)
    bigger=gray.resize((round(gray.width*scale),round(gray.height*scale)),Image.Resampling.BICUBIC)
    for level in (145,110):
        ink=bigger.point([255 if x>level else 0 for x in range(256)])
        hit=recognise(ink,names)
        if hit:return hit
        name,confidence=_text(ink.tobytes(),ink.size)
        if name in names and confidence>=55:return name
    return None


def matches(frame,box,labels,levels=(125,165,208),confidence=49):
    r,g,b=frame.crop(tuple(round(a) for a in box)).split()
    gray=ImageChops.darker(r,ImageChops.darker(g,b))
    for level in (155,125,190,110):
        found=recognise(gray.point([255 if x>level else 0 for x in range(256)]),labels)
        if found:return found
    if gray.height<=28 and gray.width<=250:
        hit=_small_word(gray.tobytes(),gray.size,tuple(sorted(labels)))
        if hit:return hit
    for level in levels:
        mask=gray.point([255 if x>level else 0 for x in range(256)])
        name,score=_text(mask.tobytes(),mask.size)
        if name in labels and score>=confidence:return name
    return None

def _advance_rects(frame):
    # The green bar can grow on hover, especially in narrow windows.
    w,h=frame.size
    # Marine's foliage and green roof can join the button to a backdrop
    # taller than the entire bar. Isolate its bright core in a narrower band.
    seen=set()
    for colour,left in (('green',.22),('bright_green',.31),('green',.40)):
        for box in bars(frame,colour,(left,.065,1-left,.39),.063,.36):
            x,y,r,b=box
            if box in seen or abs((x+r)/2-w/2)>.07*w or not 3.4*(b-y)<=r-x<=.28*w:continue
            if left==.40 and (x<=round(left*w) or r>=round((1-left)*w)):continue
            seen.add(box)
            yield box

def _hover_word(frame,box,names):
    """Recover lettering whose contrast changes across the entire hover bar."""
    r,g,b=frame.crop(tuple(round(a) for a in box)).split()
    gray=ImageChops.darker(r,ImageChops.darker(g,b))
    low,high=gray.getextrema()
    if high-low<16:return None
    normal=ImageOps.autocontrast(gray,cutoff=1)
    return _small_word(normal.tobytes(),normal.size,tuple(sorted(names)))

def advance_button(frame,expected=None,*,attempt=0):
    names={'nextstage':'Next Stage','fightboss':'Fight Boss'}
    for x,y,r,b in _advance_rects(frame):
        d=r-x;hi=b-y
        for a,z in ((.13,.68),(.14,.72),(.09,.87),(.055,.945)):
            box=(x+a*d,y+.10*hi,x+z*d,b-.10*hi)
            name=matches(frame,box,names)
            if not name and box[3]-box[1]>28:
                # The outline, glow or icon can shift independently of the
                # text. Compare its resampled glyphs before full-screen OCR.
                name=small_label(frame,box,names)
            if not name:name=_hover_word(frame,box,names)
            if name:
                if expected and names[name]!=expected:break
                fraction=(.50,.36,.61)[min(2,attempt)]
                return names[name],round(x+fraction*d),(y+b)//2
    return None

def raid_tiers(frame):
    """Only explicit English Tier labels in the raid title or results area.

    Preserve conflicting numbers. A room fraction, XP level or Next Tier
    button is never evidence of the current tier.
    """
    from buffs import read_words,white
    w,h=frame.size
    crop=white(frame.crop((round(w*.14),0,round(w*.86),round(.45*h))))
    if crop.getextrema()[1]<140:return set()
    # In the game font the leading 1 can resemble a 4 at some scales.
    # Require two different rasterisations of an explicit tier label.
    readings=[]
    for width in (900,1800):
        ink=crop.resize((width,round(crop.height*width/crop.width)),Image.Resampling.BICUBIC)
        tiers=set()
        for line,confidence,_ in read_words(ImageOps.invert(ink),11):
            if confidence<85 or re.search(r'\b(?:next|previous|unlock|level)\b',line,re.I):continue
            for match in re.finditer(r'\btier\s*[:#-]?\s*([1-9][0-9]?)\b(?!\s*[/.,]\d)',line,re.I):
                tiers.add(int(match[1]))
        readings.append(tiers)
    union=readings[0]|readings[1]
    if len(union)>1:return union
    return readings[0]&readings[1]


def confirm_retry(frame):
    """Match both the Retry Raid heading and its own green action button."""
    w,h=frame.size
    for x,y,r,b in bars(frame,'green',(.5,.39,.82,.81),.04,.21):
        d=r-x
        if not 0<=x-w*.5<.21*d:continue
        # The button grows on hover, but the heading stays put. Test the
        # text at both scales, never infer consent from colour alone.
        cy=(y+b)/2
        headings=[(w*.5-.64*d,y-.80*d,w*.5+.64*d,y-.48*d)]
        for scale in (.90,1.10):
            u=d*scale
            headings.append((w*.5-.67*u,cy-.92*u,w*.5+.67*u,cy-.60*u))
        if not any(matches(frame,box,{'retryraid','confirmretry'}) for box in headings):continue
        for l,t in ((.04,1),(.12,.12*(b-y)),(.17,.08*(b-y))):
            if matches(frame,(x+l*d,y+t,r-l*d,b-t),{'retry','confirm'}):
                return ('Confirm',round(x+.84*d),(y+b)//2)
    return None

def cancel_retry(frame):
    """Cancel only an identified Retry Raid prompt, never a generic red button."""
    from tower import lines
    confirm=confirm_retry(frame)
    if not confirm:return None
    for x,y,r,b in result_bars(frame,(.18,.39,.5,.81),.04,.21):
        if not y<=confirm[2]<b:continue
        if any(text=='cancel' and score>=40 for text,score,_ in lines(frame,(x,y,r,b),155)):
            return 'Cancel',(x+r)//2,(y+b)//2
    return None

LOSS_LABELS={'outoftime','defeat','defeated','raidfailed','timesup','timeup'}

def _compact_banner(frame,x,y,r,b,victory,heading,label):
    """Keep title and button verification separate when the button is zoomed."""
    d=r-x
    cx,cy=(x+r)/2,(y+b)/2
    titles={'raidcompleted'} if victory else LOSS_LABELS
    scale=d/(104 if victory else 173)
    # The button is measured in the current frame. The heading can stay at
    # its original scale while hovering or while the panel animates.
    if not heading:
        for factor in (1,.90,1.08):
            u=scale*factor
            box=(frame.width/2-91*u,cy-57*u,frame.width/2+91*u,cy-34*u)
            heading=small_label(frame,box,titles,ocr=factor==1)
            if heading:break
    if heading and not label:
        for a,z in ((-25,6),(-22,5),(-28,8)):
            box=(cx+a*scale,y+.12*(b-y),cx+z*scale,b-.08*(b-y))
            label=small_label(frame,box,{'retry'},ocr=a==-25)
            if label:break
    return heading,label


def result_bars(frame,area,minimum,maximum):
    # Prefer the bright face of Return. The dimmer mask is still useful
    # during a fade and for older panels. Keep the two searches separate.
    for colour in ('result_red','red'):
        yield from bars(frame,colour,area,minimum,maximum)


def _result_row(frame):
    """Anchor a three-button banner on its unhovered Return and Next Tier.

    The gap between Return and Retry is about a tenth of a button width.
    Retry can grow into the lime bar when hovered. Use the same inner point
    and title scale on both frames, independent of the window aspect ratio.
    """
    for x,y,r,b in result_bars(frame,(.12,.04,.50,.44),.045,.22):
        d=r-x
        if not (4.1<d/(b-y)<10 and 1.05*d<frame.width/2-(x+r)/2<1.98*d):continue
        region=frame.crop((round(x+2.35*d),y,round(x+2.85*d),b))
        if masks(region,'green').histogram()[255]>.45*region.width*region.height:
            offset=round(1.10*d)
            yield x+offset,y,r+offset,b


def victory_bars(frame):
    """Separate Retry from Next Tier before measuring the title or click."""
    rows=list(_result_row(frame))
    yield from rows
    for x,y,r,b in bars(frame,'gold',(.25,.04,.68,.44),.045,.27):
        d=r-x
        if not (4.1<d/(b-y)<14 and abs((x+r)/2-frame.width/2)<=.28*d):continue
        if any(top<(y+b)/2<bottom and (x<left-.12*d or r>right+.12*d)
               for left,top,right,bottom in rows):continue
        yield x,y,r,b


def banner_hint(frame):
    """A possible results row can block E, never authorise a click or a win."""
    return any(victory_bars(frame))


def _gold_edges(frame,x,y,r,b):
    # The centre can contain white text. Require gold inside both ends
    # instead of accepting a box inferred from the neighbouring buttons.
    for a,z in ((.08,.22),(.78,.92)):
        patch=frame.crop((round(x+a*(r-x)),y,round(x+z*(r-x)),b))
        if masks(patch,'gold').histogram()[255]<.52*patch.width*patch.height:return False
    return True


def banner_choice(frame,reason):
    """The victory and failure banners have different layouts. Avoid Next Tier."""
    w,h=frame.size
    victory=reason=='completed'
    # Keep both ends of a centred Retry bar when scaling the title crop.
    candidates=(victory_bars(frame) if victory else bars(frame,'yellow',(.50,.04,.82,.44),.055,.27))
    for x,y,r,b in candidates:
        d=r-x
        if not 4.1<d/(b-y)<14:continue
        if victory:
            if not _gold_edges(frame,x,y,r,b):continue
            u=d/104
        else:
            if not 0.008*d<=x-.50*w<.15*d:continue
            u=d/173
        titles={'raidcompleted'} if victory else LOSS_LABELS
        heading=matches(frame,(w/2-90*u,y-49*u,w/2+90*u,y-25*u),titles)
        cx=(x+r)/2-7*u
        label=matches(frame,(cx-18*u,y+u,cx+13*u,b),{'retry'}) if heading else None
        if not label and u<=1.55:
            heading,label=_compact_banner(frame,x,y,r,b,victory,heading,label)
        diag.image_event(frame,'vision.retry_banner',box=(x,y,r,b),reason=reason,
                         heading=bool(heading),retry=bool(label))
        if heading and label:
            return ('Retry',round((x+r)/2),(y+b)//2)
    return None

def victory_panel(frame):
    """Three choices: Return, Retry, Next Tier. Anchor on the red Return bar.

    The yellow and lime buttons can merge in the yellow mask. Relative to
    Return, the centre of Retry stays fixed even when it grows on hover.
    """
    def match(cx,cy,scale,*,check_return=False):
        def box(left,top,right,bottom):
            return (round(cx+left*scale),round(cy+top*scale),
                    round(cx+right*scale),round(cy+bottom*scale))
        def filled(left,colour):
            patch=frame.crop(box(left,-18,left+70,18))
            return masks(patch,colour).histogram()[255]>.72*patch.width*patch.height
        if check_return and not (filled(-225,'red') and filled(170,'red')):return None
        if not (filled(405,'gold') and filled(810,'gold') and filled(1090,'green')):return None
        if not matches(frame,box(-289,-1320,238,-1220),{'raidcompleted'}):return None
        if not matches(frame,box(503,-37,676,45),{'retry'}):return None
        return ('Retry',round(cx+640*scale),round(cy))

    for x,y,r,b in result_bars(frame,(.035,.52,.45,.98),.06,.31):
        cx,cy=(x+r)/2,(y+b)/2
        # The panel may be offset within the client. Measure Return itself
        # first. Keep the centre-based estimate for a zoomed Return button.
        measured=(r-x)/590
        centred=(frame.width/2-cx)/848
        if not (4.4<(r-x)/(b-y)<8.1 and .78<measured/centred<1.28):continue
        choice=match(cx,cy,measured)
        if not choice and abs(measured-centred)*1320>=1:
            choice=match(cx,cy,centred)
        if choice:return choice

    # If even the bright Return touches scenery, use the isolated gold
    # centre bar. Verify its two neighbours, heading and label at that
    # scale. A colour or position alone must never trigger a click.
    for x,y,r,b in bars(frame,'gold',(.235,.52,.615,.98),.06,.31):
        d=r-x
        if not 4.4<d/(b-y)<8.1:continue
        scale=d/590
        cx,cy=(x+r)/2-640*scale,(y+b)/2
        if abs(cx+848*scale-frame.width/2)>.36*d:continue
        choice=match(cx,cy,scale,check_return=True)
        if choice:return choice
    return None

def defeat_panel(frame):
    """Recognise a red results panel even when its defeat title differs.

    The header, the red Return and gold Retry must belong to one layout.
    Measure from the centre of Retry so the hover animation stays harmless.
    """
    for x,y,r,b in bars(frame,'gold',(.42,.52,.98,.98),.085,.45):
        cx,cy=(x+r)/2,(y+b)/2
        unit=(cx-frame.width/2)/.53
        if not (.83*unit<=r-x<=1.23*unit and .052*unit<b-y<.135*unit):
            continue
        def box(l,t,right,bottom):
            return (round(cx+l*unit),round(cy+t*unit),
                    round(cx+right*unit),round(cy+bottom*unit))
        def red(area):
            tile=frame.crop(box(*area))
            return masks(tile,'result_red').histogram()[255] / max(1,tile.width*tile.height)
        if not _gold_edges(frame,x,y,r,b):continue
        # The red title ribbon is on the left. A green success panel,
        # the lime Next Tier and an isolated gold action are never a loss.
        if (red((-1.51,-1.20,-.80,-1.115))<.45 or
                red((-1.47,-.028,-1.34,.028))<.65 or
                red((-.78,-.028,-.65,.028))<.65):continue
        heading=box(-1.54,-1.215,-.79,-1.095)
        text=frame.crop(heading)
        white=ImageChops.darker(ImageChops.darker(*text.split()[:2]),text.getchannel(2))
        if sum(white.histogram()[160:])<.009*white.width*white.height:continue
        if matches(frame,heading,{'raidcompleted','raidcomplete','victory'}):continue
        if not matches(frame,box(-1.31,-.042,-.99,.042),{'return'}):continue
        if not (_hover_word(frame,box(-.21,-.043,.04,.043),{'retry'}) or
                matches(frame,(x+.28*(r-x),y+.08*(b-y),x+.53*(r-x),b),{'retry'})):
            continue
        diag.image_event(frame,'vision.defeat_panel',box=(x,y,r,b))
        return ('Retry',round(cx),round(cy))
    return None


def result_choice(frame,reason):
    """Only accept Retry with its corresponding results heading."""
    if reason=='completed':
        choice=victory_panel(frame)
        if choice:return choice
    w,h=frame.size
    # A hovered timeout button expands across the middle of the window.
    # Clipping it at 50% shifts its measured centre and loses the red title.
    left=.44 if reason=='timeout' else .5
    for x,y,r,b in bars(frame,'yellow',(left,.23,.98,.98),.095,.43):
        d=r-x;hi=b-y
        if hi>.15*d:continue
        if reason=='timeout':
            cx,cy=(x+r)/2,(y+b)/2
            if not .44*d<cx-w*.5<.69*d:continue
            # The panel and the button centre stay fixed while Retry grows.
            # Verify BOTH the red heading and the label, even on a retry.
            width=(cx-w*.5)/.53
            fixed=(cx-1.54*width,cy-1.21*width,cx-1.18*width,cy-1.10*width)
            measured=(x-1.04*d,y-1.16*d,x-.68*d,y-1.07*d)
            if not (matches(frame,fixed,LOSS_LABELS) or matches(frame,measured,LOSS_LABELS)):continue
            if matches(frame,(x+.28*d,y+.08*hi,x+.53*d,b-.01*hi),{'retry'}):
                return ('Retry',round(cx),round(cy))
            continue
        if not .005*d<=x-w*.5<.19*d:continue
        if not matches(frame,(x-1.04*d,y-1.16*d,x-.47*d,y-1.07*d),{'raidcompleted','raidcomplete','victory'}):continue
        if matches(frame,(x+.28*d,y+.08*hi,x+.53*d,b-.01*hi),{'retry'}):
            if _gold_edges(frame,x,y,r,b):return ('Retry',round((x+r)/2),(y+b)//2)
    return None

def retry_button(frame,reason):
    hit=result_choice(frame,reason) or banner_choice(frame,reason)
    if hit or reason!='timeout':return hit
    return defeat_panel(frame)


def _grey_timer(frame, box):
    """Require a disabled control with a clock, not a missing gold button."""
    from buffs import read_words
    x,y,r,b=box
    w,h=r-x,b-y
    for start in (.10,.79):
        patch=frame.crop((round(x+w*start),round(y+.19*h),
                          round(x+w*(start+.11)),round(b-.19*h)))
        samples=patch.resize((8,6)).getcolors()
        if sum(n for n,rgb in samples if 40<=max(rgb)<=227 and max(rgb)-min(rgb)<=39)<30:
            return False
    for a,z in ((.04,.96),(-.94,1.08)):
        crop=frame.crop((round(x+.04*w),round(y+a*h),round(r-.04*w),round(y+z*h)))
        for threshold in (194,157):
            channels=crop.split()
            pale=ImageChops.darker(channels[0],ImageChops.darker(*channels[1:]))
            ink=pale.point([0 if v>=threshold else 255 for v in range(256)])
            rect=ImageOps.invert(ink).getbbox()
            if not rect or rect[3]-rect[1]<4:continue
            ink=ink.crop(rect)
            ink=ink.resize((round(ink.width*48/ink.height),48))
            text=''.join(t for t,_,_ in read_words(ImageOps.expand(ink,12,255),7)).lower()
            if re.search(r'\d{1,2}[:.]\d{2}|\d+[hms](?:\d+[ms])?|\d+sec',text):
                return True
    return False


def cooldown_return(frame,reason):
    """The red Return next to a grey countdown is the only safe destination."""
    if not isinstance(frame,Image.Image):return None
    won=reason=='completed'
    w=frame.width
    for compact,area in ((True,(.08,.04,.5,.44)),(False,(.035,.52,.5,.98))):
        for x,y,r,b in result_bars(frame,area,.04,.45):
            # The red panel border can merge with the red bar. Bright
            # pixels isolate the button itself from that darker frame.
            if not 4.1<(r-x)/(b-y)<13:continue
            patch=frame.crop((x,y,r,b))
            bright=ImageChops.darker(masks(patch,'red'),patch.getchannel(0).point(
                [255 if v>202 else 0 for v in range(256)])).getbbox()
            if bright and bright[2]-bright[0]>.72*(r-x):
                x,r=x+bright[0],x+bright[2]
            d=r-x
            cx,cy=(x+r)/2,(y+b)/2
            offset=(w/2-cx)/d
            three=1.04<offset<1.98
            if not (three and won or .36<offset<.76):continue
            shift=round(d*((1.1 if compact else 640/590) if three else 1.06))
            box=x+shift,y,r+shift,b
            if box[2]>w:continue
            titles={'raidcompleted','raidcomplete','victory'} if won else LOSS_LABELS
            if compact:
                u=d/(104 if three else 173)
                heading=(w/2-90*u,y-49*u,w/2+90*u,y-25*u)
            elif three:
                u=d/590
                heading=(cx-289*u,cy-1320*u,cx+238*u,cy-1220*u)
            else:
                heading=(box[0]-1.04*d,y-1.17*d,box[0]-(.47 if won else .68)*d,y-1.04*d)
            if not (matches(frame,heading,titles) or small_label(frame,heading,titles,ocr=True)):continue
            if not _grey_timer(frame,box):continue
            diag.image_event(frame,'vision.cooldown',reason=reason,box=box,button=(x,y,r,b))
            return ('Cooldown',round(cx),round(cy))
    return None

def title_height(frame):
    # Exclude the neutral Sober title bar when measuring the game canvas.
    w,h=frame.size
    for y in range(1,round(h*.15)):
        a,b=[frame.getpixel((round(w*x),y)) for x in (.25,.70)]
        if max(a)-min(a)>14 or max(abs(c-d) for c,d in zip(a,b))>8:return y if y>6 else 0
    return 0

@lru_cache(maxsize=32)
def _stage_title(size,pixels):
    from buffs import read_words
    gray=Image.frombytes('L',size,pixels)
    for level in (147,130,165):
        ink=gray.point([255 if v>level else 0 for v in range(256)])
        box=ink.getbbox()
        if not box or box[3]-box[1]<5:continue
        glyphs=ImageOps.expand(ImageOps.invert(ink.crop(box).resize((540,80))),18,fill=255)
        lines=list(read_words(glyphs,7))
        if len(lines)!=1 or lines[0][1]<72:continue
        found=re.fullmatch(r'raid\s*[-–]?\s*stage\s*([123])',lines[0][0].strip(),re.I)
        if found:return int(found[1])
    return None

def stage_number(frame):
    """Read the English standard-stage heading independently of the buttons."""
    w,h=frame.size
    bar=title_height(frame)
    unit=min(w,(h-bar)*16/9)
    box=(round(w/2-unit*.05),bar+round(unit*.013),round(w/2+unit*.05),bar+round(unit*.035))
    r,g,b=frame.crop(box).split()
    gray=ImageChops.darker(r,ImageChops.darker(g,b))
    return _stage_title(gray.size,gray.tobytes())


def finished_stage(frame,rooms=3):
    """Only resume a standard raid with a clear last room and matching action."""
    from zones import read_hud
    from buffs import transition
    if read_hud(frame)!=(rooms,rooms,0):return None
    button=transition(frame)
    if not button:return None
    n=stage_number(frame)
    if not n or button[0]!=('Fight Boss' if n==3 else 'Next Stage'):
        return None
    return n,button

def _team_map(cx,cy,scale):
    def p(x,y):
        return round(cx+(x-463.5)*scale),round(cy+(y-542.5)*scale)
    return p

def team_layout(frame):
    # The game fits its reference canvas inside the client, excluding Sober's bar.
    w,h=frame.size
    bar=title_height(frame)
    return _team_map(w/2,(h+bar)/2,min(w,(h-bar)*16/9)/927)

def _panel_edges(frame):
    """Measure the two long cyan side rails of the centred Teams popup."""
    from buffs import spans
    w,h=frame.size
    bar=title_height(frame)
    cx,cy=w/2,(h+bar)/2
    radius=.15*min(w,(h-bar)*16/9)
    if radius<38:return None
    # Even five empty rows leave rails across this central band.
    ys=[round(cy+.075*radius*i) for i in range(-8,9)]
    pixels=frame.load()
    def rail(x):
        hits=0
        for y in ys:
            r,g,b=pixels[x,y]
            if r<68 and 47<=g<=145 and 80<=b<=225 and 1.21*g<b<1.78*g and g-r>34:
                hits+=1
        return hits>=14
    def sides(sign):
        limits=sorted((round(cx+sign*.68*radius),round(cx+sign*1.25*radius)))
        return [(a+b-1)/2 for a,b in spans([x for x in range(*limits) if rail(x)],0)
                if b-a<=max(4,.05*radius)]
    left,right=sides(-1),sides(1)
    pairs=[(abs((a+b)/2-cx),a,b) for a in left for b in right]
    if not pairs:return None
    offset,a,b=min(pairs)
    if offset>max(2,.035*radius):return None
    return (a+b)/2,cy,(b-a)/2

def _team_cross(frame,measured):
    """Anchor a variable-height picker at its red X, relative to the side rails."""
    from buffs import spans
    cx,cy,radius=measured
    x=round(cx+.946*radius)
    half=max(4,round(radius*.086))
    top=round(cy-1.32*radius)
    strip=frame.crop((x-half,top,x+half,round(cy-.56*radius)))
    red=masks(strip,'red')
    lines=red.tobytes()
    hits=[y for y in range(red.height)
          if lines.count(255,y*red.width,(y+1)*red.width)>=half*.66]
    for start,end in spans(hits,max(1,half//4)):
        if not half<=end-start<=3*half:continue
        y=top+(start+end)//2
        close=red_cross(frame,(x,y),half)
        if close:return close


def _team_picker(frame,measured):
    if measured:
        cx,cy,radius=measured
        p=_team_map(cx,cy,radius/139)
    else:
        p=team_layout(frame)
    title=(*p(430,387),*p(493,412))
    close=red_cross(frame,p(595,408),max(4,p(476,540)[0]-p(464,540)[0]))
    if close and matches(frame,title,{'teams','teamstab'},levels=(155,125) if measured else ()):
        return p,close,measured
    if not measured:return None
    # Empty team slots shorten the menu. Its background tab stays readable
    # even with the selector open, so locate the foreground independently.
    close=_team_cross(frame,measured)
    if not close:return None
    header=_team_map(cx,close[2]+134.5*radius/139,radius/139)
    box=(*header(430,387),*header(493,412))
    if matches(frame,box,{'teams','teamstab'},levels=()):
        diag.image_event(frame,'team.layout',anchor='close',radius=round(radius),y=close[2])
        return p,close,measured
    # With a covered title, require both rails, the red X and the complete
    # numbered column. The target still needs portraits and a control.
    rows=_team_rows(frame,measured)
    if rows and rows[0]>close[2]+.10*radius:
        diag.image_event(frame,'team.layout',anchor='rows',radius=round(radius),rows=rows)
        return p,close,measured
    return None

def team_panel(frame):
    return _team_picker(frame,_panel_edges(frame)) is not None

def team_tab(frame,*,retry=False):
    """Locate the blue Teams button by its own label, within the inventory."""
    w,h=frame.size
    # The tab can remain visible *behind* the team picker.
    rails=_panel_edges(frame)
    if _team_picker(frame,rails):return None
    # Geometry alone may veto a background click, never select a team.
    if rails and (_team_cross(frame,rails) or _team_rows(frame,rails)):
        diag.image_event(frame,'team.tab_obscured',radius=round(rails[2]))
        return None
    for area in ((.102,.60,.232,1),(.075,.57,.32,1)):
        for x,y,r,b in bars(frame,'blue',area,.042,.14):
            d=r-x
            if not 3.35<d/(b-y)<8 or x>.24*w:continue
            if matches(frame,(x+.39*d,y+1,x+.84*d,b-1),{'teamstab','teams'}):
                return 'Teams',round(x+(.46 if retry else .60)*d),(y+b)//2
    # Hover can join the blue bar to its neighbour. Require the inventory
    # cross, the tab colour and its actual text even at the expected location.
    p=team_layout(frame)
    x,y=p(159,959)
    radius=max(4,p(476,540)[0]-p(464,540)[0])
    if (0<y<h and red_cross(frame,p(878,137),radius) and
        masks(frame.crop((*p(117,952),*p(201,966))),'blue').histogram()[255]>radius**2 and
        matches(frame,(*p(150,952),*p(190,966)),{'teamstab','teams'})):
        return 'Teams',*p(156 if retry else 169,959)
    return None

def red_cross(frame,pt,radius):
    x,y=pt
    region=frame.crop((x-radius,y-radius,x+radius,y+radius))
    red=masks(region,'red').histogram()[255]
    if red<.55*radius**2 or not any(min(p)>175 for p in region.getdata()):return None
    return 'Close',x,y

def _team_rows(frame,measured):
    """Read the pale numbers in order. An empty team occupies a shorter row."""
    from buffs import spans
    cx,cy,radius=measured
    x=cx-.85*radius
    l,r=round(x-.039*radius),round(x+.039*radius)
    top,bottom=round(cy-.86*radius),round(cy+.97*radius)
    pix=frame.load()
    lines=[]
    for y in range(top,bottom):
        for i in range(l,r):
            red,green,blue=pix[i,y]
            if red>=82 and green>=125 and blue>=148 and blue-red>28 and blue>=green>red:
                lines.append(y)
                break
    def positions(lines):
        groups=spans(lines,max(1,round(.012*radius)))
        rows=[(a+b-1)//2 for a,b in groups if .022*radius<=b-a<=.095*radius]
        if len(rows)==5 and all(b-a>=.14*radius for a,b in zip(rows,rows[1:])):
            return rows
    rows=positions(lines)
    if rows:return rows
    # In a small window a thin digit can lose its brightest pixels. Check
    # the number column at two contrasts and require all five rows to agree.
    alternatives=[]
    for level in (92,110):
        found=positions([y for y in range(top,bottom) if any(
            blue>green>red>=48 and green>=level and blue-red>24 and blue>=121
            for red,green,blue in (pix[i,y] for i in range(l,r)))])
        if not found or any(b-a>.52*radius for a,b in zip(found,found[1:])):return None
        alternatives.append(found)
    if all(abs(a-b)<=max(1,.018*radius) for a,b in zip(*alternatives)):
        return alternatives[-1]

def team_control(frame,slot):
    picker=_team_picker(frame,_panel_edges(frame))
    if not picker:return None
    p,close,measured=picker
    if slot=='close':return close
    if type(slot)!=int or not 1<=slot<=5:return None
    if measured:
        rows=_team_rows(frame,measured)
        if not rows:return None
        cx,cy,radius=measured
        x,y=round(cx+.835*radius),rows[slot-1]
    else:
        x,y=p(579,450+48*(slot-1))
    # Look for coloured portraits, not the pale text of "Copy your team here".
    half=max(3,round((p(555,450)[0]-p(357,450)[0])*.052))
    row=frame.crop((p(357,450)[0],y-half,p(555,450)[0],y+half))
    if sum(max(c)-min(c)>50 and max(c)>95 for c in row.getdata())<.24*row.width*row.height:return None
    area=frame.crop((x-half,y-half,x+half+1,y+half+1))
    green=ring=0
    for r,g,b in area.getdata():
        if g>=155 and g-r>50 and g-b>60:green+=1
        if 36<=r<=137 and g>=61 and b>84 and b>g+5 and g>r+12:ring+=1
    if green>=.035*area.width*area.height:return 'Equipped',x,y
    if measured and ring<.022*area.width*area.height:return None
    return 'Equip',x,y

def dismiss_results(frame,reason):
    choice=result_choice(frame,reason)
    if not choice or choice[1]<=frame.width*.5:return None
    # The timeout point is the centre of Retry. Completed uses its right side.
    offset=.53 if reason=='timeout' else .79
    d=(choice[1]-frame.width*.5)/offset
    return red_cross(frame,(round(frame.width*.5+1.035*d),round(choice[2]-1.13*d)),max(5,round(.055*d)))

def key_results_close(frame):
    """Only callable after the second E. A close target is never a victory signal."""
    w=frame.width
    for x,y,r,b in bars(frame,'yellow',(.5,.23,.98,.98),.095,.43):
        d=r-x
        hi=b-y
        if not .005*d<=x-w*.5<.19*d or hi>.15*d:continue
        close=red_cross(frame,(round(x+d),round((y+b)/2-1.13*d)),max(5,round(.055*d)))
        if not close:continue
        left=frame.crop((round(x-.92*d),y,round(x-.75*d),b))
        if masks(left,'red').histogram()[255]<.45*left.width*left.height:continue
        if not matches(frame,(x+.28*d,y+.08*hi,x+.53*d,b-.01*hi),{'retry'}):continue
        if not matches(frame,(x-.68*d,y+.08*hi,x-.47*d,b-.08*hi),{'return'},levels=(100,125,155,190)):continue
        if not timeout_choice(frame) and not confirm_retry(frame) and not result_choice(frame,'completed'):
            return close
    return None

def timeout_choice(frame):
    return retry_button(frame,'timeout') or cooldown_return(frame,'timeout')

def chest_field(frame):
    """The compact post-boss sidebar replaces Forfeit with Results."""
    from buffs import code,read_words,white
    w,h=frame.size
    crop=white(frame.crop((0,round(.35*h),round(min(.25*w,.31*h)),round(.73*h))))
    ink=crop.resize((540,round(540*crop.height/crop.width)),Image.Resampling.BICUBIC)
    labels={code(text) for text,confidence,_ in read_words(ImageOps.invert(ink),11)
            if confidence>=40}
    return bool(labels & {'results','mountsresults'} and
                labels & {'items','champions','itemschampions'} and
                not any('forfeit' in text for text in labels))


def normal_chest_prompt(frame,*,search=False):
    """Return a free E target, or (only during search) a safe walking scene.

    Any price, paid interaction, animation or ambiguous prompt vetoes both.
    The post-boss sidebar can authorise walking but never an E press.
    """
    from buffs import read_words,white
    w,h=frame.size
    left,top=round(w*.15),round(h*.16)
    crop=white(frame.crop((left,top,w-left,round(.83*h))))
    scale=min(3,1152/crop.width)
    ink=crop.resize(tuple(round(d*scale) for d in crop.size),Image.Resampling.BICUBIC)
    prompts=[]
    keys=[]
    for line,confidence,(x,y) in read_words(ImageOps.invert(ink),11):
        text=re.sub(r'\s+','',line.lower())
        if re.search(r'key|lock|price|cost|spend|purchase|buy|opening|opened|reward|retry|continue|dismiss',text):
            return None
        if text in ('e','[e]') and confidence>=60:
            keys.append((x,y))
        if 'chest' in text:
            match=re.fullmatch(r'((?:press|hold)?(?:e|\[e\]))?openchest(e|\[e\])?',text)
            if not match or confidence<70:return None
            prompts.append((x,y,bool(match[1] or match[2])))
    if search and not prompts and not keys:
        return ('Search',0,0) if chest_field(frame) else ('Unclear',0,0)
    if len(prompts)!=1:return None
    x,y,action=prompts[0]
    if not action and not any(abs(x-k)<.19*ink.width and abs(y-j)<.10*ink.height for k,j in keys):
        if not search or not chest_field(frame):return None
    if not (.18<x/ink.width<.82 and .12<y/ink.height<.90):return None
    return ('Closed',round(left+x/scale),round(top+y/scale))


def reward_prompt(frame):
    """Read an English dismiss instruction, never an offer to buy/open another chest."""
    from buffs import read_words,code,white
    w,h=frame.size
    x,y=round(.18*w),round(.32*h)
    crop=white(frame.crop((x,y,w-x,round(.89*h))))
    scale=min(3,1050/crop.width)
    ink=crop.resize((round(crop.width*scale),round(crop.height*scale)))
    for line,confidence,_ in read_words(ImageOps.invert(ink),11):
        if confidence>=48 and re.fullmatch(r'(?:click|tap)(?:anywhere|anywheretocontinue|anywheretoclose|anywheretodismiss|tocontinue|toclose)',code(line)):
            return True
    return False

def reward_space(frame):
    # The reward accepts a click anywhere. Use the left of the playfield
    # outside the top bar, bottom teams, right-hand buttons and edge menus.
    # Reject button-coloured patches and never click through a visible menu.
    from zones import read_hud
    if (team_panel(frame) or team_tab(frame) or timeout_choice(frame)
        or confirm_retry(frame)):return None
    choice=result_choice(frame,'completed')
    if choice:
        # A reward may overlay the final scoreboard. Its centre has no
        # controls. Leave the scoreboard open for C and the two Retry steps.
        return 'Reward',frame.width//2,frame.height//2
    room=read_hud(frame,allow_partial=True)
    if room is not None and room!=(1,1,0):
        if room!=(1,1,None) or not reward_prompt(frame):return None
    w,h=frame.size
    bar=title_height(frame)
    radius=max(4,round(min(w,h-bar)*.013))
    # A saturated background can cover the entire left side. Try more
    # interior positions, away from the top buttons and the bottom HUD.
    from inventory import panel as inventory_panel
    if inventory_panel(frame):return None
    for a,b in ((.31,.53),(.33,.6),(.27,.44),(.38,.47),(.43,.58),(.36,.38)):
        x,y=round(a*w),round(bar+b*(h-bar))
        patch=frame.crop((x-radius,y-radius,x+radius,y+radius))
        if all(masks(patch,c).histogram()[255]<radius**2 for c in ('green','yellow','red','blue')):
            return 'Reward',x,y
    # The English prompt says to click anywhere. A coloured scene alone
    # is never evidence of a reward, and the menu checks above still apply.
    if reward_prompt(frame):
        diag.image_event(frame,'loot.dismiss_fallback',reason='visible_prompt')
        return 'Reward',round(.31*w),round(bar+.53*(h-bar))
    return None
