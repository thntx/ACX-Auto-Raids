"""Regular small chests share a daily limit. Holiday still follows the game."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from auto_raid import DailyCycle
from card_session import Stop
from playback import Playback
from queue_progress import QueueProgress
from recovery import RaidRecovery,Returned
from victories import Victories


class RegularLimit(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'counts.json'

    def player(self,tasks=('regular','tower')):
        p=Playback(dict(mode='daily',theme='cycle',dailyRoutes={},token='test',
                        tasks=list(tasks),resumeQueue=True),Mock(),victories_path=self.path)
        p.checkpoint=Mock()
        p.show=Mock()
        p.screen=Mock()
        p.rect=(0,0,1200,810)
        return p

    def raid(self,remaining):
        p=self.player()
        p.loop=True
        p.theme='curse'
        p.count=3
        r=RaidRecovery(p,True,self.path)
        v=r.victories
        v.set_remaining(remaining,540,v.snapshot()['period'])
        r.find=Mock(return_value=('Retry',830,814))
        r.confirm_or_loaded=Mock()
        r.wait_start=Mock()
        return r

    def test_gold_retry_is_not_pressed_after_sixtieth_win(self):
        r=self.raid(1)
        order=[]
        r.restore_combat=lambda reason:order.append('restore')
        with patch('missions.return_lobby',side_effect=lambda *a:order.append('return')), \
                patch('missions.result_remaining',return_value=8):
            for _ in range(2):
                with self.assertRaises(Returned):
                    r.restart('completed')
        self.assertEqual(order,['restore','return']*2)
        self.assertEqual(r.victories.status()[0],60)
        self.assertEqual(r.find.call_count,2)
        r.confirm_or_loaded.assert_not_called()
        r.wait_start.assert_not_called()
        for theme in ('desert','ninja','marine','ants','curse'):
            self.assertTrue(Victories(self.path,holiday=True,theme=theme).regular_done)
        self.assertFalse(Victories(self.path,holiday=True,theme='holiday').regular_done)

    def test_loss_then_win_59_keeps_running(self):
        r=self.raid(2)
        with patch('missions.return_lobby') as leave,patch('missions.result_remaining',return_value=None):
            r.restart('timeout')
            self.assertEqual(r.victories.status()[0],58)
            r.restart('completed')
            self.assertEqual(r.victories.status()[0],59)
            leave.assert_not_called()
            self.assertEqual(r.wait_start.call_count,2)

    def test_zero_on_screen_ends_even_if_local_count_is_behind(self):
        r=self.raid(5)
        with patch('missions.return_lobby') as leave,patch('missions.result_remaining',return_value=0):
            with self.assertRaises(Returned):r.restart('completed')
            leave.assert_called_once()
            self.assertTrue(r.victories.regular_done)

    def test_skip_at_lobby_on_restart_then_park_only_at_end(self):
        self.raid(0)
        for tasks,expected in [(('regular','tower'),['tower','park']),(('regular',),['park'])]:
            p=self.player(tasks)
            cycle=DailyCycle(p)
            cycle.establish=Mock(return_value=(None,('lobby',None)))
            order=[]
            with patch('auto_raid.AutoRaid.travel') as travel, \
                    patch('auto_raid.Tower.run',side_effect=lambda:order.append('tower')), \
                    patch('missions.park',side_effect=lambda p:order.append('park')):
                cycle.run()
                travel.assert_not_called()
                self.assertEqual(order,expected)
                self.assertTrue(QueueProgress(p).finished)

    def test_open_result_returns_then_continues_queue(self):
        r=self.raid(1)
        p=self.player()
        p.daily_routes={'curse':[]}
        c=DailyCycle(p)
        c.establish=Mock(return_value=(None,('route','curse')))
        child=r.player
        child.raid=r
        child.restore_stage=lambda:r.restart('completed')
        child.release=Mock()
        child.end_zones=Mock()
        child.play=Mock()
        order=[]
        with patch('missions.route_player',return_value=child), \
                patch('missions.return_lobby',side_effect=lambda *a:order.append('return')), \
                patch('auto_raid.Tower.run',side_effect=lambda:order.append('tower')), \
                patch('missions.park',side_effect=lambda p:order.append('park')):
            c.run()
        child.play.assert_not_called()
        self.assertEqual(order,['return','tower','park'])

    def test_disconnect_restarts_same_task_without_advancing_or_counting(self):
        from recovery import RaidDisconnected
        p=self.player(('regular','tower'))
        p.daily_options['regular']['tier']=16
        cycle=DailyCycle(p)
        cycle.establish=Mock(return_value=(None,('lobby',None)))
        order=[]
        def start(raid,task):
            order.append((task,p.queue_progress.index,p.daily_options[task]['tier']))
            if len(order)==1:raise RaidDisconnected('disconnected')
        with patch('missions.run_raid',side_effect=start), \
                patch('auto_raid.Tower.run',side_effect=lambda:order.append('tower')), \
                patch('missions.park',side_effect=lambda p:order.append('park')):
            cycle.run()
        self.assertEqual(order,[('regular',0,16),('regular',0,16),'tower','park'])
        self.assertTrue(QueueProgress(p).finished)
        self.assertEqual(Victories(self.path,theme='curse').status()[0],0)

    def test_disconnect_retry_limit_and_wrong_activity_keep_queue_checkpoint(self):
        from recovery import RaidDisconnected
        for scene,tries in [(('lobby',None),3),(('raid_menu','holiday'),1)]:
            p=self.player()
            cycle=DailyCycle(p)
            cycle.establish=Mock(side_effect=[(None,('lobby',None))]+[(None,scene)]*3)
            with patch('missions.run_raid',side_effect=RaidDisconnected('lost')) as start, \
                    patch('auto_raid.Tower.run') as tower:
                with self.assertRaises(Stop):cycle.run()
                tower.assert_not_called()
            self.assertEqual(start.call_count,tries)
            self.assertEqual(QueueProgress(p).index,0)

    def test_day_rollover_does_not_import_previous_result(self):
        now=[time.mktime((2026,12,28,8,59,59,0,0,-1))]
        v=Victories(self.path,lambda:now[0],theme='desert')
        v.set_remaining(1,540,v.snapshot()['period'])
        v.win()
        self.assertTrue(v.regular_done)
        now[0]+=1
        self.assertFalse(v.regular_done)
        v.observe_remaining(0,result=True)
        self.assertEqual(v.snapshot()['remaining'],60)
        v.new_raid()
        v.win()
        self.assertEqual(v.snapshot()['remaining'],59)

    def test_historical_overrun_never_reopens_and_keeps_old_count(self):
        v=self.raid(0).victories
        data=json.loads(self.path.read_text())
        data[v.group]['count']=62
        self.path.write_text(json.dumps(data))
        v=Victories(self.path,theme='desert')
        v.observe_remaining(3)
        v.win()
        self.assertTrue(v.regular_done)
        self.assertEqual(v.status()[0],62)
        self.assertEqual(v.snapshot()['remaining'],0)

    def test_interrupted_retry_cancels_only_its_own_dialog(self):
        from labels import cancel_retry
        r=self.raid(0)
        r.wait_result=Mock(return_value='completed')
        r.restart=Mock(side_effect=Returned)
        with self.assertRaises(Returned):r.resume_confirmation()
        r.find.assert_called_once_with(cancel_retry,'Cancel on Retry Raid',8,True)
        r.restart.assert_called_once_with('completed',initial=True)
        r.wait_start.assert_not_called()
        with patch('labels.confirm_retry',return_value=None) as prompt, \
                patch('labels.result_bars',return_value=[(280,480,490,532)]), \
                patch('tower.lines',return_value=[('cancel',80,(385,506))]) as lines:
            self.assertIsNone(cancel_retry(None))
            prompt.return_value=('Confirm',680,506)
            self.assertEqual(cancel_retry(None),('Cancel',385,506))
            lines.return_value=[('return',92,(385,506))]
            self.assertIsNone(cancel_retry(None))

    def test_active_menu_is_closed_without_selecting_a_tier(self):
        from auto_raid import AutoRaid,Choice
        from missions import run_raid
        self.raid(0)
        p=self.player()
        flow=AutoRaid(p,False)
        flow.resume_menu=True
        menu=Choice((305,321),(520,142),None)
        flow.until=Mock(side_effect=[('frame',menu),('lobby',True)])
        flow.click=Mock()
        with patch('missions.enter') as start:
            run_raid(flow,'regular')
        start.assert_not_called()
        flow.click.assert_called_once_with('frame',menu.close)
