"""Reproduce slow multi-monitor captures without sending any desktop input."""
from pathlib import Path
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from buffs import NAMES
import playback
import recovery


class MotionClock(unittest.TestCase):
    def make_player(self):
        sections=[dict(events=[],duration=0,cards=False) for _ in range(5)]
        sections[0].update(events=[[0,'KP',17],[1500000,'KR',17]],duration=1500000)
        p=playback.Playback(dict(theme='holiday',mode='holiday',order=NAMES,
            parts=sections,structured=True,token='test',loop=True),lambda **kw:None)
        p.started=True
        p.rect=[10,0,0,1633,1105]
        p.show=lambda *_:None
        p.screen=SimpleNamespace(check_focus=lambda _:None)
        self.addCleanup(p.raid.finish_scan,wait=True,discard=True)
        return p

    def test_slow_capture_cannot_delay_release_or_compress_the_next_jump(self):
        for latency in (.25,.40):
            with self.subTest(latency=latency):
                p=self.make_player()
                samples=[]
                events=[]
                def frame(rect):
                    samples.append(threading.get_ident())
                    time.sleep(latency)
                    return object()
                def button(key,down):
                    (p.held.append if down else p.held.remove)(key)
                    events.append((key,down,time.monotonic()))
                p.screen.frame=frame
                p.button=button
                start=time.monotonic()
                with patch.object(recovery,'timeout_choice',return_value=None):
                    for stamp,op,key in [(0,'KP',17),(.05,'KP',57),(.145010,'KR',57),
                                         (.35,'KP',57),(.434156,'KR',57),(.5,'KR',17)]:
                        p.wait_until(start+stamp,motion=True)
                        p.event([round(stamp*1e6),op,key])
                    p.raid.finish_scan(wait=True)
                self.assertTrue(samples)
                self.assertNotIn(threading.get_ident(),samples)
                self.assertEqual(p.held,[])
                for a,b,planned in [(1,2,.095010),(2,3,.204990),(3,4,.084156),(0,5,.5)]:
                    self.assertAlmostEqual(events[b][2]-events[a][2],planned,delta=.055)

    def test_capture_can_only_interrupt_the_movement_once(self):
        p=self.make_player()
        p.screen.frame=lambda _:object()
        with patch.object(recovery,'timeout_choice',return_value=True):
            p.raid.poll()
            with self.assertRaises(recovery.TimedOut):p.raid.finish_scan(wait=True)
        p.raid.finish_scan()
        self.assertIsNone(p.raid.scanner)

    def test_visual_checkpoints_never_consume_a_second_capture(self):
        p=self.make_player()
        p.screen.frame=lambda _:self.fail('extra capture')
        for _ in range(3):p.checkpoint()
        self.assertIsNone(p.raid.scanner)

    def test_timeout_worker_does_not_race_room_reader(self):
        p=self.make_player()
        p.watcher=object()
        p.screen.frame=lambda _:self.fail('camera has another consumer')
        p.raid.poll()
        self.assertIsNone(p.raid.scanner)

    def test_compositor_latency_does_not_accumulate_on_held_direction(self):
        p=self.make_player()
        now=0.
        stamps=[]
        class Done(Exception):pass
        def wait(seconds):
            nonlocal now
            now+=seconds
        def focus(_):
            if p.index==1:raise Done()
            wait(.03)
        p.screen.check_focus=focus
        p.stop.wait=wait
        p.raid.poll=lambda:None
        p.button=lambda key,down:stamps.append(now)
        events=[[0,'KP',32]]
        for i in range(11):
            events.extend([[150000+i*300000,'KP',17],[300000+i*300000,'KR',17]])
        events.append([3500000,'KR',32])
        p.parts[0].update(events=events,duration=3500000)
        with patch.object(playback,'time',SimpleNamespace(monotonic=lambda:now)):
            with self.assertRaises(Done):p.play_runs()
        self.assertAlmostEqual(stamps[-1]-stamps[0],3.5,delta=.03)
        for i in range(1,23,2):
            self.assertAlmostEqual(stamps[i+1]-stamps[i],.15,delta=.01)

    def test_stalled_clock_does_not_collapse_key_pairs(self):
        p=self.make_player()
        now=0.
        events=[]
        class Done(Exception):pass
        def wait(seconds):
            nonlocal now
            now+=seconds
        p.stop.wait=wait
        p.raid.poll=lambda:None
        def button(key,down):
            events.append((key,down,now))
        p.button=button
        p.parts[0].update(events=[[0,'KP',17],[100000,'KP',57],[195010,'KR',57],
                                [400000,'KP',57],[484156,'KR',57],[500000,'KR',17]],duration=500000)
        stalled=False
        def focus(_):
            nonlocal now,stalled
            if len(events)==1 and not stalled:
                now+=.4
                stalled=True
            if p.index==1:raise Done()
        p.screen.check_focus=focus
        with patch.object(playback,'time',SimpleNamespace(monotonic=lambda:now)):
            with self.assertRaises(Done):p.play_runs()
        self.assertEqual(len(events),6)
        self.assertAlmostEqual(events[2][2]-events[1][2],.095010)
        self.assertAlmostEqual(events[3][2]-events[2][2],.204990)
        self.assertAlmostEqual(events[4][2]-events[3][2],.084156)
