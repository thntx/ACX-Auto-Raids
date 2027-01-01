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
        self.began={}
        self.jumps=[]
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
            self.began[key]=self.now
        else:
            self.p.held.remove(key)
            start=self.began.pop(key)
            if key==57:
                if self.p.held:
                    self.jumps.append((self.p.held[0],round(start-self.began[self.p.held[0]],3),
                                       round(self.now-start,3)))
            else:self.actions.append((key,round(self.now-start,3)))

    def feed(self,n=20,hud=(4,9,5),limit=2):
        for _ in range(n):
            self.gate.observe(hud,limit)
            self.advance(1)

    def test_uninterrupted_wait_then_change(self):
        self.feed(20)
        self.assertEqual(self.actions,[])
        self.feed(221)
        expected=[(31,.5),(17,1),(31,.5),(32,.5),(30,1),(32,.5),
                  (31,1),(17,2),(31,1),(32,1),(30,2),(32,1)]
        self.assertEqual(self.actions,expected)
        self.assertEqual(self.jumps,[(k,t,.08) for k,_ in expected for t in (.05,.24)])
        self.feed(21,(4,9,4))
        self.assertEqual(self.actions[-1],(31,.5))
        self.feed(30,(4,9,2))
        self.assertEqual(len(self.actions),13)

    def test_twenty_seconds_before_each_recovery_and_after_progress(self):
        self.feed(20)
        self.assertFalse(self.actions)
        self.feed(1)
        self.assertEqual(self.actions,[(31,.5)])
        self.feed(19)
        self.assertEqual(self.actions,[(31,.5)])
        self.feed(1)
        self.assertEqual(self.actions,[(31,.5),(17,1)])
        self.feed(19)
        self.feed(20,(4,9,4))
        self.assertEqual(len(self.actions),2)
        self.feed(1,(4,9,4))
        self.assertEqual(self.actions[-1],(31,.5))
        self.assertEqual(len(self.actions),3)

    def test_each_axis_returns_and_range_grows(self):
        for lap in range(10):
            for phase,direction,opposite in ((0,31,17),(3,32,30)):
                offset=lap*6+phase
                r=.5*(lap+1)
                self.assertEqual([self.gate.movement(offset+i) for i in range(3)],
                                  [(direction,r),(opposite,2*r),(direction,r)])

    def test_legacy_checkpoint_never_repositions_in_boss_room(self):
        for count in (1,5,2,1,0):
            self.feed(22,(1,1,count),0)
        self.assertEqual(self.actions,[])
        self.assertFalse(self.jumps)
        self.feed(21)
        self.assertEqual(self.actions,[(31,.5)])

    def test_boss_wait_keeps_position_through_respawns_until_confirmed_zero(self):
        p=self.p
        p.show=lambda *_:None
        p.checkpoint=lambda:None
        p.screen.frame=lambda *_:None
        # A long wait, a false zero, partial HUD and a new wave used to
        # send S four times immediately before opening the normal chest.
        samples=iter([1]*42+[0,None]+[5]*41+[2]*40+[1]*43+[0]*9)
        def read(*a,**kw):
            return (1,1,next(samples))
        with patch.object(playback,'read_hud',read):
            playback.Playback.finish_boss(p)
        self.assertGreater(self.now,29)
        self.assertFalse(self.actions)
        self.assertFalse(self.jumps)
        self.assertFalse(p.held)

    def test_fire_clan_zero_burst_and_results(self):
        p=self.p
        p.show=lambda *_:None
        p.checkpoint=lambda:None
        p.screen.frame=lambda *_:None
        for counts,sidebar in [([1,0,None,1,0,0,0,0],False),([0,0,None,None],True)]:
            samples=iter(counts)
            def read(*a,**kw):
                self.advance(.09)
                return (1,1,next(samples))
            with patch.multiple(playback,read_hud=read,chest_field=lambda _:sidebar):
                playback.Playback.finish_boss(p)
            self.assertEqual(list(samples),[])
            self.assertFalse(p.held)

    def test_missing_boss_digit_needs_post_combat_proof(self):
        p=self.p
        p.show=lambda *_:None
        p.checkpoint=lambda:None
        p.raid=SimpleNamespace(result_at=lambda frame:('completed',0,0) if frame=='result' else None)
        for proof in ('result','reward','sidebar'):
            frames=iter(['live']+['uncertain']*40+[proof]*10)
            p.screen.frame=lambda *_:next(frames)
            def read(frame,**kw):
                if frame=='live':return (1,1,1)
                if frame=='result':return None
                return (1,1,None)
            with patch.multiple(playback,read_hud=read,chest_field=lambda im:im=='sidebar',
                                reward_prompt=lambda im:im=='reward'):
                claimed=playback.Playback.finish_boss(p)
            self.assertEqual(claimed,proof!='sidebar')
            self.assertLessEqual(len(list(frames)),8)
            self.assertFalse(self.actions)

    def test_unreadable_boss_expires_without_a_chest_press(self):
        p=self.p
        p.show=lambda *_:None
        p.checkpoint=lambda: self.assertLess(self.now,123)
        p.screen.frame=lambda *_:None
        p.raid=SimpleNamespace(result_at=lambda frame:None)
        with patch.multiple(playback,read_hud=lambda *a,**k:None,reward_prompt=lambda _:False):
            with self.assertRaisesRegex(playback.Stop,'unrecognised'):
                playback.Playback.finish_boss(p)
        self.assertGreaterEqual(self.now,120)
        self.assertEqual(self.actions,[])

    def test_unreadable_boss_timer_excludes_pause_and_resets_on_live_hud(self):
        watch=playback.BossScreenWatch()
        def missing():watch.observe(self.p,None,None,None)
        missing()
        self.advance(101)
        missing()
        watch.observe(self.p,None,(1,1,4),None)
        missing()
        self.p.delay+=80
        self.advance(179)
        missing()
        self.advance(22)
        with self.assertRaisesRegex(playback.Stop,'unrecognised'):missing()

    def test_reconnect_needs_two_matching_dialogs_and_never_grants_a_win(self):
        watch=playback.BossScreenWatch()
        frame=SimpleNamespace(crop=True)
        def check():
            self.advance(5)
            watch.observe(self.p,frame,None,None)
        with patch('auto_raid.reconnect',side_effect=[(34,30),None,(34,30),(34,31),(34,31)]):
            for _ in range(5):check()
            with self.assertRaises(playback.RaidDisconnected):check()
        self.assertFalse(self.actions)

    def test_boss_loss_after_four_enemies_interrupts_wait(self):
        p=self.p
        p.show=lambda *_:None
        p.checkpoint=lambda:self.assertLess(self.now,3)
        p.screen.frame=lambda *_:None
        p.raid=SimpleNamespace(result_at=lambda _:('timeout',20,42))
        def read(*a,**kw):return (1,1,4) if self.now<1 else None
        with patch.object(playback,'read_hud',read):
            with self.assertRaises(playback.TimedOut):
                playback.Playback.finish_boss(p)
        self.assertFalse(self.actions)

    def test_disabled_auto_requires_two_live_frames_and_one_tap(self):
        p=self.p
        auto=playback.AutoCombat()
        p.raid=SimpleNamespace(tap=lambda *args:self.actions.append(args))
        frame=SimpleNamespace(size=(1300,700))
        with patch.object(playback,'auto_disabled',return_value=True):
            for hud in ((2,7,2),None,(2,7,2),(2,7,0),(2,7,1)):
                self.advance(.25)
                auto.observe(p,frame,hud)
            self.assertFalse(self.actions)
            for _ in range(10):
                self.advance(.3)
                auto.observe(p,frame,(2,7,1))
        self.assertEqual(self.actions,[(20,.16)])

    def test_auto_on_entry_requires_first_live_room_and_grey_sword(self):
        p=self.p
        p.theme='holiday'
        p.checkpoint=lambda:None
        p.screen.frame=lambda rect:SimpleNamespace(size=(1853,1048))
        p.raid=SimpleNamespace(tap=lambda *args:self.actions.append(args))
        for hud,states,expected in [
                ((1,9,9),['off','off'],[(20,.16)]),
                ((1,9,9),['on'],[]), ((1,9,9),['off','on'],[]),
                ((1,9,9),[None]*5,[]),((1,9,0),[],[]),((5,9,6),[],[]),
                ((1,1,1),[],[]), (None,[],[])]:
            self.actions.clear()
            with patch.object(playback,'auto_sword',side_effect=states), \
                 patch.object(playback,'read_hud',return_value=hud):
                playback.AutoCombat.on_entry(p)
            self.assertEqual(self.actions,expected)

    def test_auto_precedes_first_route_and_is_not_replayed_on_retry(self):
        from unittest.mock import Mock
        empty=dict(events=[],duration=0,cards=False)
        walk=dict(empty,events=[[0,'KP',17],[150000,'KR',17]],duration=150000)
        chest=dict(empty,events=[[0,'KP',18],[100000,'KR',18]],duration=100000)
        for theme,rooms in [('holiday',9),('ninja',7)]:
            order=[]
            p=playback.Playback(dict(theme=theme,mode='holiday',structured=True,
                guard=True,token='test',loop=True,parts=[walk,empty,empty,chest,empty]),Mock())
            p.screen=Mock()
            p.rect=[1,0,0,1853,1048]
            p.show=Mock()
            p.checkpoint=Mock()
            p.wait_until=Mock()
            p.stop.wait=self.advance
            p.started=True
            p.raid.tap=lambda key,duration:order.append(key)
            p.chest_step=Mock(return_value=True)
            def event(step):
                if step[1]=='KP':order.append(step[2])
                if p.lap==2:raise playback.Stop('second lap')
            p.event=event
            with patch.object(playback,'auto_sword',return_value='off'), \
                 patch.object(playback,'read_hud',return_value=(1,rooms,5)):
                with self.assertRaisesRegex(playback.Stop,'second lap'):p.play_runs()
            self.assertEqual(order,[20,17,17])

    def test_reset_and_exclusions(self):
        for hud in (None,(4,9,None),(4,9,0),(5,9,8)):
            self.feed(4)
            self.gate.observe(hud)
            self.advance(.1)
        self.p.delay+=1
        self.feed(5)
        self.advance(20)
        self.feed(5)
        self.p.paused.set()
        self.feed(15)
        self.p.paused.clear()
        self.feed(5)
        self.p.last_movement=None
        self.gate=playback.CombatWait(self.p)
        self.feed(25)
        self.assertEqual(self.actions,[])

    def test_focus_loss_releases_key(self):
        def check(_):
            if self.p.held:raise RuntimeError('focus')
        self.p.screen.check_focus=check
        with self.assertRaisesRegex(RuntimeError,'focus'):self.feed(21)
        self.assertEqual(self.p.held,[])
        self.assertEqual(self.actions,[(31,.05)])

    def test_stopping_during_a_press(self):
        def stop(seconds):
            self.advance(seconds)
            self.p.stop.set()
        self.p.stop.wait=stop
        self.feed(29)
        self.assertEqual(self.actions,[(31,.05)])
        self.assertFalse(self.p.held)

    def test_room_four_intermittent_reads_do_not_restart_the_stall_clock(self):
        p=self.p
        p.count=3
        p.index=0
        p.show=lambda *_:None
        p.screen.frame=lambda *_:None
        p.checkpoint=lambda:None
        p.release=lambda:None
        def read(*a,**kw):
            self.assertLess(self.now,27)
            if self.now>=24:return (4,9,0)
            return (4,9,5) if int(self.now*4)%3==0 else None
        with patch.multiple(playback,read_hud=read,inspect_cards=lambda *_:None,offer_header=lambda *_:False):
            playback.Playback.wait_clear(p,'point',[4,0])
        self.assertEqual(self.actions,[(31,.5)])
        self.assertEqual(len(self.jumps),2)
        self.assertFalse(p.held)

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
            self.assertLess(self.now,90)
            return (2,9,6 if self.now<84 else 4)
        with patch.multiple(playback,read_hud=read,offer_header=lambda *_:False):
            playback.Playback.wait_clear(p,'point',[2,4])
        self.assertEqual(self.actions,[(31,.5),(17,1),(31,.5),(32,.5)])
        self.assertGreater(p.delay,84)
        self.assertEqual(p.held,[])

    def test_room_six_guides_towards_seven_without_releasing_live_gate(self):
        for total,shown in ((7,6),(3,2)):
            with self.subTest(total=total):
                self.actions.clear()
                self.jumps.clear()
                p=self.p
                p.theme='curse'
                p.count=3
                p.index=1
                p.room_legs=((32,1.),(17,2.))
                p.show=lambda *_:None
                p.screen.frame=lambda *_:object()
                p.checkpoint=lambda:None
                p.release=lambda:None
                start=self.now
                def read(*a,**kw):
                    elapsed=self.now-start
                    self.assertLess(elapsed,49)
                    return (shown,total,13 if elapsed<43 else 7 if elapsed<45 else 0)
                with patch.multiple(playback,read_hud=read,offer_header=lambda _:False,
                                    zero_dps=lambda _:True):
                    playback.Playback.wait_clear(p,'point',[6,0])
                self.assertGreater(self.now-start,45)
                self.assertEqual(self.actions,[(17,1.),(30,1.5)])
                self.assertEqual(len(self.jumps),4)
                self.assertFalse(p.held)

    def test_still_at_cleared_six_retries_entry_but_waits_for_seven(self):
        p=self.p
        p.theme='curse'
        p.count=3
        p.index=1
        p.room_legs=((17,2.),None)
        p.show=lambda *_:None
        p.screen.frame=lambda *_:object()
        p.checkpoint=lambda:None
        p.release=lambda:None
        def read(*a,**kw):
            self.assertLess(self.now,47)
            if self.now<37:return 6,7,0
            return 7,7,5 if self.now<40 else 0
        with patch.multiple(playback,read_hud=read,offer_header=lambda _:False):
            playback.Playback.wait_clear(p,'point',[7,0])
        self.assertGreater(self.now,40)
        self.assertEqual(self.actions,[(17,1.),(30,1.5),(17,.5)])
        self.assertEqual(len(self.jumps),6)
        self.assertFalse(p.held)

    def test_room_six_wall_follows_recorded_left_turn_then_checks_both_lanes(self):
        self.p.last_movement=30
        gate=playback.CombatWait(self.p)
        with patch.object(playback,'zero_dps',return_value=True):
            for _ in range(484):
                gate.observe((6,7,7),frame=True,advance=(17,2.))
                self.advance(.25)
            for _ in range(50):
                gate.observe((6,7,0),frame=True,advance=(17,2.))
                self.advance(.25)
        self.assertEqual(self.actions,[(17,1.),(30,1.5),(17,.5),(32,3.),(17,.5),(30,1.5)])
        self.assertEqual(len(self.jumps),12)
        self.assertFalse(self.p.held)

    def test_turn_only_after_fresh_stall_and_stops_when_damage_resumes(self):
        self.p.last_movement=32
        gate=playback.CombatWait(self.p)
        with patch.object(playback,'zero_dps',return_value=True):
            for count in (7,7,6,5,4,3,2,1,0):
                for _ in range(52):
                    gate.observe((6,7,count),frame=True,advance=(17,2.))
                    self.advance(.25)
        self.assertEqual(self.actions,[(17,1.)])
        self.assertEqual(gate.detour((17,2.),1),(32,1.5))

    def test_detour_does_not_spend_more_than_recorded_hold(self):
        for forward in playback.OPPOSITE:
            for seconds in (.5,.7,1.,1.4,1.5,1.9,2.):
                plan=[self.gate.detour((forward,seconds),phase) for phase in range(7)]
                self.assertIsNone(plan[-1])
                steps=[step for step in plan if step]
                self.assertLessEqual(sum(t for k,t in steps if k==forward),seconds+.00001)
                self.assertTrue(all(.5<=t<=3. for k,t in steps))
                self.assertNotIn(playback.OPPOSITE[forward],dict(steps))

    def test_two_damage_reads_and_twenty_seconds_are_required(self):
        for _ in range(20):
            self.gate.observe((6,7,13),frame=True,advance=(17,2.))
            self.advance(1)
        with patch.object(playback,'zero_dps',side_effect=[True,False]):
            self.gate.observe((6,7,13),frame=True,advance=(17,2.))
            self.assertFalse(self.actions)
            self.advance(.25)
            self.gate.observe((6,7,13),frame=True,advance=(17,2.))
        self.assertEqual(self.actions,[(31,.5)])

    def test_unrelated_zero_not_treated_as_missing_entry(self):
        for _ in range(25):
            self.gate.observe((6,7,0),frame=True,advance=(17,2.))
            self.advance(1)
        self.assertFalse(self.actions)

    def test_direction_never_crosses_partial_or_coincident_markers(self):
        events=[[0,'KP',17],[1_000_000,'KR',17],[1_000_000,'KP',30],
                [1_100_000,'KR',30],[1_150_000,'KP',32],[2_050_000,'KR',32],
                [2_050_000,'KP',17],[5_500_000,'KR',17]]
        sequence=playback.timeline(events,[1_000_000,2_050_000,5_500_000])
        self.assertEqual(playback.route_directions(sequence,[[5,0],[6,0],[7,0]]),
                         [(32,.9),(17,2.),None])
        sequence=playback.timeline(events,[1_000_000,2_050_000,5_500_000,5_500_000])
        self.assertEqual(playback.route_directions(sequence,[[5,0],[6,4],[6,0],[7,0]]),
                         [(32,.9),None,None,None])

    def test_split_hold_uses_only_the_time_in_each_room(self):
        sequence=playback.timeline([[0,'KP',32],[4_000_000,'KR',32]],
                                   [500_000,1_100_000,4_000_000])
        self.assertEqual(playback.route_directions(sequence,[[5,0],[6,0],[7,0]]),
                         [(32,.6),(32,2.),None])

    def test_damage_badge_keeps_digits(self):
        from PIL import Image
        import tower
        im=Image.new('RGB',(1853,1048))
        for text,score,expected in [('ODPS',88,True),('0 DPS',72,True),('0 DPS',23,False),
                                    ('10 DPS',95,False),('100 DPS',94,False),('DPS',99,False)]:
            with patch.object(tower,'read_words',return_value=[(text,score,(0,0))]):
                self.assertEqual(tower.zero_dps(im),expected,text)

    def test_interruption_during_each_jump_releases_both_keys(self):
        for reason in ('stop','paused','skip_zone','focus'):
            for jump in (1,2):
                with self.subTest(reason=reason,jump=jump):
                    self.now=0
                    p=self.p
                    self.gate=playback.CombatWait(p)
                    self.jumps.clear()
                    def interrupt(rect):
                        if 57 in p.held and len(self.jumps)==jump-1:
                            if reason=='focus':raise RuntimeError('focus')
                            getattr(p,reason).set()
                    p.screen.check_focus=interrupt
                    if reason=='focus':
                        with self.assertRaisesRegex(RuntimeError,'focus'):self.feed(21)
                    else:
                        self.feed(21)
                        getattr(p,reason).clear()
                    self.assertEqual(p.held,[])
                    self.assertEqual(self.began,{})
                    self.assertEqual(len(self.jumps),jump)
                    self.assertLess(self.actions[-1][1],.5)
