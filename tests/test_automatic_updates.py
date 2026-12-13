"""Test scheduled updates and restart decisions without networking or launching ACX."""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import updates


class Updates(unittest.TestCase):
    def setUp(self):
        self.send=Mock()
        self.up=updates.Updater(self.send)
        self.addCleanup(self.up.close)

    def test_interval_and_close(self):
        with patch.object(self.up,'request') as request:
            self.up.start('bad')
            self.assertEqual(self.up.timer.interval,900)
            request.assert_called_once_with('auto')
            timer=self.up.timer
            self.up.schedule(5)
            self.assertTrue(timer.finished.is_set())
            self.assertEqual(self.up.timer.interval,300)
            self.up.tick()
            self.assertEqual(request.call_count,2)
            self.up.close()
            self.assertTrue(self.up.timer.finished.is_set())
            self.up.tick()
            self.assertEqual(request.call_count,2)

    def test_background_install_once_and_keep_ready(self):
        with patch.object(updates,'latest',side_effect=['2.0.0','2.0.0',OSError(),'2.0.1']), \
             patch.object(updates,'install') as install:
            for expected in ['2.0.0','2.0.0','2.0.0','2.0.1']:
                self.up.request('auto').join(3)
                self.assertEqual(self.send.call_args.kwargs['ready'],expected)
            self.assertEqual([x.args[0] for x in install.call_args_list],['2.0.0','2.0.1'])
            self.assertFalse(self.up.restart)

    def test_failed_install_retried_and_no_overlapping_check(self):
        gate=threading.Event()
        def latest():
            gate.wait(2)
            return '2.0.0'
        with patch.object(updates,'latest',latest),patch.object(updates,'install',side_effect=[ValueError(),None]):
            worker=self.up.request('auto')
            self.assertIsNone(self.up.request('check'))
            gate.set()
            worker.join(3)
            self.assertIsNone(self.up.ready)
            self.up.request('auto').join(3)
            self.assertEqual(self.up.ready,'2.0.0')

    def test_restart_requires_ready_and_idle(self):
        host=SimpleNamespace(send=Mock(),busy=Mock(return_value=False),card_session=None)
        with tempfile.TemporaryDirectory() as d,patch.object(updates,'STORE',Path(d)),patch('subprocess.Popen') as spawn:
            self.assertFalse(self.up.prepare_restart(host))
            self.up.ready='2.0.0'
            self.assertFalse(self.up.prepare_restart(host))
            file=Path(d)/self.up.ready/'ACX Auto Raids.py'
            file.parent.mkdir()
            file.touch()
            host.busy.return_value=True
            self.assertFalse(self.up.prepare_restart(host))
            host.busy.return_value=False
            host.card_session=SimpleNamespace(thread=Mock(is_alive=lambda:True))
            self.assertFalse(self.up.prepare_restart(host))
            host.card_session=None
            self.up.relaunch()
            spawn.assert_not_called()
            self.assertTrue(self.up.prepare_restart(host))
            self.up.relaunch()
            self.assertEqual(spawn.call_args.args[0],[sys.executable,str(file)])
            with patch.object(sys,'frozen',True,create=True):
                self.up.relaunch()
                self.assertEqual(spawn.call_args.args[0],[sys.executable])
                self.assertEqual(spawn.call_args.kwargs['env']['PYINSTALLER_RESET_ENVIRONMENT'],'1')
