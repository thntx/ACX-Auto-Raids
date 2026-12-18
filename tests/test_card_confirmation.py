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
        def click(rect,size,pt,allowed):
            self.assertTrue(allowed())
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

    def test_click_uses_the_ranked_offer_without_reading_hovered_text(self):
        session=cards.CardSession('test','holiday',NAMES,lambda **kw:None)
        frame=SimpleNamespace(size=(900,620))
        screen=SimpleNamespace(click=lambda r,size,p,allowed:allowed())
        with patch.object(cards,'inspect_cards',side_effect=AssertionError('unexpected OCR')):
            self.assertTrue(session.press_card(screen,None,frame,offer(UNKNOWN),(250,310)))

    def test_offer_recovers_after_five_missed_clicks_without_manual_selection(self):
        session=cards.CardSession('test','holiday',NAMES,lambda **kw:None)
        session.raid=True
        session.loop=True
        messages=[]
        session.show=lambda text,**kw:messages.append(text)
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
        def click(rect,size,pt,allowed,attempt):
            self.assertTrue(allowed())
            self.assertEqual(attempt,len(clicks))
            clicks.append(pt)
            return True
        screen=SimpleNamespace(frame=lambda rect:frame,click_card=click)
        with patch.multiple(cards,bounds=lambda *_:boxes if len(clicks)<7 else [],inspect_cards=lambda *a,**k:chosen,
                            time=SimpleNamespace(monotonic=lambda:now)):
            session.monitor(screen,None,during=lambda:True,advance=False)
        self.assertEqual(clicks[0],(1187,552))
        self.assertEqual(len(clicks),7)
        self.assertFalse(any('Choose a card' in m for m in messages))
        self.assertEqual(len(set(clicks)),5)
        self.assertTrue(all(1027<x<1347 and 439<y<760 for x,y in clicks))

    def test_a_pause_still_cancels_a_card_press(self):
        session=cards.CardSession('test','holiday',NAMES,lambda **kw:None)
        session.paused=threading.Event()
        session.paused.set()
        frame=SimpleNamespace(size=(900,620))
        screen=SimpleNamespace(click=lambda r,size,p,allowed:allowed())
        self.assertFalse(session.press_card(screen,None,frame,offer('Overtime'),(250,280),1))

    def test_holiday_animated_edges_do_not_block_overload(self):
        def row(left,confidence):
            return dict(chosen=1,cards=[
                dict(name='Brace',x=518,y=524,width=376,confidence=.97),
                dict(name='Overload',x=926,y=524,width=377,confidence=.956),
                dict(name='Second Wind',x=(left+1523)//2,y=524,width=1523-left,confidence=confidence)])
        first,second=row(1126,.9),row(1147,.969)
        self.assertTrue(cards.same_row(first,second))
        self.assertFalse(cards.same_row(first,dict(second,chosen=2)))
        self.assertFalse(cards.same_row(offer('Overtime'),offer('Overtime',shift=80)))
        for confidence,reads in ((.9,1),(.72,2)):
            with self.subTest(confidence=confidence):
                session=cards.CardSession('test','holiday',NAMES,lambda **kw:None)
                session.raid=True
                session.show=lambda *a,**kw:None
                session.stop.wait=lambda _:False
                frame=SimpleNamespace(size=(1853,1048))
                clicks=[]
                def click(rect,size,pt,allowed):
                    self.assertTrue(allowed())
                    clicks.append(pt)
                    return True
                screen=SimpleNamespace(frame=lambda _:frame,click=click)
                boxes=iter([True]*reads+[False,False])
                results=iter([row(1126,confidence),row(1147,confidence)])
                with patch.multiple(cards,bounds=lambda *_:next(boxes),
                                    inspect_cards=lambda *a,**kw:next(results)):
                    session.monitor(screen,None,during=lambda:True,advance=False)
                self.assertEqual(clicks,[(926,524)])

    def test_unknown_or_partial_offer_needs_confirmation(self):
        row=offer(UNKNOWN)
        for card in row['cards']:card['confidence']=.99
        self.assertFalse(cards.clear_offer(row))
        row['partial']=False
        self.assertFalse(cards.clear_offer(row))
