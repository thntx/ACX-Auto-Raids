"""Simulate the in-game Auto Raid panel without touching the desktop."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from auto_raid import AutoRaid, Choice, DailyCycle, Panel, Stop, auto_state


def panel(number, *, auto=None, rows=(), left=25):
    return Panel(number, {n: (620, n*10) for n in rows}, auto, (.72, .5), left)


class TierTests(unittest.TestCase):
    def setUp(self):
        self.p = Mock(tower_team='All', delay=0, rect=[1, 0, 0, 900, 600])
        self.raid = AutoRaid(self.p, True)
        self.time = 0
        self.raid.now = lambda: self.time
        self.raid.wait = self.wait
        self.raid.capture = Mock()
        self.raid.click = Mock(return_value=True)
        self.raid.panel = Mock()
        self.pressed = lambda: [c.args[1] for c in self.raid.click.call_args_list]

    def wait(self, seconds):
        self.time += seconds

    def test_descends_one_by_one_and_scrolls_for_hidden_rows(self):
        p17 = panel(17, rows=[16,17])
        p16 = panel(16, rows=[16,17])
        p15 = panel(15, rows=[14,15])
        p14 = panel(14, auto=(680,490))
        self.raid.panel.side_effect = [p16, panel(16, rows=[15,16]), p15, p14, p14]
        frame, picked = self.raid.select_tier(Mock(), p17)
        self.assertEqual(picked, p14)
        self.p.screen.scroll_at.assert_called_once_with(self.p.rect, (.72, .5), -2)
        self.assertEqual(self.pressed(), [(620,160),(620,150),(620,140)])
        with patch('auto_raid.auto_state', side_effect=[('preview',(550,520)), ('running', None)]):
            self.raid.start_auto(frame, picked)
        self.assertEqual(self.pressed()[-2:], [(680,490),(550,520)])

    def test_empty_and_locked_never_press_select_raid(self):
        zero = panel(14, auto=(680,490), left=0)
        self.assertEqual(self.raid.select_tier(Mock(),zero)[1].remaining, 0)
        with self.assertRaises(Stop):
            self.raid.start_auto(Mock(), zero)
        with self.assertRaises(Stop):
            self.raid.select_tier(Mock(), panel(1))
        self.assertFalse(self.pressed())

    def test_running_screen_is_never_a_click_target(self):
        with patch('auto_raid.locate', return_value=(400,30)), \
                patch('auto_raid.button', return_value=(400,450)) as find:
            self.assertEqual(auto_state(Mock()), ('running',None))
            self.assertEqual(find.call_count,1)
        with patch('auto_raid.auto_state', return_value=('running',None)):
            self.raid.start_auto(Mock(), panel(14,auto=(680,490)))
        self.assertEqual(self.pressed(), [(680,490)])

    def test_stop_overrides_every_other_control_without_a_heading(self):
        with patch('auto_raid.locate', return_value=None), \
                patch('auto_raid.button', return_value=(400,450)) as find:
            self.assertEqual(auto_state(Mock()), ('running', None))
            find.return_value = None
            self.assertIsNone(auto_state(Mock()))
            self.assertEqual(find.call_args_list[0].args[1:], ('red', 'stopautoraid'))
            self.assertFalse(any(c.args[1] == 'bright_green' for c in find.call_args_list))

    def test_back_to_raids_needs_a_result_even_with_obscured_heading(self):
        labels = set()
        def locate(frame, name, region):
            return (400, 30) if name in labels else None
        def bars(frame, colour, *args):
            return [(781, 916, 1072, 978)] if colour == 'blue' else []
        with patch('auto_raid.bars', side_effect=bars), patch('auto_raid.locate', side_effect=locate), \
                patch('auto_raid.matches', side_effect=lambda f, box, words: words == {'backtoraids'}):
            for labels in ({'autoraidresults'}, {'timeraiding', 'onlycompletedraidscount'}):
                self.assertEqual(auto_state(Mock()), ('return', (825, 947)))
            for labels in (set(), {'autoraid'}, {'timeraiding'}, {'onlycompletedraidscount'}):
                self.assertIsNone(auto_state(Mock()))
            labels = {'autoraidresults', 'stopautoraid'}
            self.assertEqual(auto_state(Mock()), ('running', None))

    def test_retry_uses_the_fresh_preview_only(self):
        def read(frame):
            if self.time >= 3:
                return ('running',None)
            return ('preview',(540 if self.time < 1 else 547,530))
        with patch('auto_raid.auto_state', side_effect=read):
            self.raid.start_auto(Mock(), panel(13,auto=(680,490)))
        self.assertEqual(self.pressed(), [(680,490),(540,530),(547,530)])

    def test_verify_loot_before_using_e(self):
        self.raid.open_picker = Mock()
        self.raid.verify_team = Mock(side_effect=Stop('no team'))
        self.raid.hold = Mock()
        with self.assertRaises(Stop):
            self.raid.open_menu(self.raid.panel)
        self.assertEqual(self.raid.team,'LOOT')
        self.raid.hold.assert_not_called()

    def test_limit_closes_menu_without_start(self):
        for holiday in (False, True):
            with self.subTest(holiday=holiday):
                empty = panel(17, left=0) if holiday else Choice((622,340),(780,122),0)
                empty.close = (780,122)
                self.raid.holiday = holiday
                self.raid.travel = Mock()
                self.raid.open_menu = Mock(return_value=(Mock(),empty))
                self.raid.start_auto = Mock()
                self.raid.click.reset_mock()
                with patch('auto_raid.lobby', return_value=True):
                    self.assertFalse(self.raid.begin())
                self.assertEqual(self.pressed(),[(780,122)])
                self.raid.start_auto.assert_not_called()

    def test_regular_menu_then_highest_available_tier(self):
        self.raid.holiday = False
        self.raid.travel = Mock()
        self.raid.open_menu = Mock(return_value=(Mock(), Choice((622,340),(780,122),60)))
        self.raid.start_auto = Mock()
        self.raid.panel.side_effect = [panel(14, rows=(13,14)), panel(13,auto=(680,490)),
                                       panel(13,auto=(680,490))]
        self.assertTrue(self.raid.begin())
        self.assertEqual(self.pressed(), [(622,340),(620,130)])
        self.assertEqual(self.raid.start_auto.call_args.args[1].selected,13)

    def test_holiday_corrects_only_with_visible_portal(self):
        self.raid.hold = Mock()
        with patch.object(self.raid,'prompt',side_effect=[False,True]), \
                patch('auto_raid.lobby',return_value=True), \
                patch('auto_raid.holiday_offset',return_value=-.25):
            self.raid.walk_to_holiday()
        self.assertEqual([c.args for c in self.raid.hold.call_args_list],
                         [(17,3.55),(31,.54),(30,.8),(17,.8)])
        self.raid.hold.reset_mock()
        with patch.object(self.raid,'prompt',return_value=False), \
                patch('auto_raid.lobby',return_value=True), \
                patch('auto_raid.holiday_offset',return_value=None):
            self.raid.walk_to_holiday()
        self.raid.hold.assert_called_once_with(17,3.55)


class CycleTests(unittest.TestCase):
    def setUp(self):
        self.player = Mock(tower_team='All', delay=0)
        self.cycle = DailyCycle(self.player)
        self.cycle.capture = Mock()
        self.cycle.wait = Mock()
        self.cycle.click = Mock(return_value=True)
        self.lobby = (Mock(), ('lobby', None))

    def test_no_movement_through_loading_and_rejoin(self):
        stages = [('running',None), None, ('running',None), None, ('return',(400,520))]
        with patch('auto_raid.auto_state',side_effect=stages), \
                patch('auto_raid.reconnect',return_value=None), \
                patch('auto_raid.lobby',return_value=True):
            self.assertTrue(self.cycle.wait_for_result())
        self.cycle.click.assert_called_once_with(self.cycle.capture.return_value, (400,520))
        self.player.button.assert_not_called()

    def test_disconnect_is_not_a_completion(self):
        with patch('auto_raid.auto_state',return_value=None), \
                patch('auto_raid.reconnect',return_value=(511,340)):
            self.assertFalse(self.cycle.wait_for_result())
        self.cycle.click.assert_not_called()

    def test_after_result_closes_only_exhausted_menu(self):
        for holiday in (False, True):
            with self.subTest(holiday=holiday):
                menu = panel(14, left=0) if holiday else Choice((622,340), (780,122), 0)
                menu.close = (780,122)
                frames = [Mock(), Mock(), Mock()]
                self.cycle.capture.side_effect = frames
                def read(queue, frame):
                    if queue.holiday == holiday:
                        if frame is frames[0]:
                            return Choice((622,340), (780,122), 1)
                        return menu
                with patch.object(AutoRaid, 'read_menu', read), \
                        patch.object(AutoRaid, 'click') as click, \
                        patch('auto_raid.lobby', side_effect=[False,False,True]):
                    self.cycle.after_results()
                click.assert_called_once_with(frames[1], menu.close)
                self.player.button.assert_not_called()

    def test_reconnect_returns_to_known_screen(self):
        with patch('auto_raid.cycle_screen',side_effect=[('reconnect',(510,330)),None,('lobby',None)]):
            frame, state = self.cycle.establish()
        self.assertEqual(state,('lobby',None))
        self.cycle.click.assert_called_once_with(frame,(510,330))

    def test_full_order_and_reconnect_only_revisits_affected_menu(self):
        events = []
        self.cycle.establish = Mock(return_value=self.lobby)
        self.cycle.wait_for_result = Mock(side_effect=[True,False])
        def begin(raid):
            events.append(raid.name)
            return len(events)<3
        with patch('auto_raid.AutoRaid.begin',begin), \
                patch('auto_raid.Tower.run',lambda tower: events.append(tower.budget)):
            self.cycle.run()
        self.assertEqual(events, ['Holiday Raid','Raids','Raids',3])

    def test_resume_regular_never_starts_another_auto(self):
        self.cycle.establish = Mock(return_value=(Mock(), ('running',None)))
        self.cycle.wait_for_result = Mock(return_value=True)
        with patch('auto_raid.active_mission',return_value='regular'), \
                patch('auto_raid.AutoRaid.begin') as start, patch('auto_raid.Tower.run') as tower:
            self.cycle.run()
        start.assert_not_called()
        tower.assert_called_once()

    def test_full_allowances_go_directly_to_tower_after_checks(self):
        self.cycle.establish = Mock(return_value=self.lobby)
        self.cycle.wait_for_result = Mock()
        with patch('auto_raid.AutoRaid.begin',return_value=False) as begin, \
                patch('auto_raid.Tower.run') as tower:
            self.cycle.run()
        self.assertEqual(begin.call_count,2)
        self.cycle.wait_for_result.assert_not_called()
        tower.assert_called_once()
