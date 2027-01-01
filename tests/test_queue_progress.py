"""Saved queue and result controls, without desktop input."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from auto_raid import DailyCycle
from labels import cooldown_return, retry_button
from missions import resolve_route, resume_screen, return_button
from playback import Playback
from queue_progress import QueueProgress
from recovery import RaidRecovery, Returned
from test_results import panel, word


class QueueTest(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)/'counts.json'
        self.player=self.new()
        self.player.checkpoint=Mock()

    def new(self,**flags):
        opts=dict(mode='daily',theme='cycle',token='test',dailyRoutes={},resumeQueue=True)
        p=Playback({**opts,**flags},Mock(),victories_path=self.path)
        p.daily_routes={'holiday':[], 'ninja':[], 'marine':[]}
        return p

    def test_explicit_run_and_edited_queue_have_independent_progress(self):
        q=QueueProgress(self.player)
        q.save(1,theme='ninja')
        one=self.new(singleTask=True,tasks=['holiday'])
        QueueProgress(one).save(1,finished=True)
        self.assertEqual(QueueProgress(one).index,0)
        self.assertEqual(QueueProgress(self.new(tasks=['tower','regular'])).index,0)
        self.assertEqual(QueueProgress(self.new(resumeQueue=False)).index,0)
        again=QueueProgress(self.player)
        self.assertEqual((again.index,again.theme),(1,'ninja'))
        self.assertEqual(resolve_route(again,'unknown'),(1,'ninja'))
        self.assertEqual(resolve_route(again,'holiday'),(0,'holiday'))
        self.assertEqual(resolve_route(again,'marine'),(1,'marine'))

    def test_open_regular_menu_resumes_right_task(self):
        cycle=DailyCycle(self.player)
        cycle.establish=Mock(return_value=(None,('raid_menu','regular')))
        with patch('missions.run_raid') as fresh, patch('auto_raid.Tower.run') as tower, \
                patch('missions.park'):
            cycle.run()
            self.assertEqual(fresh.call_count,1)
            flow,task=fresh.call_args.args
            self.assertTrue(flow.resume_menu)
            self.assertEqual(task,'regular')
            tower.assert_called_once()

    def test_in_game_skips_lobby_and_earlier_tasks(self):
        q=QueueProgress(self.player)
        q.save(1,theme='ninja')
        with patch('missions.read_hud',return_value=(6,7,5)):
            self.assertEqual(resume_screen(None,q),('route','regular'))
        cycle=DailyCycle(self.player)
        cycle.establish=Mock(return_value=(None,('route','regular')))
        with patch('missions.run_raid') as fresh, patch('missions.play_route') as play, \
                patch('missions.route_player',return_value='child') as make, \
                patch('auto_raid.Tower.run') as tower,patch('missions.park') as park:
            cycle.run()
            fresh.assert_not_called()
            make.assert_called_once_with(self.player,'regular','ninja')
            play.assert_called_once_with(self.player,'child',resume=True)
            tower.assert_called_once()
            park.assert_called_once()
            self.assertTrue(QueueProgress(self.player).finished)

    def test_live_tower_last_team_resumes_at_claim(self):
        QueueProgress(self.player).save(2,team=2)
        cycle=DailyCycle(self.player)
        cycle.establish=Mock(return_value=(None,('tower_live',None)))
        with patch('missions.run_raid') as fresh,patch('missions.park'), \
                patch('auto_raid.Tower.finish') as claim,patch('auto_raid.Tower.travel') as travel:
            cycle.run()
            fresh.assert_not_called()
            claim.assert_called_once()
            travel.assert_not_called()

    def test_counter_cannot_prevent_or_force_a_retry(self):
        p=self.player
        p.loop=True
        p.show=Mock()
        p.count=3
        p.theme='holiday'
        raid=RaidRecovery(p,True)
        raid.find=Mock(return_value=('Cooldown',435,730))
        raid.confirm_or_loaded=Mock()
        with patch('missions.return_lobby') as leave:
            self.assertRaises(Returned,raid.restart,'completed')
            leave.assert_called_once_with(p,'completed')
        raid.confirm_or_loaded.assert_not_called()

    def test_gray_countdown_in_panel_and_banner(self):
        banner=Image.new('RGB',(2401,1341),'#132433')
        ImageDraw.Draw(banner).rectangle((744,293,1011,335),fill='#fd1229')
        word(banner,'raidcompleted',1201,197,31)
        for im,box,left,right in [(panel(),(610,710,902,757),289,583),
                                  (banner,(1039,293,1306,335),744,1011)]:
            draw=ImageDraw.Draw(im)
            draw.rectangle(box,fill='#777777')
            draw.text((box[0]+83,box[1]+4),'12:54:27',fill='white')
            with patch('buffs.read_words',return_value=[('12:54:27',94,(90,30))]):
                self.assertIsNone(retry_button(im,'completed'))
                self.assertEqual(RaidRecovery.result_at(im)[0],'completed')
                x,y=return_button(im,'completed')
                self.assertTrue(left<x<right and box[1]<=y<=box[3])
            with patch('buffs.read_words',return_value=[('Retry',90,(100,35))]):
                self.assertIsNone(cooldown_return(im,'completed'))
            draw.rectangle(box,fill='#fdc120')
            with patch('buffs.read_words',return_value=[('12:54:27',94,(90,30))]):
                self.assertIsNone(cooldown_return(im,'completed'))
