"""Simulate normal-chest prompts, interruptions and result-screen resumes."""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import labels
import playback
import recovery
from buffs import NAMES
from recovery import RaidRecovery,Stop


class Prompt(unittest.TestCase):
    def test_require_the_whole_free_interaction(self):
        image=Image.new('RGB',(800,600))
        def marker(*lines):
            with patch('buffs.read_words',return_value=lines):
                return labels.normal_chest_prompt(image)
        prompt=('E Open Chest',92,(570,390))
        self.assertIsNotNone(marker(prompt))
        self.assertIsNotNone(marker(('Open Chest',93,(570,390)),('E',89,(442,390))))
        for text in ['E','Chest','Open Chest','E Open Key Chest','E Open Chest 1',
                     'Open Chest Shop','E Open Chest (Locked)','E Open Chest x1']:
            self.assertIsNone(marker((text,95,(570,390))))
        for extra in ['Key','1 Raid Key','Opening','Reward','Retry','E Open Chest']:
            self.assertIsNone(marker(prompt,(extra,91,(545,370))))
        self.assertIsNone(marker(('E Open Chest',30,(570,390))))


    def test_results_sidebar_only_allows_walking_and_rejects_key_prompts(self):
        image=Image.new('RGB',(800,600))
        side=[('Mounts Results',89,(90,150)),('Items',94,(48,90))]
        with patch('buffs.read_words',side_effect=[[],side]):
            self.assertEqual(labels.normal_chest_prompt(image,search=True),('Search',0,0))
        for text in ['E Open Key Chest','1 Raid Key','Reward','Opening','E Open Chest 1']:
            with patch('buffs.read_words',return_value=[(text,92,(90,90)),*side]):
                self.assertIsNone(labels.normal_chest_prompt(image,search=True))
        with patch('buffs.read_words',side_effect=[[],[('Forfeit',88,(80,120))]]):
            self.assertEqual(labels.normal_chest_prompt(image,search=True),('Unclear',0,0))


class Frame(str):
    size=(800,600)


class ChestTests(unittest.TestCase):
    def setUp(self):
        self.now=0.
        self.controls=[]
        self.holds=[]
        self.state=lambda:'closed' if self.now<40 else 'reward'
        self.on_tick=lambda:None
        self.slot=1
        self.p=p=SimpleNamespace(loop=True,count=3,delay=0,pause_count=0,held=[],rect=['client',0,0,800,600],
            stop=threading.Event(),paused=threading.Event(),skip_zone=threading.Event(),
            show=Mock(),button=self.press,checkpoint=Mock(),wait_until=lambda end:self.wait(end-self.now),
            screen=SimpleNamespace(frame=lambda _:Frame(self.state()),check_focus=Mock()))
        p.stop.wait=self.wait
        self.r=r=RaidRecovery(p,True)
        r.configure(1,4,False)
        def equip(slot):
            self.slot=slot
            r.slot=slot
            r.restore_pending=slot==4
        r.equip=Mock(side_effect=equip)
        r.clear_reward=Mock()
        r.try_key_chest=Mock()
        patcher=patch.multiple(recovery,raid_tiers=lambda im:set(),time=SimpleNamespace(monotonic=lambda:self.now),
            read_hud=lambda im,**kw:(1,1,0) if im!='unknown' else None,
            normal_chest_prompt=lambda im,search=False:('Search',0,0) if search and im=='field'
                else ('Closed',550 if im=='different' else 400,320)
                if im in ('closed','different','banner','result','reward','menu') else None,
            reward_prompt=lambda im:im=='reward',banner_hint=lambda im:im=='banner',
            team_tab=lambda im:False,team_panel=lambda im:im=='menu',inventory_panel=lambda im:False,
            confirm_retry=lambda im:None,timeout_choice=lambda im:None,
            retry_button=lambda im,reason:('Retry',425,155) if im=='result' and reason=='completed' else None,
            result_choice=lambda im,reason:None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def wait(self,t):
        self.now+=t
        self.assertLess(self.now,47)
        self.on_tick()

    def press(self,key,down):
        if down:
            self.assertFalse(self.p.held)
            self.p.held.append(key)
            self.controls.append((key,self.now))
        else:
            self.p.held.remove(key)
            self.holds.append((key,round(self.now-self.controls[-1][1],3)))

    def open(self,allow_retry=True):
        self.assertFalse(self.r.prepare_chest(allow_retry=allow_retry))
        self.assertEqual(self.slot,4)
        self.r.first_attempt_at=self.now
        self.assertTrue(self.r.loot_result(True))
        self.assertFalse(self.p.held)

    def test_full_legs_increase_until_reward_without_spending_keys(self):
        self.r.key_chest=True
        self.state=lambda:'closed' if len(self.holds)<10 else 'reward'
        self.open()
        self.assertEqual(self.holds,[(17,1),(18,.1),(31,2),(18,.1),(17,3),(18,.1),
                                    (31,4),(18,.1),(17,5),(18,.1)])
        self.assertGreaterEqual(self.controls[0][1],5)
        self.r.try_key_chest.assert_not_called()
        self.r.clear_reward.assert_called_once()

    def test_out_of_range_walks_both_directions_then_releases_before_e(self):
        self.r.key_chest=True
        self.state=lambda:'field' if len(self.holds)<5 else 'closed' if len(self.holds)==5 else 'reward'
        self.open()
        self.assertEqual(self.holds,[(17,1),(18,.1),(31,2),(18,.1),(17,3),(18,.1)])
        self.r.try_key_chest.assert_not_called()
        self.r.clear_reward.assert_called_once()

    def test_search_does_not_start_a_partial_leg(self):
        with patch.object(recovery,'CHEST_SEARCH_S',12):
            self.open()
        self.assertEqual(self.holds,[(17,1),(18,.1),(31,2),(18,.1)])

    def test_movement_does_not_authorise_blind_interaction(self):
        for state in ('key','unknown','menu','opening','banner','reward','result'):
            with self.subTest(state=state):
                self.now=0
                self.holds.clear()
                self.r.begin_loot()
                self.state=lambda:'field' if not self.holds else state if self.now<8 else 'reward'
                self.open()
                self.assertEqual(self.holds,[(17,1)])

    def test_search_releases_direction_on_pause(self):
        self.state=lambda:'reward' if self.holds else 'field'
        self.on_tick=lambda:self.p.paused.set() if self.p.held else self.p.paused.clear()
        self.open()
        self.assertEqual(self.holds,[(17,.04)])

    def test_delayed_reward_alone_does_not_authorise_movement(self):
        self.state=lambda:'unknown' if self.now<40 else 'reward'
        self.open()
        self.assertEqual(self.holds,[])
        self.r.clear_reward.assert_called_once()

    def test_no_retry_on_resume(self):
        self.open(False)
        self.assertFalse(self.controls)

    def test_ambiguity_or_an_animation_disarms_even_if_prompt_returns(self):
        for state in ('unknown','opening','different','key','banner','menu','reward','result'):
            with self.subTest(state=state):
                self.now=0
                self.r.begin_loot()
                self.state=lambda:state if 2<self.now<2.6 else 'closed' if self.now<7 else 'reward'
                self.open()
                self.assertFalse(self.controls)

    def test_reward_after_first_retry_stops_retries(self):
        self.state=lambda:'reward' if len(self.holds)>=2 else 'closed'
        self.open()
        self.assertEqual(self.holds,[(17,1),(18,.1)])

    def test_stop_pause_skip_move_or_focus_loss_releases_key(self):
        for action in ('stop','paused','skip_zone','window','focus'):
            with self.subTest(action=action):
                self.now=0
                self.holds.clear()
                self.r.begin_loot()
                p=self.p
                for flag in (p.stop,p.paused,p.skip_zone):flag.clear()
                def change():
                    if not p.held:return
                    if action=='window':p.rect[1]+=1
                    elif action=='focus':p.screen.check_focus.side_effect=Stop('focus')
                    else:getattr(p,action).set()
                self.state=lambda:'reward' if self.holds else 'closed'
                def tick():
                    if p.paused.is_set():p.paused.clear()
                    change()
                self.on_tick=tick
                if action in ('focus','stop'):
                    with self.assertRaises(Stop):self.open()
                else:self.open()
                self.assertEqual(self.holds,[(17,.04)])
                self.assertFalse(p.held)

    def test_result_before_or_after_equipping_vetoes_e(self):
        for state in ('banner','result','reward'):
            for after in (False,True):
                self.slot=1
                self.state=lambda:state if not after or self.slot==4 else 'closed'
                self.assertTrue(self.r.prepare_chest(allow_retry=True))
                self.assertTrue(self.r.restore_pending)
                self.assertIsNone(self.r.chest_anchor)
                self.assertFalse(self.controls)

    def test_confirmed_reward_skips_opening_even_if_overlay_fades(self):
        p=self.p
        p.raid=self.r
        p.last_movement=17
        self.r.slot=self.r.raid_slot
        self.r.restore_combat=Mock()
        self.r.prepare_chest=Mock(side_effect=AssertionError('would replay E'))
        with patch.object(playback,'time',SimpleNamespace(monotonic=lambda:self.now)):
            self.assertTrue(playback.Playback.chest_step(p,opening=True,claimed=True))
        self.r.restore_combat.assert_called_once()
        self.assertTrue(self.r.restore_pending)
        self.assertFalse(self.controls)

    def test_reject_legacy_chest_movement_before_sending_input(self):
        empty=dict(events=[],duration=0,cards=False)
        chest=dict(empty,events=[[0,'KP',30],[428210,'KR',30],[528210,'KP',17],
            [1141088,'KR',17],[1141088,'KP',18],[1246003,'KR',18]],duration=1246003)
        msg=dict(theme='marine',mode='standard',token='test',order=NAMES,
            structured=True,guard=True,loop=False,parts=[empty]*4+[chest,dict(empty,visualEnding=True)])
        with self.assertRaisesRegex(ValueError,'single E press'):
            playback.Playback(msg,Mock())

    def marine_run(self,stage):
        empty=dict(events=[],duration=0,cards=False,points=None)
        boss=dict(empty,events=[[0,'KP',32],[3300000,'KR',32],[3400000,'KP',17],
            [4500000,'KR',17]],duration=4500000,bossClear=True)
        chest=dict(empty,events=[[0,'KP',18],[104915,'KR',18]],duration=104915)
        msg=dict(theme='marine',mode='standard',token='test',order=NAMES,
            structured=True,guard=True,loop=False,parts=[empty]*3+[boss,chest,dict(empty,visualEnding=True)])
        p=playback.Playback(msg,Mock())
        p.rect=self.p.rect
        p.held=self.p.held
        p.screen=self.p.screen
        def button(key,down):
            if key in (32,17):p.finish_boss.assert_not_called()
            if key==18:
                if stage=='boss':p.finish_boss.assert_called_once()
                self.assertEqual(self.slot,4)
            self.press(key,down)
        p.button=button
        p.stop.wait=self.wait
        p.show=Mock()
        p.finish_boss=Mock()
        p.raid=self.r
        self.r.player=p
        self.state=lambda:'result' if self.holds and self.holds[-1][0]==18 else 'closed'
        p.pending_stage=stage
        with patch.object(playback,'time',SimpleNamespace(monotonic=lambda:self.now)):
            p.play_runs()
        self.assertEqual(self.slot,1)
        self.assertEqual(len(chest['events']),2)
        self.assertFalse(p.held)

    def test_marine_approach_before_boss_wait_and_protected_e_after(self):
        self.marine_run('boss')
        self.assertEqual(self.holds,[(32,3.3),(17,1.1),(18,.105)])

    def test_marine_resume_at_chest_does_not_repeat_the_walk(self):
        self.marine_run('chest')
        self.assertEqual(self.holds,[(18,.105)])

    def test_real_route_boundary_searches_then_restores_raid(self):
        empty=dict(events=[],duration=0,cards=False)
        boss=dict(empty,events=[[0,'KP',17],[100000,'KR',17]],duration=100000,bossClear=True)
        chest=dict(empty,events=[[0,'KP',18],[104915,'KR',18]],duration=104915)
        msg=dict(theme='holiday',mode='holiday',token='test',order=NAMES,
                 structured=True,guard=True,loop=False,parts=[empty]*2+[boss,chest,dict(empty,visualEnding=True)])
        p=playback.Playback(msg,Mock())
        p.rect=self.p.rect
        p.held=self.p.held
        p.screen=self.p.screen
        p.button=self.press
        p.stop.wait=self.wait
        p.show=Mock()
        p.finish_boss=Mock()
        p.raid=self.r
        self.r.player=p
        self.state=lambda:'result' if len(self.holds)>=4 else 'closed'
        p.pending_stage='boss'
        with patch.object(playback,'time',SimpleNamespace(monotonic=lambda:self.now)):
            p.play_runs()
        self.assertEqual(self.holds,[(17,.1),(18,.105),(17,1),(18,.1)])
        self.assertEqual(self.slot,1)
        self.assertEqual(self.r.victories.status()[0],1)

    def test_f9_on_partial_then_confirmed_result_counts_once_across_processes(self):
        empty=dict(events=[],duration=0,cards=False)
        chest=dict(empty,events=[[0,'KP',18],[100000,'KR',18]],duration=100000)
        msg=dict(theme='holiday',mode='holiday',token='test',order=NAMES,
                 structured=True,guard=True,loop=True,parts=[empty]*3+[chest,dict(empty,visualEnding=True)])
        with tempfile.TemporaryDirectory() as directory:
            for initial,confirmed in [('banner',False),('banner',True),('result',True),('unknown',False)]:
                with self.subTest(initial=initial,confirmed=confirmed):
                    self.now=0
                    p=playback.Playback(msg,Mock(),victories_path=Path(directory)/'wins.json')
                    screen=Mock(size=(800,600),origin=(0,0))
                    screen.active.return_value=('test',0,0,800,600)
                    screen.frame=lambda _:'result' if confirmed and self.now>1.5 else initial
                    p.acquire_screen=Mock(return_value=screen)
                    p.release_screen=Mock()
                    p.show=Mock()
                    p.button=Mock()
                    p.stop.wait=self.wait
                    p.raid.equip=Mock(side_effect=Stop('interrupt after counting'))
                    p.play=Mock()
                    with patch.multiple(playback,time=SimpleNamespace(monotonic=lambda:self.now),
                            team_panel=lambda im:False,confirm_retry=lambda im:False,
                            read_hud=lambda *a,**kw:(1,1,0)):
                        p.run()
                    p.button.assert_not_called()
                    p.play.assert_not_called()
                    if confirmed:p.raid.equip.assert_called_once_with('Main DPS')
                    else:p.raid.equip.assert_not_called()
                    self.assertEqual(p.raid.victories.status()[0],int(confirmed or initial=='unknown'))
