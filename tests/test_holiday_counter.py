"""Shared Holiday allowance across local saves, midnight and the daily reset."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from victories import Victories, holiday_command


def local(day,hour,minute=0,second=0):
    return time.mktime((2026,12,day,hour,minute,second,0,0,-1))


class DailyCounter(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'wins.json'
        self.now=local(14,15)

    def counter(self):
        return Victories(self.path,lambda:self.now,holiday=True)

    def test_reset_exactly_at_nine_and_duplicate_banner(self):
        v=self.counter()
        v.win()
        self.now=local(15,0)
        self.assertEqual(self.counter().status(),(1,32400,'09:00'))
        self.now=local(15,8,59,59)
        self.assertEqual(self.counter().status(),(1,1,'09:00'))
        self.now+=1
        self.assertEqual(v.snapshot()['remaining'],25)
        self.assertFalse(self.counter().win())
        v.new_raid()
        v.win()
        self.assertEqual(self.counter().snapshot()['remaining'],24)

    def test_edit_then_restart_keeps_custom_time_and_standard_count(self):
        normal=Victories(self.path,lambda:self.now)
        normal.win()
        v=self.counter()
        v.set_remaining(18,16*60+30,v.snapshot()['period'])
        self.assertEqual(self.counter().status(),(7,5400,'16:30'))
        self.assertEqual(Victories(self.path,lambda:self.now).status()[0],1)
        self.counter().win()
        self.assertEqual(self.counter().snapshot()['remaining'],17)
        self.now+=5400
        self.assertEqual(self.counter().status()[0],0)
        self.counter().new_raid()
        self.assertEqual(self.counter().reset,990)

    def test_legacy_morning_and_pending_result(self):
        self.now=local(14,7)
        self.path.write_text(json.dumps({'holiday':dict(period='2026-12-14',count=25,pending=True)}))
        os.utime(self.path,(self.now,self.now))
        v=self.counter()
        self.assertEqual(v.snapshot()['remaining'],0)
        v.set_remaining(18,540,'2026-12-13')
        self.assertFalse(self.counter().win())
        self.now=local(14,9)
        self.assertEqual(self.counter().snapshot()['remaining'],25)

    def test_invalid_or_expired_updates_do_not_write(self):
        v=self.counter()
        for r,t in ((True,540),(1.2,540),(26,540),(-1,540),(0,1440),(0,False),(1,-1)):
            with self.assertRaises(ValueError):v.set_remaining(r,t,v.snapshot()['period'])
        with self.assertRaises(ValueError):v.set_remaining(7,540,'2026-12-13')
        self.assertFalse(self.path.exists())

    def test_regular_maps_share_daily_limit_but_each_has_its_free_chest(self):
        from victories import DailyChest
        def balance(theme):
            return Victories(self.path,lambda:self.now,holiday=True,theme=theme)
        self.assertTrue(balance('desert').win())
        for theme in ('curse','marine','ants','ninja'):
            current=balance(theme)
            self.assertEqual(current.snapshot()['remaining'],59)
            chest=DailyChest(self.path,theme,lambda:self.now)
            self.assertTrue(chest.reserve(chest.snapshot()['period']))
            self.assertFalse(chest.reserve(chest.snapshot()['period']))
        self.assertEqual(self.counter().snapshot()['remaining'],25)

    def test_desert_keeps_an_independent_counter(self):
        host=Mock()
        host.busy.return_value=False
        holiday_command(host,dict(action='read',theme='desert'),self.path)
        before=host.send.call_args.kwargs['value']
        self.assertEqual(host.send.call_args.kwargs['theme'],'desert')
        holiday_command(host,dict(action='save',theme='desert',remaining=51,
                        reset=600,previous=[before['period'],60,540]),self.path)
        self.assertTrue(host.send.call_args.kwargs['saved'])
        normal=Victories(self.path,holiday=True)
        self.assertEqual(normal.snapshot()['remaining'],25)
        self.assertEqual(normal.reset,540)
        normal.win()
        desert=Victories(self.path,holiday=True,theme='desert')
        self.assertEqual(desert.reset,600)
        self.assertEqual(desert.snapshot()['remaining'],51)
        self.assertTrue(desert.win())
        self.assertEqual(Victories(self.path,holiday=True).snapshot()['remaining'],24)

    def test_shared_desktop_commands(self):
        host=Mock()
        host.busy.return_value=False
        holiday_command(host,{'action':'read'},self.path)
        before=host.send.call_args.kwargs['value']
        msg=dict(action='save',remaining=18,reset=540,previous=[before['period'],25,540])
        host.busy.return_value=True
        holiday_command(host,msg,self.path)
        self.assertFalse(self.path.exists())
        self.assertEqual(host.send.call_args.kwargs['error'],'busy')
        host.busy.return_value=False
        holiday_command(host,msg,self.path)
        self.assertTrue(host.send.call_args.kwargs['saved'])
        self.assertEqual(host.send.call_args.kwargs['value']['remaining'],18)
        holiday_command(host,msg,self.path)
        self.assertEqual(host.send.call_args.kwargs['error'],'stale')

    @unittest.skipUnless(hasattr(time,'tzset'),'TZ selection requires tzset')
    def test_daylight_saving(self):
        try:
            with patch.dict(os.environ,TZ='Europe/Madrid'):
                time.tzset()
                for month,day,hours in [(3,28,23),(10,24,25)]:
                    self.now=time.mktime((2026,month,day,9,0,0,0,0,-1))
                    self.assertEqual(self.counter().status(),(0,hours*3600,'09:00'))
        finally:
            time.tzset()
