"""Start the real playback loop against a simulated screen and clock."""
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import playback
import recovery
from buffs import NAMES


class Resume(unittest.TestCase):
    def simulate(self,frames,*,second_lap=False,offer=False,ready=None,theme='curse'):
        route=dict(events=[[0,'KP',17],[200,'KR',17],[200,'KP',32],[300,'KR',32]],
                   points=[100,200],duration=300,stageStops=True,zoneLimits=[0,4],zones=True,cards=True)
        if theme=='marine':
            route.pop('zoneLimits')
            route.update(events=[[0,'KP',17],[100,'KR',17],[100,'KP',31],[200,'KR',31],
                                 [200,'KP',32],[300,'KR',32],[300,'KP',17],[400,'KR',17]],
                         duration=400,stageRooms=4,points=[100,200,300,400],
                         waitRules=[[1,0],[2,0],[3,0],[4,0]])
        boss=dict(events=[[0,'KP',30],[150,'KR',30]],duration=150,cards=False)
        empty=dict(events=[],duration=0,cards=False)
        parts=[deepcopy(route) for _ in range(3)]+[boss,empty,empty]
        before=deepcopy(parts)
        p=playback.Playback(dict(parts=parts,theme=theme,mode='standard',token='test',
                                 structured=True,order=NAMES,loop=second_lap),Mock())
        now=0.
        def wait(t):
            nonlocal now
            now+=t
            if now>50:raise AssertionError('no read timeout')
        samples=iter(frames)
        screen=Mock(size=(960,640),origin=(0,0))
        screen.active.return_value=('test',0,0,960,640)
        screen.frame=lambda _:next(samples,frames[-1])
        p.acquire_screen=Mock(return_value=screen)
        p.stop.wait=wait
        p.show=Mock()
        p.raid.result_at=Mock(return_value=None)
        p.raid.poll=Mock()
        p.raid.wait_limit=Mock()
        p.raid.wait_start=Mock()
        p.raid.resume_stage=Mock()
        p.raid.victories=Mock()
        p.resume_offer=Mock(return_value=3)
        p.monitor=Mock()
        moves=[]
        gates=[]
        def move(e):
            moves.append((p.lap,p.index,*e))
            if p.lap>1:raise playback.Stop('test complete')
        p.event=move
        p.wait_clear=lambda *args:gates.append((p.index,*args))
        clock=SimpleNamespace(monotonic=lambda:now)
        with patch.multiple(playback,time=clock,read_hud=lambda f,**kw:f[1],
                            stage_number=lambda f:f[0],finished_stage=lambda f,rooms:ready,
                            offer_header=lambda f:False,bounds=lambda f,count:offer), \
                patch.multiple(recovery,time=clock,read_hud=lambda f,**kw:f[1]):
            p.run()
        self.assertEqual(parts,before)
        return moves,gates,p

    def test_marine_resumes_all_four_rooms_and_rejects_curse_counter(self):
        for room,key in enumerate((17,31,32,17),1):
            with self.subTest(room=room):
                moves,gates,p=self.simulate([(1,(room,4,3))],theme='marine')
                self.assertEqual(moves[0],(1,0,0,'KP',key))
                self.assertEqual(gates[0],(0,'point',[room,0]))
                self.assertEqual(len(gates),13-room)
        moves,gates,p=self.simulate([(2,(3,4,0))],theme='marine')
        self.assertEqual(gates[0],(1,'point',[4,0]))
        moves,gates,p=self.simulate([(1,(1,3,3))],theme='marine')
        self.assertFalse(moves or gates)
        moves,gates,p=self.simulate([(1,(1,4,3))])
        self.assertFalse(moves or gates)

    def test_marine_fourth_room_completion_advances_the_stage(self):
        moves,gates,p=self.simulate([(1,(4,4,0))],theme='marine',ready=(1,('Next Stage',450,185)))
        p.raid.resume_stage.assert_called_once_with(1)
        self.assertEqual(moves[0],(1,1,0,'KP',17))

    def test_stage_two_second_zone_reconstructs_hold_and_preserves_zone_limits(self):
        moves,gates,p=self.simulate([(2,(2,3,4))],second_lap=True)
        self.assertEqual(moves[:4],[(1,1,0,'KP',17),(1,1,100,'KR',17),
                                     (1,1,100,'KP',32),(1,1,200,'KR',32)])
        self.assertEqual(gates,[(1,2,[2,4]),(1,'final'),(2,1),(2,2,[2,4]),(2,'final')])
        self.assertEqual(moves[-1],(2,0,0,'KP',17))

    def test_rejects_transient_reads_and_cleared_zone_does_not_repeat(self):
        moves,gates,_=self.simulate([(1,(1,3,7)),(2,(1,3,8)),(1,(2,3,9)),(3,(2,3,0))])
        self.assertEqual(moves[0],(1,2,0,'KP',32))
        self.assertEqual(gates,[(2,'final')])

    def test_cards_and_transition_take_priority_over_last_zone(self):
        for state in ('cards','finished'):
            with self.subTest(state=state):
                ready=(2,('Next Stage',450,185)) if state=='finished' else None
                moves,gates,p=self.simulate([(2,(3,3,0))],offer=state=='cards',ready=ready)
                p.raid.resume_stage.assert_called_once_with(2 if ready else 3)
                self.assertEqual(moves[0][1],2 if ready else 3)

    def test_no_location_or_final_zero_waits_for_confirmation(self):
        for frame in [(2,None),(2,(1,9,3)),(3,(3,3,0)),(2,(2,3,None))]:
            moves,gates,p=self.simulate([frame])
            self.assertFalse(moves or gates)
            self.assertIn('Could not verify',p.show.call_args.args[0])

    def test_shared_route_unknown_title_rechecks_stage_after_cards(self):
        moves,gates,p=self.simulate([(None,(3,3,7))])
        self.assertEqual(moves,[(1,0,0,'KP',32),(1,0,100,'KR',32),
                                (1,3,0,'KP',30),(1,3,150,'KR',30)])
        p.resume_offer.assert_called_once()
        p.raid.resume_stage.assert_called_once_with(3)
