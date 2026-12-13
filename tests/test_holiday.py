"""Offline checks for editable Holiday room markers. No game input."""
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import playback
from zones import ClearGate


class Holiday(unittest.TestCase):
    def test_partial_needs_two_fresh_readings_in_target_room(self):
        gate=ClearGate('point',holiday_first=True,point=[3,5])
        for reading in [(2,9,0),(2,9,0),(3,9,6),(3,9,4),None,(3,9,5)]:
            self.assertFalse(gate.observe(reading))
        self.assertTrue(gate.observe((3,9,3)))

    def test_second_route_separate_or_continuous_counter(self):
        for current in [(3,5,0),(7,9,0)]:
            gate=ClearGate('point',point=[7,0])
            self.assertFalse(gate.observe(current))
            self.assertTrue(gate.observe(current))
        advanced=ClearGate('point',point=[6,0])
        self.assertFalse(advanced.observe((7,9,9)))
        self.assertTrue(advanced.observe((7,9,7)))

    def test_segment_and_boss_still_need_clearance(self):
        for first,end in [(True,4),(False,9)]:
            gate=ClearGate('final',holiday_first=first)
            for _ in range(3):self.assertFalse(gate.observe((end,9,1)))
            self.assertFalse(gate.observe((end,9,0)))
            self.assertTrue(gate.observe((end,9,0)))
        boss=ClearGate('boss')
        for _ in range(3):self.assertFalse(boss.observe((9,9,0)))

    def test_limits_validate_against_their_marker(self):
        route=dict(events=[[0,'KP',17],[1000000,'KR',17]],duration=1000000,
                   zones=True,cards=True,finalClear=True,points=[500000])
        empty=dict(events=[],duration=0,cards=False)
        def validate(rules):
            playback.validate([dict(route,pointRules=rules),empty,empty,empty,empty])
        validate({'500000':[3,5]})
        for rules in [{'1':[2,5]},{'500000':[1,-1]},{'500000':[4,True]},
                      {'500000':[6,2]},{'500000':[3,100]},[1,2]]:
            with self.assertRaises(ValueError):validate(rules)

    def test_stalled_partial_can_move_but_full_wait_does_not_expire(self):
        for limit in [0,3]:
            clock=[0.]
            def wait(t):
                clock[0]+=t
                self.assertLess(clock[0],22.)
            player=SimpleNamespace(count=3,index=0,skip_zone=threading.Event(),
                paused=threading.Event(),screen=SimpleNamespace(frame=lambda _:object()),
                rect=None,delay=0,held=[],stop=SimpleNamespace(wait=wait),show=Mock(),
                checkpoint=Mock(),release=Mock())
            def hud(*args,**kwargs):return (2,9,7 if clock[0]<16 else 0)
            with patch.multiple(playback,time=SimpleNamespace(monotonic=lambda:clock[0]),
                                read_hud=hud,offer_header=lambda _:False):
                playback.Playback.wait_clear(player,'point',[2,limit])
            self.assertAlmostEqual(clock[0],12 if limit else 16.15,delta=.2)
            self.assertAlmostEqual(player.delay,clock[0])
