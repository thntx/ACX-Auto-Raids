"""Simulate the in-game Auto Raid panel without touching the desktop."""
from pathlib import Path
import sys
import unittest
from PIL import Image,ImageDraw
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from auto_raid import AutoRaid, Choice, DailyCycle, Panel, Stop, auto_state


def panel(number, *, auto=None, rows=(), left=25):
    return Panel(number, {n: (620, n*10) for n in rows}, auto, (.72, .5), left)


class TierTests(unittest.TestCase):
    def setUp(self):
        self.p = Mock(team_names={'chest':'LOOT','tower1':'Main DPS','tower2':'Sub DPS','tower3':'Infra DPS'},tower_team='All', delay=0, victories_path=None, rect=[1, 0, 0, 900, 600])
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

    def test_return_in_same_city_forces_new_spawn_before_walk(self):
        r=self.raid
        r.hold=Mock()
        r.prompt=Mock(return_value=True)
        r.walk_to_holiday=Mock()
        r.capture.side_effect=['map','city','planet','lobby','map','new_city','lobby','entry']
        with patch('auto_raid.city_button',return_value=(122,120)), \
             patch('auto_raid.city_action',side_effect=[('return',(450,480)), ('travel',(455,480))]), \
             patch('auto_raid.blue_planet',return_value=(120,200)), \
             patch('auto_raid.blue_planet_travel',return_value=(510,430)), \
             patch('auto_raid.lobby',side_effect=lambda f:f=='lobby'):
            r.travel()
        self.assertEqual(self.pressed(),[(122,120),(120,200),(510,430),(122,120),(455,480)])
        self.assertEqual([c.args for c in r.hold.call_args_list],[(50,),(50,)])
        r.walk_to_holiday.assert_called_once()

    def test_return_cannot_substitute_for_fresh_spawn(self):
        r=self.raid
        r.hold=Mock()
        r.walk_to_holiday=Mock()
        r.capture.return_value='map'
        with patch('auto_raid.city_button',return_value=(122,120)), \
             patch('auto_raid.city_action',return_value=('return',(450,480))), \
             patch('auto_raid.blue_planet',return_value=(120,200)), \
             patch('auto_raid.blue_planet_travel',return_value=(510,430)), \
             patch('auto_raid.lobby',return_value=True):
            with self.assertRaises(Stop):r.travel()
        self.assertNotIn((450,480),self.pressed())
        r.walk_to_holiday.assert_not_called()

    def test_from_another_world_retries_travel_directly(self):
        r=self.raid
        r.hold=Mock()
        r.prompt=Mock(return_value=True)
        r.walk_to_holiday=Mock()
        r.capture.side_effect=['map','city']+['pending']*5+['lobby']*2
        with patch('auto_raid.city_button',return_value=(122,120)), \
             patch('auto_raid.city_action',return_value=('travel',(450,480))), \
             patch('auto_raid.lobby',side_effect=lambda f:f=='lobby'):
            r.travel()
        self.assertEqual(self.pressed(),[(122,120),(450,480),(450,480)])
        r.walk_to_holiday.assert_called_once()

    def test_animated_caption_does_not_replace_bottom_travel(self):
        from auto_raid import city_action
        im=Image.new('RGB',(1853,1048),'#160e3a')
        ImageDraw.Draw(im).rectangle((951,798,1143,841),fill='#18b5ff')
        with patch('auto_raid.title_height',return_value=37), \
                patch('auto_raid.raid_portal',return_value=(1412,463)), \
                patch('auto_raid.lines',return_value=[('travel',95,(1091,695))]) as words:
            self.assertIsNone(city_action(im))
            words.return_value=[('travel',96,(1047,820))]
            self.assertEqual(city_action(im),('travel',(1047,820)))
            ImageDraw.Draw(im).rectangle((951,798,1143,841),fill='#160e3a')
            self.assertIsNone(city_action(im))

    def test_hand_over_travel_leaves_two_blue_edges_but_not_on_return(self):
        from auto_raid import city_action
        im=Image.new('RGB',(1853,1048),'#160e3a')
        draw=ImageDraw.Draw(im)
        for y,color in [(809,(86,214,255)),(821,(32,181,255)),(833,(17,143,221))]:
            draw.rectangle((951,y-4,1143,y+4),fill=color)
        draw.rectangle((990,803,1104,840),fill='white')
        with patch('auto_raid.title_height',return_value=37), \
                patch('auto_raid.raid_portal',return_value=(1412,463)), \
                patch('auto_raid.travel_close',return_value=(1786,133)) as close, \
                patch('auto_raid.lines',return_value=[]):
            name,(x,y)=city_action(im)
            self.assertEqual(name,'travel')
            self.assertTrue(960<x<990 and 817<y<825)
            close.return_value=None
            self.assertIsNone(city_action(im))
            close.return_value=(1786,133)
            draw.rectangle((951,798,1143,841),fill=(57,121,137))
            self.assertIsNone(city_action(im))

    def test_open_map_reuses_travel_without_toggling_m(self):
        r=self.raid
        r.resume_map=True
        r.hold=Mock()
        r.prompt=Mock(return_value=True)
        r.walk_to_holiday=Mock()
        r.capture.side_effect=['city']+['pending']*5+['lobby']*2
        with patch('auto_raid.city_action',side_effect=[('travel',(540,421)),None]), \
                patch('auto_raid.lobby',side_effect=lambda f:f=='lobby'), \
                patch('tower.travel_close') as close:
            r.travel()
        r.hold.assert_not_called()
        close.assert_not_called()
        self.assertEqual(self.pressed(),[(540,421)])
        r.walk_to_holiday.assert_called_once()

    def test_missed_travel_never_walks_or_closes_unknown_map(self):
        r=self.raid
        r.resume_map=True
        r.walk_to_holiday=Mock()
        r.capture.return_value='map'
        with patch('auto_raid.city_action',return_value=('travel',(540,421))), \
                patch('auto_raid.lobby',return_value=False),patch('tower.travel_close') as close:
            with self.assertRaises(Stop):r.travel()
        close.assert_not_called()
        r.walk_to_holiday.assert_not_called()
        self.assertTrue(len(self.pressed())>1)
        self.assertEqual(set(self.pressed()),{(540,421)})

    def test_reconnect_needs_both_labels_when_heading_offset(self):
        from auto_raid import reconnect
        frame=Image.new('RGB',(1853,1048),'#222222')
        ImageDraw.Draw(frame).rectangle((968,580,1190,645),fill='white')
        with patch('auto_raid.locate',return_value=(790,390)) as heading, \
                patch('auto_raid.title_height',return_value=0), \
                patch('auto_raid.read_words',return_value=[('Reconnect',91,(516,110))]) as words:
            self.assertEqual(reconnect(frame),(1072,613))
            words.return_value=[('Leave',95,(516,110))]
            self.assertIsNone(reconnect(frame))
            heading.return_value=None
            self.assertIsNone(reconnect(frame))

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

    def test_raid_entrance_keeps_active_team(self):
        for holiday in (True, False):
            with self.subTest(holiday=holiday):
                raid = AutoRaid(self.p, holiday)
                raid.open_picker = Mock()
                raid.verify_team = Mock()
                raid.hold = Mock()
                raid.until = Mock(return_value=(None, panel(4)))
                raid.open_menu(raid.panel)
                raid.open_picker.assert_not_called()
                raid.verify_team.assert_not_called()
                raid.hold.assert_called_once_with(18)
                self.assertEqual(raid.until.call_args_list[0].args[1], raid.prompt)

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
                with patch('auto_raid.lobby', return_value=True), patch('auto_raid.TeamSelector'):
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
        with patch('auto_raid.TeamSelector') as picker:
            self.assertTrue(self.raid.begin())
            picker.assert_called_once_with(self.p,'LOOT')
            picker.return_value.verify_team.assert_called_once()
        self.assertEqual(self.pressed(), [(622,340),(620,130)])
        self.assertEqual(self.raid.start_auto.call_args.args[1].selected,13)

    def test_walk_resamples_obscured_portal_then_stops_on_play(self):
        self.raid.hold=Mock()
        with patch.object(self.raid,'prompt',side_effect=[False,False,False,False,True]), \
                patch('auto_raid.lobby',return_value=True), \
                patch('auto_raid.holiday_offset',side_effect=[-.01,None,-.02,.01]):
            self.raid.walk_to_holiday()
        self.assertEqual([c.args for c in self.raid.hold.call_args_list],
                         [(17,3.55),(17,.50),(17,.50),(17,.50)])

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

    def test_ignored_back_click_retries_center_on_fresh_results_only(self):
        result = ('return', (825,947))
        def after(retry):
            self.assertFalse(retry('still-running'))
            self.assertTrue(retry('same-results'))
        self.cycle.after_results = after
        with patch('auto_raid.auto_state',side_effect=[result,('running',None),result]), \
                patch('auto_raid.bars',return_value=[(784,916,1068,980)]):
            self.assertTrue(self.cycle.wait_for_result())
        self.assertEqual([c.args[1] for c in self.cycle.click.call_args_list], [(825,947),(926,947)])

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
