"""The daily job uses local dates, independent of the game's 09:00 rollover."""
from datetime import date, datetime, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from daily_schedule import DailySchedule


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'daily-schedule.json'
        self.host = Mock(card_session=None, choosing=False)
        self.host.busy.return_value = False
        self.focus = Mock(return_value=True)
        self.t = 0
        self.start = datetime(2026, 12, 24, 8)
        self.reload()

    def reload(self):
        self.plan = DailySchedule(self.path, lambda p, s: p.write_text(s, encoding='utf-8'))
        self.plan.ready = True

    def check(self, now):
        self.t += 3
        return self.plan.tick(self.host, self.focus, now=now, clock=lambda: self.t)

    def test_calendar_and_restart(self):
        self.assertFalse(self.check(self.start))
        self.plan.configure(True, 480, self.start.date())
        self.reload()
        self.assertFalse(self.check(self.start - timedelta(days=1)))
        self.assertFalse(self.check(self.start - timedelta(seconds=1)))
        self.assertTrue(self.check(self.start))
        self.reload()
        self.assertFalse(self.check(self.start+timedelta(seconds=30)))
        self.plan.configure(False, 480, self.start.date())
        self.plan.configure(True, 481, self.start.date())
        self.assertFalse(self.check(self.start+timedelta(minutes=1)))
        self.assertFalse(self.check(self.start+timedelta(hours=1)))
        self.host.send.assert_called_once_with(kind='dailyStart')
        self.assertTrue(self.check(self.start+timedelta(days=1, minutes=1)))

    def test_waits_for_game_and_idle_player(self):
        self.plan.configure(True, 480, self.start.date())
        self.plan.ready = False
        self.assertFalse(self.check(self.start))
        self.plan.ready = True
        self.host.busy.return_value = True
        self.assertFalse(self.check(self.start))
        self.host.busy.return_value = False
        self.host.card_session = Mock()
        self.assertFalse(self.check(self.start))
        self.host.card_session = None
        self.focus.assert_not_called()
        self.focus.return_value = False
        self.assertFalse(self.check(self.start))
        self.focus.return_value = True
        self.assertTrue(self.check(self.start+timedelta(minutes=2)))
        self.assertFalse(self.check(self.start+timedelta(days=1, minutes=5)))

    def test_settings_are_local_and_invalid_file_is_inert(self):
        self.path.write_text('broken', encoding='utf-8')
        with patch('daily_schedule.diag.fault'):
            self.reload()
        self.assertTrue(self.plan.invalid)
        self.assertFalse(self.check(self.start))
        for value in (True, '08:00', -1, 1440):
            with self.assertRaises(ValueError):
                self.plan.configure(True, value)
        self.assertEqual(self.path.read_text(), 'broken')

    def test_failed_write_never_starts(self):
        self.plan.configure(True, 480, date(2026, 1, 1))
        self.plan.atomic = Mock(side_effect=OSError())
        with patch('daily_schedule.diag.fault'):
            self.assertFalse(self.check(self.start))
        self.host.send.assert_not_called()
        self.assertIsNone(self.plan.last)
