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
    def test_map_shortcut_fallback_needs_travel_and_green_planet(self):
        frame=Image.new('RGB',(1800,1000))
        labels=[('travel',90,(65,300)),('store',80,(65,395))]
        with patch.object(tower,'lines',return_value=labels):
            self.assertIsNone(tower.travel_icon(frame))
            ImageDraw.Draw(frame).rectangle((42,250,92,280),fill='#00cc00')
            self.assertEqual(tower.travel_icon(frame),(65,264))
            labels.pop(0)
            self.assertIsNone(tower.travel_icon(frame))

    def test_map_close_ignores_other_dialogs_and_missing_cross(self):
        image=Image.new('RGB',(1800,1000))
        with patch.object(tower,'locate',return_value=(145,105)) as travel, \
             patch.object(tower,'city_button',return_value=None):
            self.assertIsNone(tower.travel_close(image))
            draw=ImageDraw.Draw(image)
            draw.line((1727,88,1743,104),fill='white',width=4)
            draw.line((1743,88,1727,104),fill='white',width=4)
            self.assertEqual(tower.travel_close(image),(1735,96))
            travel.return_value=None
            self.assertIsNone(tower.travel_close(image))

    def test_active_sword_does_not_toggle_off(self):
        frame=Image.new('RGB',(1800,1000))
        draw=ImageDraw.Draw(frame)
        draw.rectangle((1320,890,1360,930),fill=(27,29,30))
        draw.rectangle((1341,890,1360,930),fill=(65,75,76))
        draw.rectangle((1336,890,1344,930),fill=(106,129,135))
        with patch.object(tower,'lines',return_value=[('auto',95,(1340,960))]):
            self.assertTrue(tower.auto_disabled(frame))
            draw.rectangle((1341,890,1360,930),fill=(0,113,127))
            self.assertFalse(tower.auto_disabled(frame))

    def setUp(self):
        self.now = 0
        self.actions = []
        self.player = p = Playback(dict(mode='daily', theme='tower', token='test', order=NAMES, towerTeam='Main DPS'),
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
                     'named_team', 'picker_close', 'start_button', 'in_arena', 'team_panel',
                     'entry_menu', 'starting_place'):
            stub = patch.object(tower, name, return_value=None)
            setattr(self, name, stub.start())
            self.addCleanup(stub.stop)
        self.lobby.return_value = True
        self.starting_place.return_value = ('Lobby', None, None)
        self.entry_menu.return_value = ('Start', (900, 540), 3)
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

    def test_slow_first_read_does_not_close_travel(self):
        def detect(frame):
            self.now += 2
            return self.city_button(frame)

        self.city_button.side_effect = [None, (110, 125)]
        self.route.until('Finding Champion City', detect, retry=self.route.retry_key(self.lobby, 50))
        self.assertEqual(self.actions, [])
        self.assertEqual(self.player.screen.frame.call_count, 2)

    def test_champions_icon_fallback_after_missed_shortcut(self):
        self.team_tab_point.side_effect = [None]*13 + [(170, 550)]
        with patch.object(tower, 'champions_icon', return_value=(90, 269)):
            self.route.open_picker()
        self.assertEqual(self.actions, [(46, .15), (90, 269), (170, 550)])

    def test_lost_entrance_does_not_click_champions(self):
        self.team_tab_point.return_value = None
        self.tower_prompt.return_value = False
        with patch.object(tower, 'champions_icon', return_value=(90, 269)), \
                self.assertRaisesRegex(Stop, 'Opening Champions'):
            self.route.open_picker()
        self.assertEqual(self.actions, [(46, .15)])

    def test_missing_team_never_enters(self):
        with self.assertRaisesRegex(Stop, 'Main DPS'):
            self.route.run()
        self.assertLessEqual(self.player.screen.scroll_teams.call_count, 9)
        self.assertEqual(self.player.screen.scroll_teams.call_args_list[0].args[1], -15)
        self.assertNotIn((18, .15), self.actions)
        self.assertFalse(self.player.held)

    def test_loading_screen_does_not_trigger_movement(self):
        self.lobby.return_value = False
        self.tower_button.side_effect = [(700, 300)] + [None]*100
        with self.assertRaisesRegex(Stop, 'Travelling'):
            self.route.run()
        self.assertEqual(self.actions, [(50, .15), (100, 150), (700, 300)])

    def all_teams(self):
        p = Playback(dict(mode='daily', theme='tower', token='test', order=NAMES),
                     lambda **kw: None)
        p.screen = self.player.screen
        self.route = Tower(p)
        self.route.player = self.player
        self.route.now = lambda: self.now
        self.named_team.return_value = ('Equipped', 600, 350)
        self.result.side_effect = [self.claim, self.confirm, self.back]*3

    def test_full_rotation_uses_each_team_once(self):
        self.all_teams()
        self.route.run()
        self.assertEqual([c.args[1] for c in self.named_team.call_args_list], list(tower.TEAMS))
        self.assertEqual(self.actions.count((50, .15)), 3)
        self.assertEqual(self.actions.count((503, 480)), 3)
        self.assertEqual(self.route.budget, 0)
        self.assertFalse(self.player.held)

    def test_tired_after_entry_retries_e_without_travel(self):
        self.all_teams()
        self.entry_menu.side_effect = [('Swap', (940, 90), 2), ('Start', (900, 540), 2),
                                       ('Start', (900, 540), 1)]
        self.route.run()
        self.assertEqual([c.args[1] for c in self.named_team.call_args_list], list(tower.TEAMS))
        self.assertEqual(self.actions.count((940, 90)), 1)
        self.assertEqual(self.actions.count((18, .15)), 3)
        self.assertEqual(self.actions.count((32, 3)), 2)
        self.assertEqual(self.actions.count((900, 540)), 2)
        self.assertEqual(self.actions.count((503, 480)), 2)

    def test_begin_on_sub_dps_swap_uses_infra_then_main(self):
        self.all_teams()
        self.starting_place.return_value = ('Swap', (940, 90), 2)
        self.named_team.side_effect = [('Load', 500, 140), ('Equipped', 500, 200),
                                       ('Equipped', 500, 260), ('Equipped', 500, 140)]
        self.route.run()
        self.assertEqual(self.actions[0], (940, 90))
        self.assertEqual([c.args[1] for c in self.named_team.call_args_list][-2:], ['Infra DPS', 'Main DPS'])
        self.assertEqual(self.actions.count((50, .15)), 1)
        self.assertEqual(self.actions.count((18, .15)), 2)
        self.assertEqual(self.actions.count((503, 480)), 2)

    def test_claim_count_caps_rotation_and_zero_does_not_play(self):
        self.all_teams()
        self.starting_place.return_value = ('Empty', (940, 90), 0)
        self.route.run()
        self.assertFalse(self.actions)
        self.starting_place.return_value = ('Lobby', None, None)
        self.entry_menu.return_value = ('Start', (900, 540), 1)
        self.route.run()
        self.assertEqual(self.actions.count((503, 480)), 1)

    def test_no_infinite_swaps_or_start_when_all_teams_tired(self):
        self.all_teams()
        self.entry_menu.return_value = ('Swap', (940, 90), 2)
        with self.assertRaisesRegex(Stop, 'No eligible'):
            self.route.run()
        self.assertEqual(self.actions.count((940, 90)), 3)
        self.assertNotIn((900, 540), self.actions)
        self.assertEqual(self.actions.count((50, .15)), 1)
        self.assertFalse(self.player.held)

    def test_single_choice_skips_tired_team_and_scrolls(self):
        self.player.tower_team = 'Sub DPS'
        self.route = Tower(self.player)
        self.route.now = lambda: self.now
        self.starting_place.return_value = ('Entrance', None, None)
        self.named_team.side_effect = [('Equipped', 500, 200), None, None, None, None, None,
                                       ('Load', 510, 386), ('Equipped', 510, 386)]
        self.entry_menu.side_effect = [('Swap', (940, 90), 2), ('Start', (900, 540), 2)]
        self.route.run()
        self.assertEqual(self.named_team.call_args.args[1], 'Infra DPS')
        self.assertEqual(self.actions.count((503, 480)), 1)
        self.assertNotIn((50, .15), self.actions)
        self.assertIn(2, [c.args[1] for c in self.player.screen.scroll_teams.call_args_list])

    def test_generic_play_prompt_after_raids_still_travels_to_tower(self):
        self.route.from_raids = True
        self.starting_place.return_value = ('Entrance', None, None)
        self.named_team.return_value = ('Equipped', 600, 350)
        self.route.run()
        self.assertEqual(self.actions[:3], [(50,.15), (100,150), (700,300)])

    def test_results_wait_requires_same_window_and_fresh_result(self):
        self.player.screen.active.side_effect = [None, self.player.rect]
        self.result.side_effect = [tower.FocusLost(), None, self.back]
        with patch.object(self.player.stop, 'wait', return_value=False):
            self.route.finish()
        self.assertEqual(self.actions, [(503,480)])

    def test_results_wait_rejects_another_game_window(self):
        self.player.screen.active.return_value = (999,0,0,1000,600)
        self.result.side_effect = [tower.FocusLost(), self.back]
        with patch.object(self.player.stop, 'wait', return_value=False), self.assertRaises(Stop):
            self.route.finish()
        self.assertEqual(self.actions, [])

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


class TowerEntryLayout(unittest.TestCase):
    def test_hover_city_requires_travel_above_and_city_suffix(self):
        image = Image.new('RGB', (1853, 1048))
        heading = ('travel', 96, (149, 158))
        hover = ('champijpncitv', 45, (275, 281))
        with patch.object(tower, 'lines') as ocr:
            for label in (hover, ('championcity', 14, (275, 281)), ('champipncity', 81, (275, 281))):
                ocr.return_value = [heading, label]
                self.assertEqual(tower.city_button(image), (275, 281))
            for labels in ([hover], [heading, ('champions', 96, (275, 281))],
                           [heading, ('champipncity', 81, (275, 100))]):
                ocr.return_value = labels
                self.assertIsNone(tower.city_button(image))

    def test_tired_warning_and_cross_only_on_entry_menu(self):
        image = Image.new('RGB', (1000, 620))
        draw = ImageDraw.Draw(image)
        draw.rectangle((939, 61, 981, 103), fill='red')
        draw.line((952, 74, 968, 90), fill='white', width=3)
        draw.line((952, 90, 968, 74), fill='white', width=3)
        with patch.object(tower, 'locate', return_value=(140, 80)) as heading, \
                patch.object(tower, 'remaining_claims', return_value=2) as left, \
                patch.object(tower, 'lines', return_value=[('swaptiredchampions', 92, (820, 530))]) as words:
            self.assertEqual(tower.entry_menu(image), ('Swap', (960, 82), 2))
            left.return_value = 0
            self.assertEqual(tower.entry_menu(image)[0], 'Empty')
            left.return_value = 2
            words.return_value = [('tired', 98, (820, 530))]
            self.assertIsNone(tower.entry_menu(image))
            words.return_value = [('swaptiredchampions', 92, (820, 530))]
            heading.return_value = None
            self.assertIsNone(tower.entry_menu(image))

    def test_refill_timer_is_not_a_claim_count(self):
        image = Image.new('RGB', (945, 637))
        with patch.object(tower, 'read_words') as reader:
            reader.return_value = [('Refills in 1h 29m', 92, (10, 25))]
            self.assertIsNone(tower.remaining_claims(image))
            for text, count in (('3 claims left', 3), ('2 claims left', 2),
                                ('1 claim left', 1), ('0 claims left', 0), ('No claims left', 0)):
                reader.return_value = [(text, 95, (10, 10)), ('Refills in 1h', 92, (10, 25))]
                self.assertEqual(tower.remaining_claims(image), count)

    def test_hover_tooltip_recovers_missed_teams_click(self):
        frame = Image.new('RGB', (1000, 600))
        with patch.object(tower, 'team_tab', return_value=None), \
                patch.object(tower, 'team_panel', return_value=False) as panel, \
                patch.object(tower, 'bars', return_value=[(110, 475, 230, 501)]), \
                patch.object(tower, 'lines', return_value=[('saveyourteamsandswapbetweenthem', 93, (170, 451))]):
            self.assertEqual(tower.team_tab_point(frame), (145, 488))
            panel.return_value = True
            self.assertIsNone(tower.team_tab_point(frame))
