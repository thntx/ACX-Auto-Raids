"""Card detection from visible pixels only. All positions are relative to the game."""
import diagnostics as diag
import base64
import csv
import io
import json
import math
import os
import re
import subprocess
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import median

from PIL import Image, ImageChops, ImageFilter

HERE=Path(__file__).resolve().parent
NAMES=json.loads((HERE/'buff_catalog.json').read_text(encoding='utf-8'))
UNKNOWN='Unknown'
OCR=HERE/'ocr'


def order_of(order):
    if not isinstance(order,list) or len(order)!=len(NAMES) or sorted(order)!=sorted(NAMES):
        raise ValueError('Incomplete card priorities.')
    return order


def best(names,order):
    """Stable minimum means ties go to the leftmost option."""
    order_of(order)
    return min(range(len(names)), key=lambda i:order.index(names[i] if names[i] in NAMES else UNKNOWN))


def code(name):
    return re.sub('[^a-z]', '', name.lower())


def navymask(rgb):
    r,g,b=rgb.split()
    gb=ImageChops.subtract(b,g)
    dark=ImageChops.darker
    def band(channel,a,b):
        return channel.point([255 if a<=v<=b else 0 for v in range(256)])
    return dark(dark(band(r,0,34),band(g,17,84)),dark(band(b,43,129),band(gb,15,68)))


def spans(indices,gap):
    if not indices:return []
    out=[];start=prev=indices[0]
    for v in indices[1:]:
        if v-prev>gap+1:
            out.append((start,prev+1));start=v
        prev=v
    out.append((start,prev+1))
    return out


def bounds(frame,count):
    # The artwork can occupy most of the card. Search the common bottom
    # panels separately so icons and scenery cannot split a card in two.
    boxes=_bounds(frame,count,.49,.72) or _bounds(frame,count,.25,.81) or _bounds(frame,count,.51,.65)
    if boxes:return boxes
    # Hover can join both bodies via dark pixels between their titles.
    # Measure only the clear strip below the descriptions, independently
    # of the window aspect ratio, then validate the full offer.
    w,h=frame.size
    unit=min(1.,.5625*w/h)
    for lower,upper in ((.17,.245),(.19,.235),(.145,.215)):
        boxes=_bounds(frame,count,.5+lower*unit,.5+upper*unit)
        if boxes and card_layout(frame,boxes):return boxes
    return anchored_boxes(frame,count)

def _bounds(frame,count,top,bottom_edge):
    """Identify a centred row of matching card bodies; reject mixed layouts."""
    w,h=frame.size
    if w<370 or h<250:return []
    scale=min(1.,640/w,540/h)
    sw,sh=round(w*scale),round(h*scale)
    small=frame.resize((sw,sh),Image.Resampling.NEAREST)
    mask=navymask(small)
    u=min(sh,sw*.5625)
    y0,y1=int(top*sh),int(bottom_edge*sh)
    mat=mask.crop((0,y0,sw,y1)).transpose(Image.Transpose.TRANSPOSE).tobytes()
    side=y1-y0
    cols=[x for x in range(sw) if mat.count(255,x*side,(x+1)*side)>=.225*side]
    groups=[(a,b) for a,b in spans(cols,max(1,int(.014*u))) if .195*u<=b-a<=.63*u]
    if len(groups)!=count:return []
    widths=[b-a for a,b in groups];mw=median(widths)
    if min(widths)<.76*max(widths) or abs((groups[0][0]+groups[-1][1])/2-sw/2)>.075*sw:return []
    if any((nxt[0]-cur[1])>.55*mw for cur,nxt in zip(groups,groups[1:])):return []
    boxes=[]
    for a,b in groups:
        d=b-a;mid=(a+b)/2
        l,r=round(a+.14*d),round(b-.14*d)
        rows=mask.crop((l,0,r,sh)).tobytes()
        good=[y for y in range(int(.15*sh),int(.935*sh)) if rows.count(255,y*(r-l),(y+1)*(r-l))>.68*(r-l)]
        bands=spans(good, max(2,round(d*.095)))
        strong=[y for x,y in bands if y-x>max(3,.055*d) and y>sh*.47]
        if not strong:return []
        bottom=max(strong)
        near_bottom=round(bottom-.095*d)
        points=[x for x in range(max(0,a-int(d*.08)),min(sw,b+int(d*.08))) if mask.getpixel((x,near_bottom))]
        stripes=[(x,z) for x,z in spans(points,2) if x<=mid<z and .83*d<=z-x<=1.17*d]
        if stripes:a,b=stripes[0]
        boxes.append((round(w*a/sw),round(w*b/sw),round(h*bottom/sh)))
    if max(v[2] for v in boxes)-min(v[2] for v in boxes)>.13*mw/scale:return []
    return boxes


def norm(v):
    avg=sum(v)/len(v)
    centered=[x-avg for x in v]
    amp=math.sqrt(sum(x*x for x in centered)) or 1
    return [x/amp for x in centered]


# Normalised letter shapes for "Choose a card". The title is independent
# of the two room counters and remains visible while hovering over a buff.
_CHOOSE=norm(base64.b64decode("FW2skDuqOwMDCAkKDhoXExgcFBIZHBQTGh4fGhIREx0fHxoQEgQCAgIGBgsLDDnCd6+DllenUSMHCCAmCgYXKhIIICsSCSAoDQ0PCyUiHwoPCSEkCQwnIxsaIiUNIVG+qlMGDRyepaFDQp6kXCeNp303lI9JRZqfXwwLUqSigQ0LRJ+hP2WlpG5roptenaa0nkAEBReQXXF8gWtWj2mJR5NakHo8foN8gg0PhmVzgAsLfms+MJBYg25rfzR4dl+ja3xFWDiBL0t4cm5ff1iDV4hGY4RwcoBrSQYNdmt1dQsKbW1NMIFefmRhYAdgd2aVG2KGeDVxKEBjL3uCQBdph1steoNIMHqETggIN4GAZgoHLHuALUaEf1dVUgUneX6C"))

def offer_header(frame):
    from labels import title_height
    w,h=frame.size
    if w<370 or h<250:return None
    bar=title_height(frame)
    for top in (bar,0) if bar else (0,):
        unit=min(h-top,.5625*w)
        middle=(h+top)/2
        area=(round(w/2-.155*unit),round(middle-.331*unit),
              round(w/2+.155*unit),round(middle-.276*unit))
        r,g,b=frame.crop(area).split()
        gray=ImageChops.darker(r,ImageChops.darker(g,b))
        lo,peak=gray.getextrema()
        if peak-lo<45:continue
        region=gray.point([255 if v>peak*.51 else 0 for v in range(256)]).getbbox()
        if not region:continue
        l,t,r,b=region
        if not .235*unit<r-l<.29*unit or not 6<(r-l)/(b-t)<12:continue
        text=gray.crop(region).resize((48,6),Image.Resampling.BILINEAR)
        if sum(a*b for a,b in zip(norm(text.tobytes()),_CHOOSE))>.84:
            return middle,unit
    return None

def anchored_boxes(frame,count):
    """The heading alone is insufficient. Verify artwork and both panels."""
    if count!=2:return []
    anchor=offer_header(frame)
    if not anchor:return []
    mid,u=anchor
    boxes=[(round(frame.width/2+(n*.202-.185)*u),
            round(frame.width/2+(n*.202+.185)*u),round(mid+.253*u)) for n in (-1,1)]
    return boxes if card_layout(frame,boxes,anchored=True) else []


def descriptor(mask):
    """Contrast-normalised title shape and aspect ratio."""
    peak=mask.getextrema()[1]
    if peak<28:return None
    active=mask.point([255 if v>peak*.27 else 0 for v in range(256)])
    box=active.getbbox()
    if not box:return None
    left,top,right,bottom=box
    if right-left<12 or bottom-top<5:return None
    area=mask.crop(box)
    vector=area.resize((56,12),Image.Resampling.BILINEAR).tobytes()
    return ((right-left)/(bottom-top),vector)


@lru_cache(maxsize=1)
def title_bank():
    data=json.loads((HERE/'titles.json').read_text(encoding='utf-8'))
    return [(n,ratio,norm(base64.b64decode(v))) for n,variants in data.items() for ratio,v in variants]


def score(mask):
    sig=descriptor(mask)
    if not sig:return None
    ratio,v=sig;vec=norm(v);scores={}
    for name,r,ref in title_bank():
        delta=abs(math.log(ratio/r))
        similarity=sum(a*b for a,b in zip(vec,ref))-.22*min(delta,1)
        scores[name]=max(scores.get(name,-1),similarity)
    scores=sorted(((v,k) for k,v in scores.items()),reverse=True)
    (hi,name),(second,_)=scores[:2]
    return (name,hi) if hi>=.78 and hi-second>=.065 else None


def read_words(image,psm):
    from text_reader import tsv
    result=tsv(image,psm)
    lines=defaultdict(list)
    for row in csv.DictReader(io.StringIO(result),delimiter='\t',quoting=csv.QUOTE_NONE):
        if row.get('level')=='5' and row.get('text','').strip():
            lines[tuple(row[k] for k in ('block_num','par_num','line_num'))].append(row)
    for line in lines.values():
        x=min(int(v['left']) for v in line)
        y=min(int(v['top']) for v in line)
        right=max(int(v['left'])+int(v['width']) for v in line)
        bottom=max(int(v['top'])+int(v['height']) for v in line)
        yield (' '.join(v['text'].strip() for v in line),min(float(v['conf']) for v in line),
               ((x+right)//2,(y+bottom)//2))


def white(rgb):
    r,g,b=rgb.split()
    return ImageChops.darker(r,ImageChops.darker(g,b)).point([max(0,min(255,(i-105)*2)) for i in range(256)])


def title(frame,box,*,normalise=False):
    l,r,b=box;w=r-l
    cy=b-.572*w
    top=round(cy-.082*w);bot=round(cy+.082*w)
    if top<0 or bot>frame.height:return None
    region=frame.crop((l,top,r,bot))
    if normalise:
        red,green,blue=region.split()
        peak=ImageChops.darker(red,ImageChops.darker(green,blue)).getextrema()[1]
        if peak<65:return None
        region=region.point([min(255,round(i*236/peak)) for i in range(256)]*3)
    bright=white(region)
    raw=bright.tobytes()
    fill=sum(raw)/(255*len(raw))
    ink=bright.point([255 if v>72 else 0 for v in range(256)]).getbbox()
    if fill<.012 or fill>.54 or not ink or ink[2]-ink[0]<w*.12:return None
    if abs((ink[0]+ink[2])*.5-w*.5)>.115*w:return None
    hit=score(bright.filter(ImageFilter.GaussianBlur(max(.5,w*.006))))
    if hit:return (hit[0],round(hit[1],3),'shape')
    text=bright.resize((520,round(bright.height*520/w)),Image.Resampling.BICUBIC)
    return identify_title(text.tobytes(),text.size)

@lru_cache(maxsize=96)
def identify_title(pixels,size):
    text=Image.frombytes('L',size,pixels)
    fallback=None
    for cutoff in (48,87):
        words=list(read_words(text.point([255 if v<cutoff else 0 for v in range(256)]),7))
        result=classify(words)
        if result and result[0]!=UNKNOWN:return result
        if result:fallback=result
    return fallback

def classify(words):
    if len(words)!=1:return None
    name,confidence,_=words[0]
    for known in NAMES:
        if code(name)==code(known) and confidence>=34:
            return (known,round(confidence/100,2),'text')
    # A new, readable English label is distinct from a frame with no legible title.
    if confidence>=74 and re.fullmatch(r"[A-Za-z][A-Za-z '’-]{2,36}",name) and code(name) not in ('buy','continue','cancel','purchase','retry','return','nextstage','fightboss'):
        return (UNKNOWN,round(confidence/100,2),'new')
    return None


def card_layout(frame,boxes,*,anchored=False):
    """Extra checks before treating an unreadable title as an unknown buff."""
    w,h=frame.size
    if not boxes or abs((boxes[0][0]+boxes[-1][1])/2-w/2)>.055*w:return False
    for i,(l,r,b) in enumerate(boxes):
        d=r-l
        if not .25*min(h,.5625*w)<d<.57*min(h,.5625*w):return False
        if not .38*d<b-h/2<1.02*d:return False
        if i and not 0<=l-boxes[i-1][1]<.35*d:return False
        # A plain pair of blue rectangles is not a card offer. Require
        # artwork above the text and a dark blue description panel below.
        art=frame.crop((l+round(.15*d),b-round(1.34*d),r-round(.15*d),b-round(.81*d)))
        if max(hi-lo for lo,hi in art.getextrema())<55:return False
        body=frame.crop((l+round(.1*d),b-round(.46*d),r-round(.1*d),b-round(.08*d)))
        if navymask(body).histogram()[255]<.45*body.width*body.height:
            if not anchored:return False
            # Brighter and darker displays can shift a blue outside the
            # normal range. Preserve the blue/green and blue/red contrasts.
            red,green,blue=body.split()
            contrast=ImageChops.darker(ImageChops.subtract(blue,green),ImageChops.subtract(blue,red))
            if sum(contrast.histogram()[12:])<.57*body.width*body.height:return False
    return True


def inspect_cards(frame,count,order,boxes=None,*,recover=False):
    if boxes is None:boxes=bounds(frame,count)
    if len(boxes)!=count or count not in (2,3):return None
    anchored=bool(offer_header(frame)) if count==2 else False
    recover=recover and card_layout(frame,boxes,anchored=anchored)
    cards=[]
    for box in boxes:
        read=title(frame,box)
        if anchored and (not read or read[0]==UNKNOWN):
            alternate=title(frame,box,normalise=True)
            if alternate and alternate[0]!=UNKNOWN:read=alternate
        l,r,b=box
        if recover and (not read or read[0]==UNKNOWN):
            # Hover and scaling can shift the baseline of a single title.
            for delta in (-.06,.06,-.115,.115):
                alternate=title(frame,(l,r,b+round(delta*(r-l))))
                if alternate and alternate[0]!=UNKNOWN:
                    read=alternate
                    break
            if not read:read=(UNKNOWN,0,'untitled')
        if read is None:
            diag.image_event(frame,'cards.unreadable',box=box,header=anchored,recovery=recover)
            return None
        name,confidence,how=read
        cards.append(dict(name=name,confidence=confidence,via=how,x=(l+r)//2,
                          y=min(frame.height//2,b-round((r-l)*.17)),width=r-l))
    result=dict(cards=cards,chosen=best([c['name'] for c in cards],order))
    if recover and any(c['name']==UNKNOWN for c in cards):result['partial']=True
    diag.image_event(frame,'cards.read',header=anchored,recovery=recover,**result)
    return result


def inspect_png(path,count,order):
    if path.stat().st_size>10000000:raise ValueError('PNG is too large')
    with Image.open(path,formats=('PNG',)) as image:
        if image.width*image.height>12500000:raise ValueError('Too many pixels')
        frame=image.convert('RGB')
    return inspect_cards(frame,count,order)


def transition(frame,expected=None):
    target=_transition(frame,expected)
    diag.image_event(frame,'cards.advance',expected=expected,target=target)
    return target

def _transition(frame,expected=None):
    """Only an unambiguous English advance label in the upper centre qualifies."""
    from labels import advance_button
    found=advance_button(frame,expected)
    if found:return found
    w,h=frame.size
    # Candidate centres must fall in the middle 36% of the window. Keep
    # enough margin for the whole title and cap fallback OCR on large displays.
    area=(round(.24*w),round(.045*h),round(.76*w),round(.345*h))
    region=frame.crop(area)
    ratio=min(3.,900/region.width)
    enlarged=region.resize((round(region.width*ratio),round(region.height*ratio)),Image.Resampling.BICUBIC)
    permitted={'nextstage':'Next Stage','fightboss':'Fight Boss'}
    candidates=[]
    for layer in (white(enlarged).point([0 if x>85 else 255 for x in range(256)]),enlarged):
        for text,confidence,(x,y) in read_words(layer,11):
            label=permitted.get(code(text))
            if not label or confidence<57 or (expected and label!=expected):continue
            px,py=round(area[0]+x/ratio),round(area[1]+y/ratio)
            if .32*w<=px<=.68*w:candidates.append((label,px,py))
        if candidates:break
    return candidates[0] if len(candidates)==1 else None
