"""Card confirmation across hover, late title recognition and ignored clicks."""
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import card_session as cards
from buffs import UNKNOWN,NAMES


def offer(third,chosen=0,shift=0):
    row=[dict(name=name,x=250+200*i+shift,y=310,width=180)
         for i,name in enumerate(('Giant Slayer','Triage',third))]
    return dict(cards=row,chosen=chosen,partial=third==UNKNOWN)


class CardConfirmation(unittest.TestCase):
    def simulate(self,preferred):
        session=cards.CardSession('test','holiday',NAMES,lambda **kw:None)
        session.raid=True
        session.loop=True
        session.show=lambda *a,**kw:None
        now=0
        clicks=[]
        def wait(t):
            nonlocal now
            now+=t
            self.assertLess(now,12)
        session.stop.wait=wait
        frame=SimpleNamespace(size=(900,620),width=900,height=620)
        def click(rect,size,pt,verify):
            self.assertTrue(verify(frame))
            clicks.append(pt)
            return True
        screen=SimpleNamespace(frame=lambda rect:frame,click=click)
        def read(*args,**kw):
            return offer('Overtime',preferred,1) if clicks else offer(UNKNOWN)
        def boxes(*args):
            return [] if len(clicks)>=2 else [(160+200*i,340+200*i,470) for i in range(3)]
        with patch.multiple(cards,bounds=boxes,inspect_cards=read,time=SimpleNamespace(monotonic=lambda:now)):
            session.monitor(screen,None,during=lambda:True,advance=False)
        return clicks

    def test_partial_becomes_readable_and_retries_centre(self):
        self.assertEqual(self.simulate(0),[(250,310),(251,310)])

    def test_newly_readable_best_choice_is_reverified(self):
        self.assertEqual(self.simulate(2),[(250,310),(651,310)])

    def test_never_retry_changed_known_titles_or_moved_row(self):
        self.assertFalse(cards.refined_offer(offer('Overtime'),offer('Quickcast')))
        self.assertFalse(cards.refined_offer(offer('Overtime'),offer(UNKNOWN)))
        self.assertFalse(cards.refined_offer(offer(UNKNOWN),offer('Overtime',shift=80)))

    def test_hover_can_reveal_title_but_cannot_change_winner_under_pointer(self):
        session=cards.CardSession('test','holiday',NAMES,lambda **kw:None)
        frame=SimpleNamespace(size=(900,620))
        screen=SimpleNamespace(click=lambda r,size,p,verify:verify(frame))
        for preferred in (0,2):
            with patch.object(cards,'inspect_cards',return_value=offer('Overtime',preferred)), \
                 patch.object(cards,'bounds',return_value=[(160,340,470)]*3):
                result=session.press_card(screen,None,frame,offer(UNKNOWN),(250,310),lambda:True)
                self.assertEqual(result,preferred==0)

    def test_five_missed_clicks_use_distinct_interior_points_and_stop(self):
        session=cards.CardSession('test','holiday',NAMES,lambda **kw:None)
        session.raid=True
        session.loop=True
        session.show=lambda *a,**kw:None
        now=0.
        clicks=[]
        def wait(t):
            nonlocal now
            now+=t
            self.assertLess(now,25)
        session.stop.wait=wait
        frame=SimpleNamespace(size=(1633,1105),width=1633,height=1105)
        names=('Brace','Triage','Second Wind')
        chosen=dict(cards=[dict(x=x,y=552,width=320,name=n) for x,n in zip((445,816,1187),names)],chosen=2)
        boxes=[(c['x']-160,c['x']+160,785) for c in chosen['cards']]
        def click(rect,size,pt,verify,attempt):
            self.assertTrue(verify(frame))
            self.assertEqual(attempt,len(clicks))
            clicks.append(pt)
            return True
        screen=SimpleNamespace(frame=lambda rect:frame,click_card=click)
        with patch.multiple(cards,bounds=lambda *_:boxes,inspect_cards=lambda *a,**k:chosen,
                            time=SimpleNamespace(monotonic=lambda:now)):
            session.monitor(screen,None,during=lambda:now<19,advance=False)
        self.assertEqual(clicks[0],(1187,552))
        self.assertEqual(len(clicks),5)
        self.assertEqual(len(set(clicks)),5)
        self.assertTrue(all(1027<x<1347 and 439<y<760 for x,y in clicks))

    def test_retry_rechecks_changed_geometry_and_pauses(self):
        session=cards.CardSession('test','holiday',NAMES,lambda **kw:None)
        session.paused=threading.Event()
        result=offer('Overtime')
        frame=SimpleNamespace(size=(900,620))
        screen=SimpleNamespace(click=lambda r,size,p,verify:verify(frame))
        for moved in [True,False]:
            boxes=[(500,680,470) if moved else (160,340,470)]*3
            if not moved:session.paused.set()
            with patch.object(cards,'inspect_cards',return_value=result),patch.object(cards,'bounds',return_value=boxes):
                self.assertFalse(session.press_card(screen,None,frame,result,(250,280),lambda:True,1))
