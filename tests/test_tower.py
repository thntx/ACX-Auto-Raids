"""Simulate the Tower menu sequence without sending any real input."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from buffs import NAMES
from playback import Playback
from tower import Tower, Stop
import tower


class TowerTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.actions = []
        self.player = p = Playback(dict(mode='daily', theme='tower', token='test', order=NAMES),
                                   lambda **kw: None)
        p.rect = [7, 0, 0, 1000, 600]
        p.screen = Mock()
        p.screen.frame.return_value.size = (1000, 600)
        p.show = Mock()
        p.button = self.button
        p.wait_until = self.advance
        p.screen.click.side_effect = self.click
        self.route = Tower(p)
        self.route.now = lambda: self.now
        for name in ('lobby', 'city_button', 'tower_button', 'tower_prompt', 'team_tab_point',
                     'named_team', 'picker_close', 'start_button', 'in_arena', 'team_panel'):
            stub = patch.object(tower, name, return_value=None)
            setattr(self, name, stub.start())
            self.addCleanup(stub.stop)
        self.lobby.return_value = True
        self.city_button.return_value = (100, 150)
        self.tower_button.return_value = (700, 300)
        self.tower_prompt.return_value = True
        self.team_tab_point.return_value = (170, 550)
        self.picker_close.return_value = (650, 90)
        self.start_button.return_value = (900, 540)
        self.in_arena.return_value = True
        self.team_panel.return_value = True

    def advance(self, end):
        self.now = end

    def button(self, key, down):
        if down:
            self.player.held.append(key)
            self.began = self.now
        else:
            self.actions.append((key, round(self.now-self.began, 3)))
            self.player.held.remove(key)

    def click(self, rect, size, point, allowed):
        self.assertTrue(allowed())
        self.actions.append(point)
        return True

    def test_select_by_name_then_wait_for_actual_floor(self):
        self.team_tab_point.side_effect = [(170, 550), (170, 550)]
        self.named_team.side_effect = [('Load', 600, 350), None, ('Equipped', 600, 350)]
        self.in_arena.side_effect = [False, False, True]
        self.route.run()
        self.assertEqual(self.actions, [
            (50, .15), (100, 150), (700, 300), (32, 3), (46, .15), (170, 550),
            (600, 350), (650, 90), (46, .15), (18, .15), (900, 540), (20, .15), (17, 2)])
        self.assertEqual(self.in_arena.call_count, 3)
        self.assertFalse(self.player.held)
        self.assertIsNone(self.player.raid)

    def test_already_equipped_and_first_city_click_missed(self):
        self.tower_button.side_effect = [None]*13 + [(700, 300)]
        self.named_team.return_value = ('Equipped', 600, 350)
        self.route.run()
        self.assertEqual(self.actions.count((100, 150)), 2)
        self.assertNotIn((600, 350), self.actions)

    def test_missing_team_never_enters(self):
        with self.assertRaisesRegex(Stop, 'Main DPS'):
            self.route.run()
        self.assertLessEqual(self.player.screen.scroll_teams.call_count, 9)
        self.assertEqual(self.player.screen.scroll_teams.call_args_list[0].args[1], -15)
        self.assertNotIn((18, .15), self.actions)
        self.assertFalse(self.player.held)

    def test_loading_screen_does_not_trigger_movement(self):
        self.lobby.side_effect = [True] + [False]*600
        self.tower_button.side_effect = [(700, 300)] + [None]*100
        with self.assertRaisesRegex(Stop, 'Travelling'):
            self.route.run()
        self.assertEqual(self.actions, [(50, .15), (100, 150), (700, 300)])

    def test_stop_releases_direction(self):
        self.player.wait_until = Mock(side_effect=Stop('Stopped'))
        with self.assertRaises(Stop):
            self.route.hold(32, 3)
        self.assertFalse(self.player.held)
