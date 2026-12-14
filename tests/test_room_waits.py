"""Route validation and playback resume for required room endings."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import playback


class RoomWaitTests(unittest.TestCase):
    def setUp(self):
        self.route=dict(events=[[0,'KP',17],[400,'KR',17]],duration=400,
                        zones=True,cards=True,stageStops=True,points=[100,120,200,400],
                        waitRules=[[1,0],[2,4],[2,0],[3,0]])
        self.empty=dict(events=[],duration=0,cards=False)

    def test_backend_requires_every_room_end_once_in_order(self):
        def check(**changes):
            playback.validate([dict(self.route,**changes)]+[self.empty]*5)
        check()
        check(points=[400]*4)
        for rules in ([[1,0],[2,4],[2,1],[3,0]],[[1,0],[2,0],[2,0],[3,0]],
                      [[1,0],[2,4],[3,0]],[[1,0],[3,0],[2,0],[3,0]],[[1,0],[2,4],[2,0],[3,5]]):
            with self.assertRaises(ValueError):check(waitRules=rules)
        with self.assertRaises(ValueError):check(points=[100,120,400,200])

    def test_resume_uses_zero_not_intermediate(self):
        rest=playback.room_suffix(self.route,2)
        self.assertEqual(rest['points'],[20,100,300])
        self.assertEqual(rest['waitRules'],[[2,4],[2,0],[3,0]])
        self.assertEqual(rest['events'],[[0,'KP',17],[300,'KR',17]])
        self.assertEqual(playback.room_suffix(self.route,3)['points'],[200])

    def test_holiday_coincident_endings(self):
        route=dict(self.route,stageStops=False,finalClear=True,
                   points=[100,200,300,400,400,400],
                   waitRules=[[5,0],[6,4],[6,0],[7,0],[8,0],[9,0]])
        playback.validate([self.empty,route]+[self.empty]*3)
        rest=playback.holiday_part(route,8)
        self.assertEqual(rest['waitRules'],[[8,0],[9,0]])
        self.assertEqual(rest['points'],[0,0])
        self.assertEqual(list(playback.timeline(rest['events'],rest['points'])),[(0,'ZONE'),(0,'ZONE')])
        self.assertEqual(playback.holiday_part(route,6)['points'][0],100)
