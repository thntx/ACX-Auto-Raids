"""Offline simulations. No game window, OS input or paid interactions."""
import sys
import threading
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageDraw

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import labels
import recovery
from playback import Playback
from recovery import RaidRecovery, Stop
from victories import Victories,DailyChest,daily_chest_command
from zones import ClearGate


class Teams(unittest.TestCase):
    def test_positions(self):
        for slot in range(1,6):
            frame=Image.new('RGB',(927,1048),'#262626')
            y=450+48*(slot-1)
            draw=ImageDraw.Draw(frame)
            draw.rectangle((357,y-10,555,y+10),fill='#ae43fb')
            draw.ellipse((570,y-9,588,y+9),fill='#1fe622')
            picker=(lambda x,y:(x,y),('Close',595,408),None)
            with patch.object(labels,'_team_picker',return_value=picker):
                self.assertEqual(labels.team_control(frame,slot),('Equipped',579,y))
                self.assertIsNone(labels.team_control(frame,slot%5+1))

    def test_defaults_and_validation(self):
        r=RaidRecovery(SimpleNamespace(count=2),True)
        self.assertEqual((r.raid_slot,r.chest_slot,r.key_chest),(1,4,False))
        self.assertFalse(r.check_raid_key)
        for args in [(1,4,True,'yes'),(0,4,False),(1,6,False),(True,1,False),(1,4,'yes')]:
            with self.assertRaises(ValueError):r.configure(*args)

    def test_holiday_break(self):
        for first,reading,clear in ((True,(4,9,0),True),(False,(4,9,0),False),
                (True,(4,9,1),False),(True,(4,4,0),True),(False,(9,9,0),True)):
            gate=ClearGate('final',holiday_first=first)
            self.assertFalse(gate.observe(reading))
            self.assertEqual(gate.observe(reading),clear)

    def test_separate_daily_limit(self):
        t=[1700000000]
        v=Victories(holiday=True,clock=lambda:t[0])
        self.assertEqual(v.limit,25)
        for _ in range(25):
            v.new_raid()
            v.win()
        self.assertEqual(v.status()[0],25)
        t[0]+=86400
        self.assertEqual(v.status()[0],0)


class Loot(unittest.TestCase):
    def test_already_dismissed_result_never_clicks_retry_early(self):
        clock=[0.]
        def wait(seconds):clock[0]+=seconds
        frames=[]
        def frame(rect):
            frames.append(rect)
            return SimpleNamespace(size=(1292,678))
        stop=threading.Event()
        stop.wait=wait
        p=SimpleNamespace(count=2,delay=0,stop=stop,paused=threading.Event(),
                          screen=SimpleNamespace(frame=frame),rect=None,
                          checkpoint=lambda:None,show=lambda *_:None)
        r=RaidRecovery(p,True)
        with patch.multiple(recovery,time=SimpleNamespace(monotonic=lambda:clock[0]),
                reward_space=lambda _:None,reward_prompt=lambda _:False,
                inventory_panel=lambda _:None,team_panel=lambda _:False,
                team_tab=lambda _:False,confirm_retry=lambda _:None,
                retry_button=lambda *_:('Retry',300,420)):
            r.clear_reward()
        self.assertEqual(len(frames),2)

    def test_first_e_needs_no_frame(self):
        for slot in (1,4):
            sent=[]
            p=SimpleNamespace(index=4,routes=3,rect=None,held=[],button=lambda k,d:sent.append((k,d)),
                              screen=SimpleNamespace(check_focus=lambda rect:None))
            p.raid=RaidRecovery(p,True)
            p.raid.slot=slot
            if slot==1:
                with self.assertRaises(Stop):Playback.event(p,[0,'KP',18])
                self.assertFalse(sent)
            else:
                Playback.event(p,[0,'KP',18])
                Playback.event(p,[104915,'KR',18])
                self.assertEqual(sent,[(18,True),(18,False)])
                self.assertIsNotNone(p.raid.first_attempt_at)

    def simulate(self,*,enabled=True,key=True,check=True,attempt=True,late=False,manual=False,modal=False,
                 same=False,ambiguous=False,cancel=False,theme=None,path=None,free=False):
        now=0.
        state='result' if manual else 'reward'
        second_at=None
        log=[]
        held=[]
        def wait(seconds):
            nonlocal now
            now+=seconds
            self.assertLess(now,50)
            if cancel and 30 in held:stop.set()
        stop=threading.Event()
        stop.wait=wait
        def frame(rect):
            nonlocal state
            if state=='stale' and now-second_at>=3.2:state='result'
            return SimpleNamespace(kind=state,size=(927,1048))
        def click(rect,size,pt,allowed):
            nonlocal state
            self.assertTrue(allowed())
            self.assertFalse(held)
            log.append(state)
            self.assertIn(state,('reward','result','second','extra'))
            if state=='result':
                self.assertEqual(pt,(10,10))  # never close the panel via X
            else:
                state='world'
            return True
        def button(k,down):
            nonlocal state,second_at
            if not down:
                held.remove(k)
                return
            self.assertFalse(held)
            held.append(k)
            log.append(k)
            if k==35:state='items' if state=='world' else 'world'
            if k==30:
                self.assertEqual(state,'world')
                state='result' if modal=='during_move' else 'near'
            if k==18:
                self.assertEqual(state,'near')
                second_at=now
                state='extra' if modal=='extra' else 'result' if modal else 'second'
                if modal=='stale':state='stale'
        def checkpoint():
            if stop.is_set():raise Stop('Cancelled')
        p=SimpleNamespace(loop=True,stop=stop,delay=0,paused=threading.Event(),rect=None,
            held=held,button=button,show=lambda *_:None,checkpoint=checkpoint,
            wait_until=lambda until:wait(until-now),screen=SimpleNamespace(frame=frame,click=click))
        p.theme=theme
        p.count=3 if theme=='holiday' else 2
        r=RaidRecovery(p,True,path)
        r.configure(5 if same else 2,5,enabled,check)
        r.slot=r.chest_slot
        r.restore_pending=True
        r.first_attempt_at=(-60 if late else 0) if attempt else None
        def equip(slot):
            self.assertIn(state,('world','near','result'))
            log.append(('team',slot))
            r.slot=slot
            r.restore_pending=False
        r.equip=equip
        def rewards(im):return im.kind in ('reward','second')
        def win(im,reason):
            if reason=='completed' and im.kind in ('world','near','result','stale'):return ('Retry',25,24)
        def panel(im):return (1,1,512) if im.kind=='items' else None
        def items(im):
            self.assertTrue(check and not free)
            if not ambiguous and panel(im):return key
        with patch.multiple(recovery,time=SimpleNamespace(monotonic=lambda:now),
                read_inventory=items,inventory_panel=panel,reward_prompt=rewards,
                reward_space=lambda im:('Reward',10,10) if rewards(im) or im.kind=='result' else None,
                retry_button=win,confirm_retry=lambda im:None,team_panel=lambda im:False,
                team_tab=lambda im:False,read_hud=lambda im,**kw:None,
                result_choice=lambda im,reason:win(im,reason) if im.kind=='result' else None,
                key_results_close=lambda im:('Close',99,15) if im.kind=='extra' else None,
                dismiss_results=lambda im,reason:('Close',99,15) if im.kind=='result' else None):
            if cancel:
                with self.assertRaises(Stop):r.loot_result(True)
                self.assertFalse(held)
                self.assertNotIn(18,log)
                return
            self.assertTrue(r.loot_result(True))
            if r.key_attempted:r.try_key_chest()
            r.restore_combat()
            r.restore_combat()
        expected=['result' if manual else 'reward']
        if attempt and not manual and (free or (enabled and not late)):
            if not free and check:expected.extend([35,35])
            if free or not check or (key and not ambiguous):
                expected.append(30)
                if modal!='during_move':
                    expected.extend([18,'extra' if modal=='extra' else 'result' if modal else 'second'])
        if not same:expected.append(('team',r.raid_slot))
        self.assertEqual(log,expected)
        self.assertEqual(r.victories.status()[0],1)
        self.assertFalse(held)
        self.assertFalse(r.restore_pending)

    def test_optional_inventory_check(self):
        for present in (False,True):
            self.simulate(check=False,key=present)
        self.simulate(check=False,ambiguous=True)
        self.simulate(check=False,enabled=False)
        self.simulate(check=False,late=True)
        self.simulate(check=False,modal='during_move')
        self.simulate(check=False,manual=True)
        self.simulate(check=False,cancel=True)

    def test_only_one_paid_action(self):
        self.simulate()
        self.simulate(modal=True)
        self.simulate(modal='stale')
        self.simulate(modal='extra')
        self.simulate(same=True)
    def test_skip(self):
        self.simulate(key=False)
        self.simulate(enabled=False)
        self.simulate(attempt=False)
        self.simulate(late=True)
        self.simulate(manual=True)
        self.simulate(modal='during_move')
        self.simulate(ambiguous=True)
    def test_stop_releases_a(self):
        self.simulate(cancel=True)


    def test_daily_chest_shared_across_profiles_but_separate_per_theme(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'wins.json'
            self.simulate(theme='marine',path=path,enabled=False,manual=True)
            self.simulate(theme='marine',path=path,enabled=False,modal='during_move',free=True)
            self.simulate(theme='marine',path=path,key=False,enabled=False,free=True)
            self.simulate(theme='marine',path=path,enabled=False)
            self.simulate(theme='marine',path=path,enabled=True)
            self.simulate(theme='curse',path=path,key=False,free=True)
            self.simulate(theme='curse',path=path,key=False)
            self.simulate(theme='holiday',path=path,enabled=False,key=False,free=True)
            self.simulate(theme='holiday',path=path,enabled=False)
            self.simulate(theme='holiday',path=path,enabled=True)
            self.simulate(theme='desert',path=path,enabled=False,free=True)

    def test_daily_opt_out_does_not_change_paid_setting(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'wins.json'
            values=[]
            host=SimpleNamespace(busy=lambda:False,send=lambda **ev:values.append(ev))
            daily_chest_command(host,dict(theme='curse',action='read'),path)
            current=values[-1]['value']
            daily_chest_command(host,dict(theme='curse',action='toggle',**current),path)
            self.assertEqual(values[-1]['value']['status'],'skipped')
            self.simulate(theme='curse',path=path,enabled=False)
            self.simulate(theme='curse',path=path,enabled=True)
            self.simulate(theme='marine',path=path,enabled=False,late=True,free=True)

    def test_reset_at_nine_and_no_duplicate_attempt(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'wins.json'
            now=time.mktime((2026,12,17,8,59,59,0,0,-1))
            ch=DailyChest(path,'marine',lambda:now)
            day=ch.snapshot()['period']
            self.assertEqual(day,'2026-12-16')
            self.assertTrue(ch.toggle(day,'available'))
            self.assertFalse(ch.reserve(day))
            self.assertTrue(ch.toggle(day,'skipped'))
            self.assertTrue(ch.reserve(day))
            self.assertFalse(ch.toggle(day,'attempted'))
            self.assertFalse(ch.reserve(day))
            now+=1
            self.assertEqual(ch.snapshot()['status'],'available')
            self.assertFalse(ch.reserve(day))
            self.assertTrue(ch.reserve('2026-12-17'))
            self.assertFalse(ch.reserve('2026-12-17'))
            holiday=DailyChest(path,'holiday',lambda:now)
            self.assertTrue(holiday.reserve('2026-12-17'))
            self.assertFalse(holiday.reserve('2026-12-17'))
            with self.assertRaises(ValueError):DailyChest(path,'custom')
