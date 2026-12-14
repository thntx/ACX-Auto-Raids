"""Simulate the end-of-raid transition without opening a desktop or game."""
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import recovery
from recovery import RaidRecovery, Stop


class Retry(unittest.TestCase):
    def simulate(self, reason='timeout', *, direct=False, pending=False, missed=False, stuck=False,
                 before=14,after=14,blocked=None):
        now=0.
        state='confirm' if pending else reason
        clicks=[]
        loaded=[]
        def wait(seconds):
            nonlocal now
            now+=seconds
            self.assertLess(now,85)
        def frame():
            loaded.append(state)
            return SimpleNamespace(kind=state,size=(1280,720))
        def click(rect,size,pt,verify):
            nonlocal state
            self.assertTrue(verify(frame()))
            self.assertFalse(verify(SimpleNamespace(kind='unknown')))
            clicks.append((state,pt))
            if len(clicks)<=missed:return True
            if state==reason and not direct:state='confirm'
            else:state='unknown' if stuck else 'first'
            return True
        stop=threading.Event()
        stop.wait=wait
        player=SimpleNamespace(loop=True,stop=stop,delay=0,paused=threading.Event(),rect=None,
            show=lambda *_:None,checkpoint=lambda:None,screen=SimpleNamespace(
                frame=lambda _:frame(),click=click))
        raid=RaidRecovery(player,False)
        def retry(im,expected):
            return ('Retry',700,590) if im.kind==expected else None
        def confirm(im):
            return ('Confirm',690,435) if im.kind=='confirm' else None
        def hud(im):return (1,3,7) if im.kind=='first' else None
        def tiers(im):
            value=after if im.kind=='first' else before
            return {value} if value is not None else set()
        with patch.multiple(recovery, time=SimpleNamespace(monotonic=lambda:now),
                            raid_tiers=tiers,read_hud=hud, retry_button=retry, confirm_retry=confirm,
                            timeout_choice=lambda im:retry(im,'timeout')):
            if reason=='timeout' and missed>=3:
                with self.assertRaisesRegex(Stop,'3 attempts'):raid.restart(reason)
                self.assertEqual(clicks,[('timeout',(x,590)) for x in (700,687,713)])
                self.assertFalse(raid.busy)
                self.assertEqual(raid.victories.status()[0],0)
                return
            if blocked:
                with self.assertRaisesRegex(Stop,blocked):raid.restart(reason)
                self.assertEqual(len(clicks),1 if direct else 2)
                self.assertEqual(raid.victories.pending,reason=='completed')
                self.assertFalse(raid.busy)
                return
            if stuck:
                with self.assertRaises(Stop):raid.restart(reason)
            elif pending:raid.resume_confirmation()
            else:raid.restart(reason)
        points=(700,687,713) if reason=='timeout' else (700,700)
        expected=[] if pending else [(reason,(x,590)) for x in points[:1+int(missed)]]
        if not direct:expected.append(('confirm',(690,435)))
        self.assertEqual(clicks,expected)
        if not stuck:self.assertEqual(loaded[-2:],['first','first'])
        self.assertEqual(raid.victories.status()[0],int(reason=='completed' and not pending))
        self.assertFalse(raid.busy)

    def test_direct_or_confirmed(self):
        for reason in ('timeout','completed'):
            for direct in (True,False):
                for missed in (True,False):
                    with self.subTest(reason=reason,direct=direct,missed=missed):
                        self.simulate(reason,direct=direct,missed=missed)

    def test_direct_load_must_prove_the_tier(self):
        for before,after in [(None,None),(None,14),(14,None)]:
            self.simulate('completed',direct=True,before=before,after=after,blocked='not confirmed')
        self.simulate('completed',direct=True,before=14,after=14)
        self.simulate('completed',direct=False,before=None,after=None)

    def test_conflicting_tier_even_after_confirmation_stops_before_new_raid(self):
        for direct in (True,False):
            self.simulate('completed',direct=direct,before=14,after=15,blocked='tier changed')

    def test_only_explicit_tier_numbers(self):
        import labels
        from PIL import Image
        im=Image.new('RGB',(800,600),'white')
        def read(*labels_seen):
            lines=[(title,confidence,(42,55)) for title,confidence in labels_seen]
            with patch('buffs.read_words',return_value=lines):
                return labels.raid_tiers(im)
        self.assertEqual(read(('Curse City (Tier 15)',95)),{15})
        with patch('buffs.read_words',side_effect=[[('Tier 15',93,(40,50))],[('Tier 45',79,(40,50))]]):
            self.assertEqual(labels.raid_tiers(im),set())
        with patch('buffs.read_words',side_effect=[[('Tier 15',93,(40,50))],[('Tier 45',91,(40,50))]]):
            self.assertEqual(labels.raid_tiers(im),{15,45})
        self.assertEqual(read(('Tier: 14',90),('Holiday (Tier 15)',85)),{14,15})
        self.assertEqual(read(('Next Tier 15',91),('Tier 14',52),('1/9',99),('Level 14',97),
                              ('Tier 9/15',99),('WINS LEFT 15',95)),set())

    def test_pending_confirmation(self):
        self.simulate(pending=True)

    def test_timeout_clicks_are_bounded_and_use_different_points(self):
        self.simulate(missed=2)
        self.simulate(missed=2,direct=True)
        self.simulate(missed=3)

    def test_unknown_does_not_click(self):
        self.simulate(stuck=True,direct=True)

    def test_stage_advance_uses_distinct_points_and_waits_for_new_room(self):
        from PIL import Image,ImageDraw
        from labels import advance_button
        for boss,title in [(False,'nextstage'),(True,'fightboss')]:
            now=0.
            frame=Image.new('RGB',(1920,1009),'black')
            ImageDraw.Draw(frame).rectangle((833,262,1086,307),fill='#10dd10')
            current=(3,3,0)
            clicks=[]
            stop=threading.Event()
            def wait(t):
                nonlocal now
                now+=t
                self.assertLess(now,12)
            stop.wait=wait
            def click(rect,size,pt,verify):
                nonlocal current
                self.assertTrue(verify(frame))
                self.assertFalse(verify(Image.new('RGB',frame.size)))
                clicks.append(pt)
                if len(clicks)==3:current=(1,1,1) if boss else (1,3,7)
                return True
            player=SimpleNamespace(screen=SimpleNamespace(frame=lambda _:frame,click=click),
               rect=None,delay=0,stop=stop,paused=threading.Event(),checkpoint=lambda:None,show=lambda *_:None)
            with patch('labels.matches',return_value=title),patch.multiple(recovery,
                 time=SimpleNamespace(monotonic=lambda:now),read_hud=lambda _:current):
                first=advance_button(frame)
                self.assertEqual(first[1:],(960,285))
                clicks.append(first[1:])
                RaidRecovery(player,False).wait_start(boss=boss)
            self.assertEqual(len(set(clicks)),3)
            self.assertTrue(all(900<x<1000 and y==285 for x,y in clicks))
