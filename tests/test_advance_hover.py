"""Simulate pointer motion, real button recognition and the press guard offline."""
from pathlib import Path
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image,ImageDraw,ImageFilter

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import card_session as cards
import labels
import recovery
from buffs import NAMES


def scene(button='Fight Boss',size=(1853,1048),grow=1,blur=0,cover=False):
    w,h=size
    im=Image.new('RGB',size,(24,18,44))
    a=round(w*.087*grow)
    b=round(a*.176)
    x,y=w//2,round(h*.308)
    ImageDraw.Draw(im).rounded_rectangle((x-a,y-b,x+a,y+b),b//3,'#16d626')
    if not button:return im
    ratio,n=labels.bank()[button.lower().replace(' ','')]
    mask=Image.frombytes('L',(60,14),bytes(255*int(v) for v in f'{n:0840b}'))
    ht=round(b*.99)
    mask=mask.resize((round(ht*ratio),ht),Image.Resampling.BICUBIC)
    if blur:mask=mask.filter(ImageFilter.GaussianBlur(blur))
    left,top=x-round(.19*a)-mask.width//2,y-mask.height//2
    im.paste('white',(left,top,left+mask.width,top+mask.height),mask)
    if cover:ImageDraw.Draw(im).rectangle((x-a//4,y-b+4,x+a//4,y+b-4),'#201336')
    return im


class Pointer(cards.Desktop):
    """No connection to a compositor. Only the middle of the label is obscured."""
    def __init__(self,clock,stop,title):
        self.clock=clock
        self.stop=stop
        self.cancelled=False
        self.session='/test'
        self.origin=(0,0)
        self.node=0
        self.position=(0,0)
        self.moves=[]
        self.buttons=[]
        self.clear=scene(title)
        self.hover=scene(title,grow=1.04,cover=True)
        self.rect=['game',0,0,*self.clear.size]

    def active(self):return self.rect
    def track(self,method):return self.position

    def call(self,api,method,params):
        if method=='NotifyPointerMotionAbsolute':
            self.position=tuple(params[-2:])
            self.moves.append((self.clock.monotonic(),self.position))
        elif method=='NotifyPointerButton':
            self.buttons.append((params[-1],self.position))
        else:raise AssertionError(method)

    def frame(self,rect):
        x,y=self.position
        return self.hover if abs(x-926)<58 and abs(y-323)<35 else self.clear


class AdvanceHover(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.clock=SimpleNamespace(monotonic=lambda:self.now)
        self.p=cards.CardSession('test','holiday',NAMES,lambda **kw:None)
        self.p.delay=0
        self.p.loop=True
        self.p.show=lambda *a,**kw:None
        self.p.checkpoint=lambda:None
        self.p.paused=threading.Event()
        self.p.stop.wait=self.wait
        self.p.raid=recovery.RaidRecovery(self.p,False)
        for context in [patch('card_session.time',self.clock),patch('recovery.time',self.clock),
                        patch('card_session.V',lambda sig,values:values),
                        patch('buffs.read_words',return_value=[])]:
            context.start()
            self.addCleanup(context.stop)

    def wait(self,seconds):
        self.now+=seconds
        self.assertLess(self.now,47)
        return self.p.stop.is_set()

    def desktop(self,title='Fight Boss'):
        screen=Pointer(self.clock,self.p.stop,title)
        self.p.screen=screen
        self.p.rect=screen.rect
        return screen

    def test_green_scenery_behind_marine_does_not_hide_the_button(self):
        for size in [(1853,1048),(960,543),(800,637)]:
            for title in ('Next Stage','Fight Boss',None):
                im=scene(title,size)
                # Foliage and the green roof bridge the scan band vertically.
                # Detect the bright button itself and require its own wording.
                im.paste((72,166,63),mask=im.getchannel('G').point(lambda g:255 if g==18 else 0))
                self.assertEqual(labels.bars(im,'green',(.22,.065,.78,.39),.063,.36),[])
                hit=labels.advance_button(im)
                if title is None:
                    self.assertIsNone(hit)
                    continue
                self.assertEqual(hit[0],title)
                self.assertAlmostEqual(hit[1],size[0]/2,delta=2)
                self.assertAlmostEqual(hit[2],size[1]*.308,delta=2)
                self.assertIsNone(labels.advance_button(im,'Fight Boss' if title=='Next Stage' else 'Next Stage'))

    def test_blurred_and_enlarged_labels_must_still_match(self):
        for size in [(1853,1048),(927,1048),(800,637),(480,380)]:
            for title,other in [('Fight Boss','Next Stage'),('Next Stage','Fight Boss')]:
                im=scene(title,size,grow=1.24,blur=size[0]*.001)
                self.assertEqual(labels.advance_button(im,title)[0],title)
                self.assertIsNone(labels.advance_button(im,other))
                self.assertIsNone(labels.advance_button(scene(None,size),title))

    def test_low_contrast_hover_across_the_whole_button(self):
        for size in [(1853,1048),(927,1048),(800,637),(480,380)]:
            for title in ('Fight Boss','Next Stage'):
                im=scene(title,size,grow=1.09,blur=size[0]*.001)
                r,g,_=im.split()
                faded=r.point(lambda x:round(122+x*26/255))
                im.paste(Image.merge('RGB',(faded,g,faded)),(0,0),g.point(lambda x:255 if x>100 else 0))
                self.assertEqual(labels.advance_button(im)[0],title)

    def test_first_detection_presses_even_when_the_entire_label_would_disappear(self):
        for title in ('Fight Boss','Next Stage'):
            d=self.desktop(title)
            frames=[]
            def once(rect):
                frames.append(self.now)
                self.assertFalse(d.moves,'unexpected capture after moving')
                return d.clear
            d.frame=once
            with patch.object(cards,'bounds',return_value=[]):
                self.p.monitor(d,d.rect,during=lambda:True,expected=title)
            self.assertEqual(len(frames),1)
            self.assertEqual(len(d.moves),1)
            self.assertEqual(d.buttons,[(1,(926,323)),(0,(926,323))])

    def test_leave_hover_never_follows_a_manually_moved_pointer(self):
        d=self.desktop()
        d.advance_hover=(tuple(d.rect),d.clear.size,(926,323))
        d.position=(800,430)
        d.leave_advance(d.rect)
        self.assertFalse(d.moves)
        self.assertFalse(d.buttons)

    def test_after_card_closes_moves_once_and_presses_once(self):
        d=self.desktop()
        offer=True
        row=dict(chosen=0,cards=[dict(name='Second Wind',x=460,y=420,width=340)])
        def choose(*args):
            nonlocal offer
            offer=False
            return True
        self.p.press_card=choose
        with patch.object(cards,'bounds',lambda *a:([(1,2,3)]*3 if offer else [])), \
             patch.object(cards,'inspect_cards',return_value=row):
            self.p.monitor(d,d.rect,during=lambda:True,expected='Fight Boss')
        self.assertEqual(len(d.moves),1)
        self.assertEqual(d.buttons,[(1,(926,323)),(0,(926,323))])

    def test_recover_on_resume_and_also_after_sent_but_ignored_press(self):
        d=self.desktop('Next Stage')
        with patch.object(cards,'bounds',return_value=[]):
            self.p.monitor(d,d.rect,during=lambda:True,expected='Next Stage')
        self.assertEqual(len(d.buttons),2)
        first_sent=self.now
        # The HUD is temporarily hidden. Only a verified button may be retried.
        def hud(im):return (1,3,7) if len(d.buttons)>=4 else None
        with patch.object(recovery,'read_hud',hud):
            self.p.raid.wait_start()
        self.assertEqual(len(d.buttons),4)
        self.assertGreaterEqual(d.moves[-1][0]-first_sent,2.5)

    def test_f9_rescan_can_recover_when_the_word_disappears_on_hover(self):
        d=self.desktop()
        self.p.raid.find(lambda im:labels.advance_button(im,'Fight Boss'),'advance',press=True)
        self.assertEqual(len(d.buttons),2)
        self.assertEqual(len(d.moves),1)

    def test_a_different_initial_target_does_not_get_a_click(self):
        d=self.desktop('Next Stage')
        with self.assertRaises(cards.Stop):
            self.p.raid.find(lambda im:labels.advance_button(im,'Fight Boss'),'advance',1,True)
        self.assertFalse(d.moves)
        self.assertFalse(d.buttons)

    def test_pause_between_motion_and_down_prevents_a_click(self):
        d=self.desktop()
        def paused(seconds):
            self.wait(seconds)
            if d.moves:self.p.paused.set()
        self.p.stop.wait=paused
        self.assertFalse(d.click(d.rect,d.clear.size,(926,323),cards.click_allowed(self.p)))
        self.assertFalse(d.buttons)

    def test_ignored_clicks_do_not_prompt_for_a_manual_press(self):
        d=self.desktop()
        messages=[]
        self.p.show=messages.append
        def hud(im):return (1,1,1) if len(d.buttons)>=8 else (9,9,0)
        with patch.object(cards,'bounds',return_value=[]),patch.object(recovery,'read_hud',hud):
            self.p.monitor(d,d.rect,during=lambda:True,expected='Fight Boss')
            self.p.raid.wait_start(boss=True,holiday=True)
        self.assertEqual(len(d.buttons),8)
        self.assertFalse(any('Press ' in m for m in messages))

    def test_unchanged_control_is_retried_only_if_still_available(self):
        d=self.desktop()
        for change in ('unchanged','changed','pause','verify'):
            self.now=0
            attempts=[]
            def current(im):
                return ('Equip',50,40) if change!='changed' or self.now<1 else None
            def click(rect,size,pt,allowed):
                if change=='verify':self.p.paused.set()
                if not allowed():return False
                attempts.append(self.now)
                return True
            self.p.paused.clear()
            self.p.checkpoint=lambda:setattr(self.p,'delay',2) if change=='pause' else None
            d.click=click
            self.p.raid.repeat_unchanged(current,('Equip',50,40),'team',d.clear.size)
            self.assertEqual(len(attempts),int(change=='unchanged'))
            if attempts:self.assertGreaterEqual(attempts[0],2.5)
