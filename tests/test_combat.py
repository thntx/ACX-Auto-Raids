"""Combat wait behaviour with a synthetic clock. No desktop or game needed."""
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import playback


class CombatTests(unittest.TestCase):
    def setUp(self):
        self.now=0
        self.actions=[]
        self.p=p=SimpleNamespace(last_movement=17,held=[],delay=0,raid=None,
            screen=SimpleNamespace(check_focus=lambda rect:None),rect=None,
            stop=threading.Event(),paused=threading.Event(),skip_zone=threading.Event())
        p.stop.wait=self.advance
        p.button=self.press
        clock=patch.object(playback,'time',SimpleNamespace(monotonic=lambda:self.now))
        clock.start()
        self.addCleanup(clock.stop)
        self.gate=playback.CombatWait(p)

    def advance(self,seconds):
        self.now+=seconds

    def press(self,key,down):
        if down:
            self.p.held.append(key)
            self.begin=self.now
        else:
            self.p.held.remove(key)
            self.actions.append((key,round(self.now-self.begin,3)))

    def feed(self,n=10,hud=(4,9,5),limit=2):
        for _ in range(n):
            self.gate.observe(hud,limit)
            self.advance(1)

    def test_uninterrupted_wait_then_change(self):
        self.feed()
        self.assertEqual(self.actions,[])
        self.feed(31)
        self.assertEqual(self.actions,[(17,.5),(31,1),(17,1.5),(31,2)])
        self.feed(11,(4,9,4))
        self.assertEqual(self.actions[-1],(17,.5))
        self.feed(30,(4,9,2))
        self.assertEqual(len(self.actions),5)

    def test_use_last_recorded_direction_not_jump_or_recovery(self):
        for key in (17,32,57,18):
            for op in ('KP','KR'):playback.Playback.event(self.p,[0,op,key])
        self.actions.clear()
        self.gate=playback.CombatWait(self.p)
        self.feed(21,(1,1,1),0)
        self.assertEqual(self.actions,[(32,.5),(30,1)])
        self.assertEqual(self.p.last_movement,32)

    def test_reset_and_exclusions(self):
        for hud in (None,(4,9,None),(4,9,0),(5,9,8)):
            self.feed(8)
            self.gate.observe(hud)
            self.advance(.1)
        self.p.delay+=1
        self.feed(9)
        self.advance(20)
        self.feed(9)
        self.p.paused.set()
        self.feed(15)
        self.p.paused.clear()
        self.feed(9)
        self.p.last_movement=None
        self.gate=playback.CombatWait(self.p)
        self.feed(25)
        self.assertEqual(self.actions,[])

    def test_focus_loss_releases_key(self):
        def check(_):
            if self.p.held:raise RuntimeError('focus')
        self.p.screen.check_focus=check
        with self.assertRaisesRegex(RuntimeError,'focus'):self.feed(11)
        self.assertEqual(self.p.held,[])
        self.assertEqual(self.actions,[(17,.05)])

    def test_stopping_during_a_press(self):
        def stop(seconds):
            self.advance(seconds)
            self.p.stop.set()
        self.p.stop.wait=stop
        self.feed(19)
        self.assertEqual(self.actions,[(17,.05)])
        self.assertFalse(self.p.held)

    def test_movement_does_not_skip_holiday_threshold(self):
        p=self.p
        p.count=3
        p.index=0
        p.last_movement=30
        p.show=lambda *_:None
        p.screen.frame=lambda *_:None
        p.checkpoint=lambda:None
        p.release=lambda:None
        def read(*a,**k):
            self.assertLess(self.now,28)
            return (2,9,6 if self.now<23 else 4)
        with patch.multiple(playback,read_hud=read,offer_header=lambda *_:False):
            playback.Playback.wait_clear(p,'point',[2,4])
        self.assertEqual(self.actions,[(30,.5),(32,1)])
        self.assertGreater(p.delay,23)
        self.assertEqual(p.held,[])
