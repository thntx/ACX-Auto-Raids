"""Simulate queue launches, including a running game-owned Auto Raid."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from auto_raid import AutoRaid, Choice, DailyCycle, Panel
from card_session import FocusLost, Stop
from playback import Playback
from queue_progress import QueueProgress


def player(**kwargs):
    msg = dict(mode='daily', theme='cycle', token='test', dailyMode='auto', dailyRoutes={},
               dailyRaids={'regular': {'tier': 16}, 'holiday': {'tier': 16}})
    p = Playback({**msg, **kwargs}, Mock())
    p.checkpoint = Mock()
    p.show = Mock()
    return p


class DailyModeTests(unittest.TestCase):
    def test_existing_settings_and_snapshot(self):
        self.assertEqual(Playback(dict(mode='daily', theme='cycle', token='test',
                                      dailyRoutes={}), Mock()).daily_mode, 'full')
        with self.assertRaises(ValueError):
            player(dailyMode='bad')
        options = dict(regular=dict(tier=12))
        p = player(dailyRoutes={'holiday': 'no recording required'}, dailyRaids=options)
        options['regular']['tier'] = 1
        self.assertEqual(p.daily_options['regular']['tier'], 12)
        self.assertEqual(p.daily_routes, {})

    def test_running_holiday_resumes_then_regular_tower_and_idle(self):
        with tempfile.TemporaryDirectory() as d:
            p = player(resumeQueue=True)
            p.victories_path = Path(d)/'wins.json'
            cycle = DailyCycle(p)
            cycle.establish = Mock(return_value=('image', ('running', None)))
            steps = []
            cycle.wait_for_result = Mock(side_effect=lambda: steps.append('result') or True)
            with patch('auto_raid.active_mission', return_value='holiday'), \
                    patch.object(AutoRaid, 'begin', lambda r: steps.append(r.name) or True), \
                    patch('auto_raid.Tower.run', lambda t: steps.append(t.budget)), \
                    patch('missions.park', side_effect=lambda p: steps.append('idle')), \
                    patch('missions.run_raid') as routes:
                cycle.run()
            routes.assert_not_called()
            self.assertEqual(steps, ['result', 'Raids', 'result', 3, 'idle'])
            self.assertTrue(QueueProgress(p).finished)

    def test_loot_before_open_for_both_and_auto_only(self):
        for holiday in (False, True):
            with self.subTest(holiday=holiday):
                p = player(teams={'chest': 'LOOT Plus'})
                flow = AutoRaid(p, holiday)
                panel = Panel(16, {}, (490,440), (.5,.5), 10, select=(410,440))
                log = Mock()
                flow.travel = log.travel
                flow.open_menu = log.menu
                log.menu.return_value = ('current', panel if holiday else Choice((340,230),(200,100),10))
                flow.click = log.click
                flow.until = Mock(return_value=('fresh', panel))
                flow.start_auto = log.start
                with patch('auto_raid.TeamSelector', return_value=log.picker) as picker:
                    self.assertTrue(flow.begin())
                picker.assert_called_once_with(p, 'LOOT Plus')
                self.assertEqual(log.mock_calls[:4], [call.travel(),call.picker.open_picker(flow.prompt),
                                                       call.picker.verify_team(),call.menu(flow.read_menu)])
                log.start.assert_called_once_with('fresh', panel)
                self.assertEqual(log.click.call_args_list, [] if holiday else [call('current',(340,230))])

    def test_open_menu_cannot_bypass_team_verification(self):
        p = player()
        r = AutoRaid(p,True)
        r.resume_menu = True
        r.until = Mock(side_effect=[('menu',(44,47)), ('lobby',True)])
        r.click = Mock()
        r.open_menu = Mock()
        with patch('auto_raid.TeamSelector') as selector:
            selector.return_value.verify_team.side_effect = Stop('unverified')
            with self.assertRaises(Stop):
                r.begin()
        r.click.assert_called_once_with('menu',(44,47))
        r.open_menu.assert_not_called()

    def test_empty_auto_does_not_wait_or_start_manual(self):
        p = player(tasks=['holiday'])
        c = DailyCycle(p)
        c.establish = Mock(return_value=('screen',('lobby',None)))
        c.wait_for_result = Mock()
        with patch.object(AutoRaid, 'begin',return_value=False),patch('missions.park'), \
                patch('missions.enter') as manual:
            c.run()
        c.wait_for_result.assert_not_called()
        manual.assert_not_called()

    def test_no_start_outside_tier_ceiling(self):
        r = AutoRaid(player(),True)
        r.click = Mock()
        for tier in (0,17):
            with self.assertRaises(Stop):
                r.select_tier('frame',Panel(tier,{},(11,12),(.5,.4),10))
        r.click.assert_not_called()

    def test_auto_does_not_forfeit_or_play_over_manual_match(self):
        c = DailyCycle(player())
        c.establish = Mock(return_value=('image',('route','holiday')))
        with patch.object(AutoRaid,'begin') as launch,patch('missions.run_raid') as manual:
            with self.assertRaises(Stop):c.run()
        launch.assert_not_called()
        manual.assert_not_called()

    def test_wait_rechecks_game_after_temporary_focus_change(self):
        p = player()
        p.rect = ['same',0,0,800,600]
        p.screen = Mock()
        p.screen.active.return_value = p.rect
        p.stop = Mock()
        p.stop.wait.return_value = p.stop.is_set.return_value = False
        c = DailyCycle(p)
        c.until = Mock(side_effect=[FocusLost('changed'),('fresh',('return',(120,320)))])
        c.click = Mock()
        c.after_results = Mock()
        self.assertTrue(c.wait_for_result())
        c.click.assert_called_once_with('fresh',(120,320))

    def test_obstacle_needs_stable_portal_and_one_attempt_only(self):
        p = player()
        p.button = Mock(side_effect=lambda k,d: (p.held.append if d else p.held.remove)(k))
        p.release = Mock(side_effect=p.held.clear)
        r = AutoRaid(p,True)
        r.approach_retried = False
        r.approach_offset = None
        r.wait = Mock()
        r.capture = Mock()
        r.prompt = Mock(return_value=True)
        with patch('auto_raid.lobby',return_value=True),patch('auto_raid.holiday_offset',side_effect=[None,-.08,-.08]):
            self.assertFalse(r.retry_holiday_entrance(None))
            self.assertFalse(r.retry_holiday_entrance(None))
            p.button.assert_not_called()
            self.assertTrue(r.retry_holiday_entrance(None))
            self.assertFalse(r.retry_holiday_entrance(None))
        self.assertEqual(p.button.call_args_list.count(call(57,True)),2)
        self.assertEqual(p.held,[])
