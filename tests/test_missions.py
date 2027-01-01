"""Offline simulations for the ordered queue, team profiles and positional cards."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from auto_raid import DailyCycle, task_queue
from buffs import inspect_cards, NAMES
from card_session import Stop
from playback import Playback
from tower import TEAM_DEFAULTS, team_code, team_preferences, rotation, named_team


NAMES_FOR_TEST = dict(raid='Heroes', chest='Finders', tower1='DPS 1', tower2='DPS 2', tower3='DPS 3')


def snapshot(**updates):
    msg = dict(mode='daily', theme='cycle', token='test', teams=NAMES_FOR_TEST)
    msg.update(updates)
    return Playback(msg, Mock())


class Missions(unittest.TestCase):
    def simulate(self, tasks, results=(), active=None):
        player = snapshot(tasks=tasks)
        tasks.reverse()  # Editing the library during a run must have no effect.
        events = []
        cycle = DailyCycle(player)
        cycle.establish = Mock(return_value=(None, ('running' if active else 'lobby', None)))
        cycle.wait_for_result = Mock(side_effect=results)
        player.checkpoint = Mock()
        def start(raid):
            events.append(raid.name)
            return True
        def tower(t):
            events.append((t.team, t.budget, t.from_raids))
        with patch('auto_raid.AutoRaid.begin', start), patch('auto_raid.Tower.run', tower), \
                patch('auto_raid.active_mission', return_value=active):
            cycle.run()
        return events, player.task_progress

    def test_requested_order_reconnect_and_repeat(self):
        plan = ['regular','holiday','tower','regular']
        events, progress = self.simulate(plan,[False,True,True,True])
        self.assertEqual(events, ['Raids','Raids','Holiday Raid',('DPS 1',3,True),'Raids'])
        self.assertEqual(progress,dict(index=3, total=4, id='regular'))

    def test_single_tower_works_before_raids(self):
        actions,_ = self.simulate(['tower2','holiday','tower3'], [True])
        self.assertEqual(actions,[('DPS 2',1,False),'Holiday Raid',('DPS 3',1,True)])

    def test_resume_matches_reordered_queue(self):
        events, _ = self.simulate(['regular','holiday','tower1'],[True],active='holiday')
        self.assertEqual(events,[('DPS 1',1,True)])
        with self.assertRaises(Stop):
            self.simulate(['regular'],[],active='holiday')

    def test_malformed_tasks_do_not_start_full_cycle(self):
        self.assertEqual(task_queue(None),('holiday','regular','tower'))
        for value in ([],['holiday']*33, [None], ['other'], ['tower0'], 'tower', [{}]):
            with self.assertRaises(ValueError):
                snapshot(tasks=value)

    def test_team_names_survive_named_chest_setup_and_no_entry_picker(self):
        empty=dict(events=[],duration=0,cards=False)
        chest=dict(empty,events=[[0,'KP',18],[100000,'KR',18]],duration=100000)
        for theme in ('desert','holiday'):
            p = snapshot(mode='holiday',theme=theme,structured=True,guard=True,
                         parts=[empty]*3+[chest,dict(empty,visualEnding=True)])
            self.assertEqual((p.raid.raid_slot,p.raid.chest_slot),('Heroes','Finders'))
            p.raid.equip=Mock()
            p.show=Mock(side_effect=Stop('route started'))
            with self.assertRaisesRegex(Stop,'route started'):p.play_runs()
            p.raid.equip.assert_not_called()

    def test_names_validation_and_digits(self):
        self.assertEqual(team_preferences(None),TEAM_DEFAULTS)
        self.assertNotEqual(team_code('DPS 1'),team_code('DPS 2'))
        self.assertEqual(team_code('Dañó 3'),'dano3')
        self.assertEqual(rotation('B',('A','B','C')),('B','C','A'))
        for patch_value in (dict(raid=' '),dict(chest=1),dict(tower1='sub-dps'),dict(raid='A'*43)):
            with self.assertRaises(ValueError):snapshot(teams=patch_value)
        with patch('tower._panel_edges',return_value=(400,320,100)), \
                patch('tower.team_panel',return_value=True), \
                patch('tower.lines',return_value=[('dps1',99,(90,100)),('dps2',85,(90,200))]), \
                patch('tower.team_action',side_effect=lambda f,r,y:y):
            self.assertEqual(named_team(Mock(),'DPS 2'),203.5)


class MiddleCard(unittest.TestCase):
    def test_position_only_across_sizes_no_text(self):
        for w,h in ((800,637),(1633,1105),(2401,1341),(3440,1350)):
            with self.subTest(width=w):
                image=Image.new('RGB',(w,h),'#241822')
                draw=ImageDraw.Draw(image)
                d=round(.35*min(h,.5625*w))
                for i in (-1,0,1):
                    x=w//2+round(i*1.14*d)
                    bottom=h//2+round(.69*d)
                    draw.rectangle((x-d//2,bottom-round(1.43*d),x+d//2,bottom),fill=(14,48,105))
                    draw.rectangle((x-d//4,bottom-round(1.22*d),x+d//4,bottom-d),fill='#ddd359')
                with patch('buffs.read_words',side_effect=AssertionError('unexpected OCR')):
                    for priority in (None, NAMES, NAMES[::-1], ['broken']):
                        row=inspect_cards(image,3,priority)
                        self.assertIsNotNone(row)
                        self.assertEqual(row['chosen'],1)
                        self.assertLessEqual(abs(row['cards'][1]['x']-w//2),4)
                        self.assertEqual(row['cards'][1]['y'],h//2)
                self.assertIsNone(inspect_cards(Image.new('RGB',(w,h)),3))

    def test_merged_three_card_bodies_use_heading_and_artwork(self):
        for width,height,bar in ((1292,678,37),(800,637,0),(2401,1341,0)):
            with self.subTest(width=width,height=height):
                im=Image.new('RGB',(width,height),'#141828')
                draw=ImageDraw.Draw(im)
                u=min(height-bar,width*.5625)
                mid=(height+bar)/2
                # A continuous navy region spans both gaps while hovering.
                draw.rectangle((width*.12,mid-.24*u,width*.88,mid+.26*u),fill=(14,48,105))
                with patch('buffs.offer_header',return_value=(mid,u)):
                    for n in (-1,1,0):
                        self.assertIsNone(inspect_cards(im,3))
                        x=width/2+n*.404*u
                        draw.rectangle((x-.09*u,mid-.2*u,x+.09*u,mid-.1*u),fill='#ddbe82')
                    row=inspect_cards(im,3)
                    self.assertEqual(row['chosen'],1)
                    self.assertLessEqual(abs(row['cards'][1]['x']-width/2),1)
                    self.assertEqual(row['cards'][1]['y'],height//2)
                with patch('buffs.offer_header',return_value=None):
                    self.assertIsNone(inspect_cards(im,3))

    def test_empty_blue_panels_are_not_an_offer(self):
        panels=[(130,330,430),(360,560,430),(590,790,430)]
        self.assertIsNone(inspect_cards(Image.new('RGB',(920,600),(14,48,105)),3,None,panels))


if __name__=='__main__':unittest.main()
