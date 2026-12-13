"""Offline checks for the raid editor, timing, shared ending and zone gates."""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

APP=Path(__file__).resolve().parents[1]/'app'
sys.path.insert(0,str(APP))
import playback
from zones import ClearGate


class Checkpoints(unittest.TestCase):
    def test_scoped_limit_requires_two_fresh_samples(self):
        gate=ClearGate(1,point=[1,3])
        self.assertFalse(gate.applies((2,3,7)))
        for sample in [(1,3,4),(1,3,2),None,(1,3,3),(1,3,None),(1,3,3)]:
            self.assertFalse(gate.observe(sample))
        self.assertTrue(gate.observe((1,3,2)))
        self.assertTrue(ClearGate(2,point=[2,4]).observe((3,3,9)))

    def test_current_room_can_advance_without_a_zero_frame(self):
        gate=ClearGate('point',point=[0,0])
        for sample in [(1,5,4),(2,5,9),None,(2,5,8)]:
            self.assertFalse(gate.observe(sample))
        self.assertTrue(gate.observe((2,5,7)))

    def test_only_two_integer_limits_on_a_standard_route(self):
        route=dict(events=[[0,'KP',17],[1000,'KR',17]],duration=1000,
                   zones=True,cards=True,stageStops=True,points=[100,500])
        playback.validate([route])
        playback.validate([dict(route,zoneLimits=[0,99])])
        for invalid in [None,True,[2],[0,2,1],[0,True],[0,-1],[0,100],['1',0]]:
            with self.assertRaises(ValueError):
                playback.validate([dict(route,zoneLimits=invalid)])
        with self.assertRaises(ValueError):
            playback.validate([dict(route,stageStops=False,zoneLimits=[0,1])])

    @unittest.skipUnless(shutil.which('node'),'Node needed to exercise the embedded raid editor')
    def test_project_to_playback(self):
        js=(APP/'Curse.html').read_text(encoding='utf-8').split('<script>')[1].split('</script>')[0]
        stub="""const stub={addEventListener(){},querySelector(){return stub},
                    documentElement:{dataset:{host:'windows'}}};
                const document=stub,window=stub;
        """
        tests="""
        const assert=require('node:assert/strict');
        const q=prepareProject(newRaid('holiday'));
        assert.deepEqual(editorParts(q),[0,1,2]);
        const s=q.parts[0];
        s.moves=[[2000000,'KP',17],[3000000,'KR',17],
                 [6000000,'KP',32],[7000000,'KR',32],
                 [9000000,'KP',30],[10000000,'KR',30]];
        s.zonePoints=[5000000];
        s.pointRules={'5000000':[2,4]};
        s.wait=3000000;
        s.tail=7000000;
        s.cuts=[2500000];
        q.parts[2].tail=9000000;
        q.parts[3].moves=q.parts[4].moves=copy(s.moves);
        const original=JSON.stringify(q);
        const plan=playbackPlan(q);
        assert.equal(JSON.stringify(q),original);
        assert.deepEqual(plan[0].events.map(e=>e[0]),[0,1000000,1000000,2000000,2100000,3100000]);
        assert.equal(plan[0].duration,3100000);
        assert.deepEqual(plan[0].points,[1000000]);
        assert.deepEqual(plan[0].pointRules,{'1000000':[2,4]});
        assert.ok(plan[0].finalClear && plan[0].cards);
        assert.ok(plan[2].bossClear && !plan[2].duration);
        assert.deepEqual(plan[3].events,curseProject.parts[4].moves);
        assert.ok(plan[4].visualEnding && !plan[4].events.length);
        q.stepGap=250000;
        assert.equal(playbackPlan(q)[0].duration,3250000);
        q.stepGap=null;
        assert.deepEqual(playbackPlan(q)[0].events,s.moves);
        assert.deepEqual(playbackPlan(q)[0].points,s.zonePoints);
        const c=prepareProject(newRaid('curse'));
        assert.deepEqual(editorParts(c),[0,3]);
        assert.deepEqual(playbackPlan(c)[0].zoneLimits,[0,0]);
        c.zoneLimits=[1,3];
        for(const route of playbackPlan(c).slice(0,3)){
          assert.ok(route.stageStops && route.cards);
          assert.deepEqual(route.zoneLimits,[1,3]);
        }
        const m=macroProject('Macro');
        m.parts=[onePart(s.moves,1234)];
        assert.deepEqual(playbackPlan(m)[0].events,s.moves);
        assert.equal(playbackPlan(m)[0].duration,10001234);
        """
        result=subprocess.run(['node','-'],input=(stub+js+tests).encode(),capture_output=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr[-1400:].decode(errors='replace'))


if __name__=='__main__':unittest.main()
