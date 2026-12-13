"""Find the English inventory and read visible Raid Key labels, with no input."""
import re
from functools import lru_cache
from PIL import Image, ImageChops, ImageOps
from buffs import code, norm, read_words
from labels import matches

def _search_edges(frame):
    # The long cyan bottom edge of Search Items is directly below the title.
    w,h=frame.size
    r,g,b=frame.crop((0,0,w,round(.78*h))).split()
    def above(ch,v):return ch.point([255 if n>=v else 0 for n in range(256)])
    mask=ImageChops.darker(above(ImageChops.subtract(b,r),46),above(b,66))
    mask=ImageChops.darker(mask,above(ImageChops.subtract(b,g),10))
    low=max(72,int(min(w,h)*.15))
    run=re.compile(b'\xff{%d,}'%low)
    # Bridge a one-pixel interruption caused by antialiasing.
    shifted=ImageChops.offset(mask,1,0)
    mask=ImageChops.lighter(mask,ImageChops.darker(shifted,ImageChops.offset(mask,-1,0)))
    rows=mask.tobytes()
    for y in range(mask.height-1,0,-1):
        for m in run.finditer(rows,y*w,(y+1)*w):
            x=m.start()-y*w
            d=m.end()-m.start()
            if y<.25*d or y+.17*d>h:continue
            # A dark, empty right side of the search input distinguishes it
            # from a blue item, the HUD and the decoration in the title.
            if any(sum(frame.getpixel((round(x+a*d),round(y-.04*d))))>150
                   for a in (.46,.58,.67,.76,.87)):continue
            yield x,y,d

# Contrast-normalised signatures supplement OCR when glyphs are a few pixels high.
_HEADER=norm(bytes.fromhex("962b14161613131e181b15181a1b18141915436d161917181e19161921211b1c9a4c6469432659163556386e5e2562655a247f9a522e695d25636a53552b2366986797708e3b89487d788d849a5c966d8e476b9045826f8376946d3b65716285986a8121882b4c998a32918786488b287a50458931855f79818d2e112184994c7a506618722313663e0d45837b34711d603f227642397d72366e291a0f6781201713151016161814161b12181911171416171718181319171016171e18864c14"))
_ITEM=norm(bytes.fromhex("555449404f6a63673d3f392d1c3b5853734f634f444d4c57542a21175d658147446f6c41335e773632285d67826a575d5441447a74383a33674a6c575859443f42614e3a3d366c60443a222d282327363e473d366c6e4e37442b0c35402b4a463c336c6f4e2d4447193f33284b44393169695e4437441d3a51504244362d665d5f664f311b2f517b5336342c5756615c5b5248503b5d837431264e565551534e4f4f3d5769712d22"))

def _similar(image,size,reference):
    vector=norm(image.resize(size,Image.Resampling.BILINEAR).tobytes())
    return sum(a*b for a,b in zip(reference,vector))

def panel(frame):
    for x,y,d in _search_edges(frame):
        box=tuple(round(n) for n in (x+.087*d,y-.237*d,x+.374*d,y-.16*d))
        r,g,b=frame.crop(box).split()
        gray=ImageChops.darker(r,ImageChops.darker(g,b))
        for level in (115,95,145):
            area=gray.point([255 if v>level else 0 for v in range(256)]).getbbox()
            if not area:continue
            text=gray.crop(area)
            if 3.3<text.width/text.height<6.7 and _similar(text,(32,6),_HEADER)>.70:
                return x,y,d
        if matches(frame,box,{'inventory'},levels=(115,95,145),confidence=64):
            return x,y,d
    return None

@lru_cache(maxsize=256)
def _text(size,data):
    im=Image.frombytes('RGB',size,data)
    r,g,b=im.split()
    gray=ImageChops.darker(r,ImageChops.darker(g,b))
    for level in (116,93,145):
        mask=gray.point([255 if n>=level else 0 for n in range(256)])
        box=mask.getbbox()
        if not box:continue
        w,h=box[2]-box[0],box[3]-box[1]
        if not 3.1<=w/h<=5.2 or w<16 or h<4:continue
        ink=mask.crop(box).resize((320,round(320*h/w)),Image.Resampling.BICUBIC)
        for text,confidence,_ in read_words(ImageOps.expand(ImageOps.invert(ink),16,fill=255),7):
            if code(text)=='raidkey' and confidence>=60:return True
    return False

def read_inventory(frame):
    """None means no readable panel. False means no verified key in the grid."""
    layout=panel(frame)
    if not layout:return None
    x,y,d=layout
    for row in range(6):
        cy=y+(.225+.247*row)*d
        if cy+.018*d>=frame.height:break
        for col in range(4):
            left=x+(.027+.247*col)*d
            def tile(a,t,b,z):
                return frame.crop((round(left+a*d),round(cy+t*d),round(left+b*d),round(cy+z*d)))
            label=tile(-.004,-.019,.18,.021)
            if _tiny_key(label,tile(.01,-.147,.168,-.021)):return True
            if _text(label.size,label.tobytes()):return True
    return False


# Normalised letter shapes from the small English "Raid Key" caption.
_KEY=norm(bytes.fromhex("75814c1f2017383f13167123245231591216181720188c5d84273e4b452f1d4d81212c7f7f51294f28321c35967d84537b908f5e6e798a232d9e812884966c685b789875805a7d888a666f6380212c83765f8b6e3c3694635f1f542f66745c42326758171f40234d496e3c18762c0f11141a1617161b1d120f10100f0f0c1112112e610e"))

_SMALL_KEYS=[norm(bytes.fromhex(value)) for value in (
    "8a7e6b7785756282444f77775b907d746674816f5d7c41496a6d5d89635f5d6f796452713b3d515a607a5655586c755e4c6b383744506172",
    "745521282f17532b4b51321a1b1a7d694a6154476e2d64664e5344427d7166866c657a2d696d686e5265736a6d8c7066732c596377633f78",
    "717b302e331a503d4e6d3c2b1d1e737e4f6766466f3f5a754b68484a757f658a85627d405b766381536f767d6a8c8765773f52707c6c3b82",
)]

def _tiny_key(label,icon):
    # At phone-sized UI scales individual letters may be only 4 px high.
    # Require the caption shape AND the distinctive colours of this one item.
    colours=icon.resize((24,20),Image.Resampling.BILINEAR)
    gold=purple=0
    for r,g,b in zip(*[iter(colours.tobytes())]*3):
        gold+=r>110 and g>72 and r>1.5*b and g>1.4*b
        purple+=b>66 and b>r*1.25 and b>g*1.6
    if gold<5 or purple<45 or _similar(icon.convert("L"),(14,12),_ITEM)<.72:return False
    r,g,b=label.split()
    gray=ImageChops.darker(r,ImageChops.darker(g,b))
    for threshold in range(65,151,5):
        box=gray.point([255 if v>threshold else 0 for v in range(256)]).getbbox()
        if not box:continue
        w,h=box[2]-box[0],box[3]-box[1]
        if h<3 or not 2.8<w/h<6 or not .48<w/gray.width<.72:continue
        text=gray.crop(box)
        if _similar(text,(22,6),_KEY)>.65:return True
        if h<=6 and any(_similar(text,(14,4),ref)>.78 for ref in _SMALL_KEYS):return True
    return False
