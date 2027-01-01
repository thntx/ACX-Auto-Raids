"""Daily route handoff, launch settings and end-of-queue controls. No desktop."""
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch, call

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from auto_raid import DailyCycle, Choice, Panel
from daily_schedule import DailySchedule
from missions import options, park, run_raid, exact_tier, return_button
from playback import Playback
from tower import TeamSelector, remember_mount
from recovery import RaidRecovery, Returned


class DailyTests(unittest.TestCase):
    def test_preferences(self):
        for row in options(None).values():
            self.assertEqual(row,dict(tier=15,keyChest=False,checkRaidKey=False))
        self.assertEqual(options({'regular':dict(tier=12,keyChest=True)})['regular'],
                         dict(tier=12,keyChest=True,checkRaidKey=False))
        self.assertFalse(options({'regular':dict(checkRaidKey=True)})['regular']['checkRaidKey'])
        for bad in (dict(tier=0),dict(tier=True),dict(keyChest='yes'),dict(tier=3.5)):
            self.assertRaises(ValueError,options,dict(holiday=bad))

    def test_queue_returns_between_tasks_and_parks_once(self):
        player=Playback(dict(mode='daily',theme='cycle',token='test',dailyRoutes={}),Mock())
        player.checkpoint=Mock()
        cycle=DailyCycle(player)
        cycle.establish=Mock(return_value=(None,('lobby',None)))
        actions=[]
        with patch('missions.run_raid',side_effect=lambda f,k:actions.append(k)), \
                patch('auto_raid.Tower.run',side_effect=lambda:actions.append('tower')), \
                patch('missions.park',side_effect=lambda p:actions.append('idle')):
            cycle.run()
        self.assertEqual(actions,['holiday','regular','tower','idle'])

    def test_handoff_after_grace(self):
        with tempfile.TemporaryDirectory() as d:
            spec=DailySchedule(Path(d)/'daily',lambda path,s:path.write_text(s))
            spec.ready=True
            now=datetime(2026,12,28,9,5)
            self.assertEqual(spec.minute,545)
            spec.configure(True,545,now.date())
            owner=SimpleNamespace(loop=True,structured=True,started=True,
                                  paused=threading.Event(),stop=threading.Event())
            host=Mock(player=owner,card_session=None,choosing=False)
            host.busy.return_value=True
            self.assertFalse(spec.tick(host,lambda:True,now=now,clock=lambda:1))
            self.assertTrue(owner.return_after_raid)
            host.busy.return_value=False
            self.assertTrue(spec.tick(host,lambda:True,now=now+timedelta(minutes=8),clock=lambda:500))
            self.assertFalse(spec.tick(host,lambda:True,now=now+timedelta(minutes=9),clock=lambda:560))
            host.send.assert_called_once_with(kind='dailyStart')

    def test_active_room_is_not_a_chest_even_with_a_yellow_background(self):
        raid=RaidRecovery(SimpleNamespace(count=3,theme='ninja'),True)
        raid.find=Mock()
        with patch('recovery.banner_hint',return_value=True):
            self.assertIsNone(raid.resolve_banner(None,(7,7,10)))
            raid.find.assert_not_called()
            raid.resolve_banner(None,(1,1,0))
            raid.find.assert_called_once()

    def test_return_needs_result_and_is_left_of_retry(self):
        frame=SimpleNamespace(size=(1853,1048))
        with patch('missions.result_bars',return_value=[(333,806,648,857)]), \
                patch('missions.matches',return_value='return'), \
                patch('missions.retry_button',return_value=None) as verify:
            self.assertIsNone(return_button(frame,'completed'))
            verify.return_value=('Retry',832,832)
            self.assertEqual(return_button(frame,'completed'),(490,831))

    def test_local_count_does_not_stop_retries(self):
        for count,scheduled in ((24,False),(1,True),(5,False)):
            p=SimpleNamespace(count=3,theme='holiday',loop=True,delay=0,
                              show=Mock(),return_after_raid=scheduled,wait_until=Mock())
            raid=RaidRecovery(p,True)
            raid.victories.set_remaining(25-count,540,raid.victories.snapshot()['period'])
            raid.find=Mock()
            raid.confirm_or_loaded=Mock()
            raid.wait_start=Mock()
            with patch('missions.return_lobby') as leave:
                if scheduled:
                    self.assertRaises(Returned,raid.restart,'completed')
                    leave.assert_called_once_with(p,'completed')
                    raid.confirm_or_loaded.assert_not_called()
                    raid.wait_start.assert_not_called()
                else:
                    raid.restart('completed')
                    leave.assert_not_called()
                    raid.confirm_or_loaded.assert_called_once()

    def test_no_selection_after_scroll_does_not_launch(self):
        visible=Panel(0,{15:(200,250)},None,(.6,.5),42)
        selected=Panel(15,visible.rows,None,visible.scroll,42,select=(300,400))
        flow=Mock()
        flow.until.return_value=('new',selected)
        self.assertEqual(exact_tier(flow,'img',visible,15),('new',selected))
        flow.click.assert_called_once_with('img',(200,250))

    def test_right_raid_is_own_player_sharing_controls(self):
        flow=Mock(holiday=False)
        p=Playback(dict(mode='daily',theme='cycle',token='test',dailyRoutes={}),Mock())
        p.daily_options=options(dict(regular=dict(keyChest=True,tier=15)))
        p.daily_routes['ants']=['route']
        p.screen=Mock()
        p.rect=[0]*5
        flow.player=p
        flow.open_menu.return_value=('initial',Choice((99,56),(1,2),33))
        panel=Panel(15,{15:(21,22)},None,(.6,.5),33,select=(35,44))
        flow.until.return_value=('fresh',panel)
        child=Mock(parts=[dict(visualEnding=True)],delay=0)
        child.play.side_effect=Returned
        child.raid.victories.snapshot.return_value={'remaining':33}
        with patch('missions.enter') as start, patch('missions.TeamSelector'), \
                patch('missions.map_name',return_value='ants'),patch('playback.Playback',return_value=child) as ctor:
            run_raid(flow,'regular')
        flow.click.assert_called_once_with('initial',(99,56))
        start.assert_called_once_with(flow,'fresh',panel,'ants')
        msg=ctor.call_args.args[0]
        self.assertTrue(msg['keyChest'])
        self.assertFalse(msg['checkRaidKey'])
        self.assertEqual(msg['theme'],'ants')
        self.assertIs(child.stop,p.stop)
        self.assertIs(child.paused,p.paused)
        self.assertIsNone(p.screen.observer)

    def test_idle_only_after_travel(self):
        p=Mock(return_after_raid=False)
        with patch('missions.TeamSelector') as selector:
            f=selector.return_value
            f.until.return_value=('img',(40,50))
            park(p)
        selector.assert_called_once_with(p,'XP Genious')
        self.assertEqual(f.method_calls[-7:],[call.wait(10),call.until('Waiting for the lobby',
            __import__('tower').lobby,seconds=85),call.hold(20),call.hold(34),
            call.hold(57,5),call.wait(15),call.wait(3)])

    def test_idle_preserves_active_auto(self):
        for state in ('on','off'):
            p=Mock(return_after_raid=False)
            with patch('missions.TeamSelector') as selector,patch('missions.auto_sword',return_value=state):
                f=selector.return_value
                f.until.return_value=('img',(40,50))
                park(p)
                self.assertEqual(call.hold(20) in f.method_calls,state=='off')
                self.assertIn(call.hold(34),f.method_calls)

    def test_mount_is_owned_once_in_same_game_even_after_acx_restart(self):
        for window, state, expected in [('a','on',1),('a',None,1),('a','off',0),('b','on',0)]:
            with self.subTest(window=window, state=state), tempfile.TemporaryDirectory() as d:
                path=Path(d)/'wins.json'
                remember_mount(Mock(victories_path=path,rect=['a',1,2,3,4]))
                flow=TeamSelector(Mock(victories_path=path,rect=[window,2,3,4,5]),'test')
                flow.hold,flow.wait,flow.capture=Mock(),Mock(),Mock()
                with patch('tower.mount_state',return_value=state):
                    self.assertFalse(flow.before_travel())
                    self.assertFalse(flow.before_travel())
                self.assertEqual(flow.hold.call_args_list,[call(34)]*expected)

    def test_never_take_ownership_of_manual_mount(self):
        with tempfile.TemporaryDirectory() as d:
            p=Mock(return_after_raid=False,victories_path=Path(d)/'wins.json',rect=['a',1,2,3,4])
            with patch('missions.TeamSelector') as selector,patch('missions.mount_state',return_value='on'):
                f=selector.return_value
                f.until.return_value=('img',(40,50))
                park(p)
                self.assertNotIn(call.hold(34),f.method_calls)
            flow=TeamSelector(p,'test')
            flow.hold=Mock()
            self.assertTrue(flow.before_travel(True))
            flow.hold.assert_not_called()

    def test_dismount_from_open_map_goes_to_lobby_first(self):
        with tempfile.TemporaryDirectory() as d:
            p=Mock(victories_path=Path(d)/'wins.json',rect=['a',1,2,3,4])
            remember_mount(p)
            flow=TeamSelector(p,'test')
            flow.hold,flow.wait,flow.close_travel=Mock(),Mock(),Mock()
            flow.capture=Mock(return_value='map')
            flow.until=Mock(return_value=('lobby',True))
            with patch('tower.mount_state',return_value='on') as state:
                self.assertFalse(flow.before_travel(True))
            flow.close_travel.assert_called_once_with('map')
            state.assert_called_once_with('lobby')
            flow.hold.assert_called_once_with(34)

    def test_idle_movement_and_release_on_interruption(self):
        for interrupt in (None,15,3):
            with self.subTest(interrupt=interrupt):
                p=Playback(dict(mode='daily',theme='cycle',token='test'),Mock())
                p.screen=Mock()
                p.rect=[0]*5
                p.checkpoint=Mock()
                sequence=[]
                def button(key,down):
                    (p.held.append if down else p.held.remove)(key)
                def wait(seconds):
                    sequence.append((seconds,p.held.copy()))
                    if seconds==interrupt:raise InterruptedError
                p.button=button
                with patch('missions.TeamSelector.until',return_value=('img',(40,50))), \
                     patch('missions.TeamSelector.open_picker'),patch('missions.TeamSelector.verify_team'), \
                     patch('missions.TeamSelector.click'),patch('missions.TeamSelector.wait',side_effect=wait):
                    if interrupt is None:park(p)
                    else:self.assertRaises(InterruptedError,park,p)
                expected=[(10,[]),(.15,[20]),(.15,[34]),(5,[57]),(15,[17,32]),(3,[17])]
                if interrupt==15:expected.pop()
                self.assertEqual(sequence[-len(expected):],expected)
                self.assertEqual(p.held,[])
