"""Simulate the Tower menu sequence without sending any real input."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from buffs import NAMES
from playback import Playback
from tower import Tower, Stop, named_team
import tower
from PIL import Image, ImageDraw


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
        self.claim = ('Claim', 490, 414)
        self.confirm = ('Confirm', 552, 399)
        self.back = ('Return', 503, 480)
        result = patch.object(tower, 'tower_result', side_effect=[self.claim, self.confirm, self.back])
        self.result = result.start()
        self.addCleanup(result.stop)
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

    def test_team_only_applies_to_one_run(self):
        self.assertEqual(self.route.team, 'Main DPS')
        msg = dict(mode='daily', theme='tower', token='test', order=NAMES, towerTeam='Sub DPS')
        sub = Tower(Playback(msg, lambda **kw: None))
        self.assertEqual(sub.team, 'Sub DPS')
        self.assertEqual(self.route.team, 'Main DPS')
        with self.assertRaises(ValueError):
            Playback(dict(msg, towerTeam='DPS'), lambda **kw: None)

    def test_matching_name_and_state_must_share_a_row(self):
        rows = [('maindps', 95, (130, 170)), ('subdps', 96, (130, 215))]
        with patch.object(tower, '_panel_edges', return_value=(200, 200, 100)), \
                patch.object(tower, 'team_panel', return_value=True), \
                patch.object(tower, 'lines', return_value=rows), \
                patch.object(tower, 'team_action', return_value=('Load', 250, 218)) as action:
            frame = self.player.screen.frame.return_value
            self.assertEqual(named_team(frame, 'Sub DPS'), ('Load', 250, 218))
            self.assertEqual(action.call_args.args[-1], 218.5)

    def test_select_by_name_then_wait_for_actual_floor(self):
        self.team_tab_point.side_effect = [(170, 550), (170, 550)]
        self.named_team.side_effect = [('Load', 600, 350), None, ('Equipped', 600, 350)]
        self.in_arena.side_effect = [False, False, True]
        self.route.run()
        self.assertEqual(self.actions, [
            (50, .15), (100, 150), (700, 300), (32, 3), (46, .15), (170, 550),
            (600, 350), (650, 90), (46, .15), (18, .15), (900, 540), (20, .15), (17, 2),
            (490, 414), (552, 399), (503, 480)])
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

    def test_many_floor_timers_then_claim_confirm_return(self):
        self.result.side_effect = [None]*500 + [self.claim, self.confirm, self.back]
        self.lobby.side_effect = [False, True]
        self.route.finish()
        self.assertGreater(self.now, 700)
        self.assertEqual(self.actions, [(490, 414), (552, 399), (503, 480)])

    def test_stale_visible_claim_after_confirmation_is_ignored(self):
        self.result.side_effect = [self.confirm, self.claim, self.confirm, self.claim, None, self.back]
        self.route.finish()
        self.assertEqual(self.actions, [(490, 414), (552, 399), (503, 480)])

    def test_missed_return_only_retries_the_claimed_result(self):
        self.result.side_effect = [self.back, self.back]
        self.lobby.side_effect = [False]*4 + [True]
        self.route.finish()
        self.assertEqual(self.actions, [(503, 480), (503, 480)])

    def test_never_use_left_return_if_claim_is_missing(self):
        self.result.side_effect = [self.claim] + [None]*130
        with self.assertRaisesRegex(Stop, 'Claiming'):
            self.route.finish()
        self.assertEqual(self.actions, [(490, 414)])

    def test_stop_while_waiting_does_not_send_input(self):
        self.result.side_effect = [None, Stop('Stopped')]
        with self.assertRaises(Stop):
            self.route.finish()
        self.assertEqual(self.actions, [])

    def test_stop_releases_direction(self):
        self.player.wait_until = Mock(side_effect=Stop('Stopped'))
        with self.assertRaises(Stop):
            self.route.hold(32, 3)
        self.assertFalse(self.player.held)


class TowerResultLayout(unittest.TestCase):
    def test_claim_tile_then_centred_return(self):
        frame = Image.new('RGB', (1853, 1048))
        draw = ImageDraw.Draw(frame)
        draw.rectangle((332, 806, 915, 857), fill='red')
        draw.rectangle((944, 806, 1527, 857), fill='yellow')
        with patch.object(tower, 'locate', side_effect=lambda _, word, area: {
                'elementaltower': (565, 383), 'return': (931, 833)}.get(word)), \
                patch.object(tower, 'matches', return_value=True):
            # Neither the red exit nor the yellow retry can trigger a claim.
            self.assertIsNone(tower.tower_result(frame))
            draw.rectangle((866, 665, 966, 765), fill='lime')
            name, x, y = tower.tower_result(frame)
            self.assertEqual(name, 'Claim')
            self.assertTrue(866 < x < 966 and 665 < y < 765)
            draw.rectangle((322, 650, 1550, 900), fill='black')
            draw.rectangle((639, 806, 1223, 857), fill='red')
            self.assertIsNone(tower.tower_result(frame))
            draw.line([(897, 699), (910, 710), (932, 685)], fill='lime', width=8)
            name, x, y = tower.tower_result(frame)
            self.assertEqual(name, 'Return')
            self.assertTrue(639 < x < 1223 and 806 < y < 857)

    def test_confirm_needs_rewards_heading_and_green_claim(self):
        frame = Image.new('RGB', (1853, 1048))
        draw = ImageDraw.Draw(frame)
        draw.rectangle((746, 675, 917, 717), fill='red')
        draw.rectangle((942, 676, 1101, 711), fill='lime')
        with patch.object(tower, 'locate', return_value=None) as header, \
                patch.object(tower, 'matches', return_value=True) as label:
            self.assertIsNone(tower.tower_result(frame))
            header.return_value = (927, 455)
            label.return_value = False
            self.assertIsNone(tower.tower_result(frame))
            label.return_value = True
            name, x, y = tower.tower_result(frame)
            self.assertEqual(name, 'Confirm')
            self.assertTrue(942 < x < 1101 and 676 < y < 711)
