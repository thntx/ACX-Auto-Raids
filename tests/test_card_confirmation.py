"""Card confirmation across hover, late title recognition and ignored clicks."""
import sys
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
