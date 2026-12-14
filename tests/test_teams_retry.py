"""Slow and intermittent reads of the Teams tab after an ignored click."""
from pathlib import Path
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import recovery
from recovery import RaidRecovery,Stop


class TeamRetry(unittest.TestCase):
    def run_picker(self,mode):
        now=0.
        view='tab'
        count=0
        clicks=[]
        def advance(seconds):
            nonlocal now
            now+=seconds
        def capture(_):
            nonlocal count,view
            advance(.375)
            if now>25:raise Stop('test stop')
            if mode=='late' and clicks==['tab'] and count>=4:view='equipped'
            if clicks==['tab']:count+=1
            kind='unknown' if count in (1,5,7) and view=='tab' else view
            return SimpleNamespace(kind=kind,size=(1633,1105))
        def click(rect,size,pt,allowed):
            nonlocal view
            if view=='tab' and clicks:
                self.assertEqual(pt,(274,1022))
                self.assertGreaterEqual(count,6)
            if not allowed():return False
            if view=='tab':
                self.assertEqual(pt,(274 if clicks else 227,1022))
                if clicks and mode!='blocked' and (mode!='delayed' or len(clicks)>=3):view='equipped'
                clicks.append('tab')
                if mode=='drift':
                    view='equipped'
                    raise recovery.ReleaseDrift('pointer moved')
                if mode=='focus':raise Stop('focus lost')
            else:
                self.assertEqual(view,'equipped')
                self.assertEqual(pt,(323,139))
                clicks.append('close')
                view='game'
            return True
        def tab(im,*,retry=False):
            return ('Teams',274 if retry else 227,1022) if im.kind=='tab' else None
        def row(im,n):
            if im.kind=='equipped':
                if n=='close':return ('Close',323,139)
                self.assertEqual(n,4)
                return ('Equipped',290,600)
        p=SimpleNamespace(delay=0,stop=threading.Event(),paused=threading.Event(),loop=True,
            held=[],rect=[0,0,0,1633,1105],screen=SimpleNamespace(frame=capture,click=click),
            checkpoint=lambda:None,show=lambda *_:None,button=lambda *_:self.fail('unexpected key'))
        p.stop.wait=advance
        raid=RaidRecovery(p,True)
        with patch.multiple(recovery,time=SimpleNamespace(monotonic=lambda:now),team_tab=tab,
                            team_control=row,team_panel=lambda im:im.kind=='equipped',
                            read_hud=lambda im,**kw:(1,1,0) if im.kind=='game' else None):
            if mode=='blocked':
                with self.assertRaises(Stop):raid.equip(4)
                self.assertIsNone(raid.slot)
            else:
                raid.equip(4)
                self.assertEqual(raid.slot,4)
        return clicks

    def test_interrupted_tab_streak_can_recover(self):
        self.assertEqual(self.run_picker('normal'),['tab','tab','close'])

    def test_picker_opened_while_waiting_cancels_the_retry(self):
        self.assertEqual(self.run_picker('late'),['tab','close'])

    def test_three_misses_recover_and_open_picker(self):
        self.assertEqual(self.run_picker('delayed'),['tab']*4+['close'])

    def test_release_drift_inspects_the_open_picker_before_retrying(self):
        self.assertEqual(self.run_picker('drift'),['tab','close'])

    def test_lost_focus_is_never_retried(self):
        with self.assertRaisesRegex(Stop,'focus lost'):self.run_picker('focus')

    def test_persistent_misses_never_send_chest_key(self):
        actions=self.run_picker('blocked')
        self.assertEqual(len(actions),4)
        self.assertEqual(set(actions),{'tab'})
