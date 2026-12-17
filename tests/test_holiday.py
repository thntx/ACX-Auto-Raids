"""Offline checks for editable Holiday room markers. No game input."""
import hashlib
import json
import re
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
    def test_bundled_second_route_timing_and_checkpoints(self):
        html=(Path(__file__).resolve().parents[1]/'app'/'Curse.html').read_text(encoding='utf-8')
        project=json.loads(re.search(r'^const holidayProject=(.*);$',html,re.M)[1])
        part=project['parts'][1]
        moves=part['moves']
        self.assertEqual(len(moves),174)
        digest=hashlib.sha256(json.dumps(moves,separators=(',',':')).encode()).hexdigest()
        self.assertEqual(digest,'5dedb25122857c239bd9dfdee26400376b4dcaa94075cc329ef93115ed93189b')
        self.assertEqual(moves[98:100],[[25381543,'KP',17],[25681543,'KR',17]])
        self.assertEqual(part['zonePoints'],[39788226,59520307,71841777,97620823,120629145])
        self.assertEqual(moves[118],[33040098,'KP',17])
        self.assertEqual(moves[129:134],[
            [34640098,'KR',17],[34740098,'KP',31],[34940098,'KR',31],
            [35040098,'KP',17],[38440098,'KR',17]])
        self.assertEqual(moves[133][0]-moves[132][0],3400000)
        self.assertEqual(part['cuts'],[part['zonePoints'][0]])
        self.assertEqual(moves[134:136],[[39288226,'KP',30],[42888226,'KR',30]])
        self.assertEqual(part['cuts'][0]-moves[134][0],500000)
        self.assertEqual(part['waitRules'],[[n,0] for n in range(5,10)])
        self.assertEqual(project['parts'][-1]['moves'],[])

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

    def test_both_partial_and_full_waits_need_confirmed_readings(self):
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
            self.assertAlmostEqual(clock[0],16.15,delta=.2)
            self.assertAlmostEqual(player.delay,clock[0])


class HolidayResume(unittest.TestCase):
    def simulate(self,hud,*,offer=False,button=False,delay=0,miss=False,manual=False):
        """Drive playback through the first attempted movement, with a fake screen and clock."""
        import card_session,recovery
        from buffs import NAMES
        def part(key,cards):
            return dict(events=[[0,'KP',key],[1000,'KR',key]],duration=1000,cards=cards)
        empty=dict(events=[],duration=0,cards=False)
        msg=dict(mode='holiday',theme='holiday',order=NAMES,token='test',structured=True,
                 parts=[part(17,True),part(30,True),part(32,False),empty,empty])
        p=playback.Playback(msg,Mock())
        now=0.
        def wait(t):
            nonlocal now
            now+=t
            if now>50:raise AssertionError('No timeout')
        p.stop.wait=wait
        clock=SimpleNamespace(monotonic=lambda:now)
        actions=[]
        def frame():
            return SimpleNamespace(hud=hud,offer=offer,button=button and now>=delay,size=(960,640))
        def click(rect,size,point,allowed):
            nonlocal hud
            self.assertTrue(allowed())
            actions.append('click')
            if not miss or actions.count('click')>1:hud=(1,1,1)
            return True
        def choose(*args,**kwargs):
            nonlocal hud,offer,button
            self.assertTrue(offer and not kwargs['advance'])
            actions.append('manual' if manual else 'card')
            offer=False
            if hud and hud[:2] in ((4,9),(4,4)):hud=(5,9,10)
            else:button=True
            if manual:playback.CardSession.monitor(p,*args,**kwargs)
        def move(e):
            actions.append(('move',p.index,e[2],hud))
            raise playback.Stop('test complete')
        screen=Mock(size=(960,640),origin=(0,0),frame=lambda _:frame(),click=click)
        screen.active.return_value=('test',0,0,960,640)
        p.acquire_screen=Mock(return_value=screen)
        p.show=Mock()
        p.monitor=choose
        p.event=move
        p.raid.result_at=Mock(return_value=None)
        read=lambda im,**kwargs:im.hud
        def advance(im,expected,attempt=0):
            if im.button and expected=='Fight Boss':return ('Fight Boss',480,100)
        boxes=lambda im,n:im.offer
        with patch.multiple(playback,time=clock,read_hud=read,transition=advance,bounds=boxes),\
                patch.multiple(card_session,time=clock,bounds=boxes),patch.multiple(recovery,
                            time=clock,read_hud=read,advance_button=advance,timeout_choice=lambda _:None,
                            confirm_retry=lambda _:None,retry_button=lambda *_:None):
            p.run()
        return actions,p.show.call_args.args[0]

    def test_before_boss_never_replays_previous_movements(self):
        for hud in ((9,9,0),(5,5,0),None):
            with self.subTest(hud=hud):
                actions,_=self.simulate(hud,button=True,delay=2)
                self.assertEqual(actions,['click',('move',2,32,(1,1,1))])
        actions,_=self.simulate((9,9,0),button=True,miss=True)
        self.assertEqual(actions,['click','click',('move',2,32,(1,1,1))])

    def test_start_with_either_offer(self):
        for hud in ((4,4,0),(4,9,0)):
            actions,_=self.simulate(hud,offer=True)
            self.assertEqual(actions,['card',('move',1,30,(5,9,10))])
        for hud in ((9,9,0),(5,5,0),None):
            actions,_=self.simulate(hud,offer=True)
            self.assertEqual(actions,['card','click',('move',2,32,(1,1,1))])

    def test_live_room_and_boss(self):
        for hud,i,key in [((1,9,8),0,17),((1,4,8),0,17),((1,5,8),1,30),
                          ((5,9,8),1,30),((1,1,1),2,32)]:
            self.assertEqual(self.simulate(hud)[0],[('move',i,key,hud)])

    def test_manual_choice_between_detection_and_selection(self):
        actions,_=self.simulate((4,9,0),offer=True,manual=True)
        self.assertEqual(actions,['manual',('move',1,30,(5,9,10))])
        actions,_=self.simulate((9,9,0),offer=True,manual=True)
        self.assertEqual(actions,['manual','click',('move',2,32,(1,1,1))])

    def test_no_blind_walk_or_click(self):
        for hud in (None,(9,9,0),(4,9,0),(1,3,7)):
            actions,reason=self.simulate(hud)
            self.assertEqual(actions,[])
            self.assertIn('Could not verify',reason)

    def test_confirmed_room_without_markers_uses_start_of_its_segment(self):
        for hud in ((6,9,3),(2,5,3)):
            self.assertEqual(self.simulate(hud)[0],[('move',1,30,hud)])

    def test_numbered_boundary_keeps_the_rest_of_the_route(self):
        from copy import deepcopy
        part=dict(events=[[0,'KP',17],[20,'KR',17],[20,'KP',32],[45,'KR',32],
                          [45,'KP',30],[60,'KR',30]],duration=65,cards=True,finalClear=True,
                  points=[10,20,45],zones=True,pointRules={'10':[5,2],'20':[5,0],'45':[6,0]})
        before=deepcopy(part)
        rest=playback.holiday_part(part,6)
        self.assertEqual(rest['events'],[[0,'KP',32],[25,'KR',32],[25,'KP',30],[40,'KR',30]])
        self.assertEqual((rest['points'],rest['duration'],rest['pointRules']),([25],45,{'25':[6,0]}))
        last=playback.holiday_part(part,7)
        self.assertTrue(last['finalClear'])
        self.assertFalse(last['zones'])
        self.assertEqual(last['duration'],20)
        self.assertEqual(part,before)
        self.assertIs(playback.holiday_part(part,5),part)
        with self.assertRaises(playback.Stop):
            playback.holiday_part(dict(part,pointRules={'20':[5,0],'45':[5,0]}),6)

    def test_live_room_keeps_partial_waits_and_unnumbered_stops(self):
        part=dict(events=[[0,'KP',17],[100,'KR',17]],duration=100,cards=True,finalClear=True,
                  points=[10,20,45,75,90],zones=True,
                  pointRules={'10':[1,0],'20':[2,4],'45':[2,0],'75':[3,0],'90':[4,2]})
        rest=playback.holiday_part(part,2)
        self.assertEqual(rest['events'],[[0,'KP',17],[90,'KR',17]])
        self.assertEqual(rest['pointRules']['10'],[2,4])
        self.assertEqual(playback.holiday_part(part,3)['duration'],55)
        self.assertEqual(playback.holiday_part(part,4)['duration'],25)
        for points in ([10,20,45,75],[10,20,45,75,100]):
            auto=dict(part,points=points,pointRules={str(t):[0,0] for t in points})
            for room,duration in enumerate([100,90,80,55,25],5):
                self.assertEqual(playback.holiday_part(auto,room)['duration'],duration)
