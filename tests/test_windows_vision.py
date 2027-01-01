"""Simulate Windows capture without reading or controlling a desktop."""
import importlib.util
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image,ImageDraw

APP=Path(__file__).resolve().parents[1]/'app'
sys.path.insert(0,str(APP))
import playback
from buffs import NAMES,offer_header
from card_session import Stop


class WindowsVision(unittest.TestCase):
    def setUp(self):
        self.window=dict(Address=3,X=-1200,Y=22,Width=960,Height=540)
        self.native=SimpleNamespace(u=Mock(),active_window=lambda:self.window,
            cursor=Mock(),send=Mock(),press_at=Mock(),left_down=Mock(return_value=False),move_pointer=Mock(),game_under_pointer=Mock(return_value=True),
            physical_pixels=Mock(return_value=4),restore_pixels=Mock())
        self.native.u.GetSystemMetrics.side_effect={76:-1920,77:0,78:3840,79:1080}.__getitem__
        spec=importlib.util.spec_from_file_location('test_capture',APP/'win_capture.py')
        self.cap=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'win_native':self.native}):
            spec.loader.exec_module(self.cap)
        self.stop=threading.Event()
        self.stop.wait=Mock(return_value=False)
        self.desktop=self.cap.WindowsDesktop(self.stop)
        self.desktop.open()
        self.rect=list(self.desktop.active())
        self.addCleanup(self.desktop.close)
        self.uniform=Image.new('RGB',(960,540))
        self.game=self.uniform.copy()
        ImageDraw.Draw(self.game).rectangle((270,88,555,400),fill='blue')

    def test_playback_timer_scope(self):
        target=Mock()
        target.timeBeginPeriod.return_value=0
        with patch('ctypes.WinDLL',create=True,return_value=target):
            self.desktop.open(keyboard=False)
            target.timeBeginPeriod.assert_not_called()
            self.desktop.open(keyboard=True)
            self.desktop.open(keyboard=True)
            target.timeBeginPeriod.assert_called_once_with(1)
            self.desktop.close()
            self.desktop.close()
            target.timeEndPeriod.assert_called_once_with(1)

    def test_blank_then_valid_secondary_display(self):
        with patch.object(self.cap.ImageGrab,'grab',side_effect=[self.uniform,self.game]) as grab:
            self.assertEqual(self.desktop.frame(self.rect),self.game)
            args=[v.kwargs for v in grab.call_args_list]
            self.assertEqual([a['include_layered_windows'] for a in args],[True,False])
            for a in args:
                self.assertEqual(a['bbox'],(-1200,22,-240,562))
                self.assertTrue(a['all_screens'])
        self.assertFalse(self.desktop.layered)
        self.desktop.close()
        self.native.restore_pixels.assert_called_with(4)
        self.native.send.assert_not_called()

    def test_uniform_capture_is_not_a_reward_or_card(self):
        with patch.object(self.cap.ImageGrab,'grab',return_value=self.uniform), \
             patch.object(self.cap,'time',SimpleNamespace(monotonic=Mock(side_effect=[0.,4.]))):
            with self.assertRaisesRegex(Stop,'black or uniform'):
                self.desktop.frame(self.rect)
        self.assertFalse(offer_header(self.uniform))
        self.native.send.assert_not_called()

    def test_motion_worker_scopes_physical_pixels(self):
        with patch.object(self.desktop,'frame',return_value=self.game):
            self.assertIs(self.desktop.motion_frame(self.rect),self.game)
        self.assertEqual(self.native.physical_pixels.call_count,2)
        self.native.restore_pixels.assert_called_once_with(4)
        self.native.send.assert_not_called()

    def test_foreground_must_still_match(self):
        def changed(**kw):
            self.window['Address']=16
            return self.game
        with patch.object(self.cap.ImageGrab,'grab',side_effect=changed):
            with self.assertRaises(Stop):self.desktop.frame(self.rect)
        self.native.send.assert_not_called()

    def test_motion_spans_all_displays(self):
        for origin in [(-1920,0),(0,0),(0,-1080)]:
            for x,y in [(0,0),(3839,1079),(1163,504),(3136,685)]:
                pt=(x+origin[0],y+origin[1])
                a,b=self.cap.normalised_point(pt,origin,(3840,1080))
                self.assertEqual((a*3840//65536,b*1080//65536),(x,y))
        with self.assertRaises(Stop):
            self.cap.normalised_point((-1921,0),(-1920,0),(3840,1080))

    def test_card_retries_and_target_check(self):
        point=(410,250)
        screenpoint=(self.rect[1]+point[0],self.rect[2]+point[1])
        self.native.cursor.return_value=screenpoint
        self.native.cursor.side_effect=iter([(0,0)]+[screenpoint]*24)
        self.desktop.frame=Mock(return_value=self.game)
        def click(attempt):
            return self.desktop.click_card(self.rect,self.game.size,point,lambda:True,attempt)
        with patch('card_session.V',lambda sig,values:values):
            self.assertTrue(click(0))
            self.native.u.SetCursorPos.assert_called_once_with(*screenpoint)
            self.native.move_pointer.assert_not_called()
            self.assertTrue(click(1))
            self.native.u.SetCursorPos.assert_called_once_with(*screenpoint)
            self.native.move_pointer.assert_not_called()
            self.native.game_under_pointer.assert_called_with(self.rect[0],screenpoint)
            self.assertEqual([c.args for c in self.native.send.call_args_list],[(272,True),(272,False)]*2)
            self.native.press_at.assert_not_called()
            self.native.send.reset_mock()
            self.native.game_under_pointer.return_value=False
            with self.assertRaisesRegex(Stop,'covers the card'):click(2)
            self.assertIsNone(self.desktop.card_attempt)
            self.native.send.assert_not_called()
            self.assertFalse(self.desktop.pressed)

    def test_pause_cancels_card_press(self):
        self.native.cursor.return_value=(0,0)
        with patch('card_session.V',lambda sig,values:values):
            self.assertFalse(self.desktop.click_card(self.rect,self.game.size,(400,230),lambda:False,1))
        self.native.send.assert_not_called()
        self.assertIsNone(self.desktop.card_attempt)

    def test_windows_verified_advance_and_release(self):
        point=(480,155)
        screenpoint=(self.rect[1]+point[0],self.rect[2]+point[1])
        self.native.cursor.return_value=screenpoint
        self.desktop.frame=Mock(return_value=self.game)
        self.native.left_down.side_effect=[False,True,False]
        with patch('card_session.V',lambda sig,values:values):
            self.assertTrue(self.desktop.click(self.rect,self.game.size,point,lambda:True))
        absolute=self.cap.normalised_point(screenpoint,self.desktop.origin,self.desktop.size)
        self.native.move_pointer.assert_called_once_with(*absolute)
        self.native.press_at.assert_not_called()
        self.assertEqual([c.args for c in self.native.send.call_args_list],[(272,True),(272,False)])
        self.assertEqual(self.native.left_down.call_count,3)
        self.assertFalse(self.desktop.pressed)
        self.assertFalse(self.desktop.verified_click)

    def test_physical_retry_samples_on_mixed_dpi_desktop(self):
        self.desktop.size=(7280,1440)
        self.window.update(X=530,Y=45,Width=2401,Height=1341)
        rect=list(self.desktop.active())
        self.desktop.frame=Mock(return_value=Image.new('RGB',(2401,1341)))
        self.native.cursor.return_value=(1703,359)
        self.native.left_down.side_effect=[False,True,False]
        with patch('card_session.V',lambda sig,values:values),patch.object(self.cap.diag,'event') as log:
            self.assertTrue(self.desktop.click(rect,(2401,1341),(1173,314),lambda:True))
        samples=[row.kwargs for row in log.call_args_list if row.args[0]=='click.sample']
        self.assertEqual([s['phase'] for s in samples],['before','down','before_up','up'])
        self.assertTrue(all(s['point']==(1173,314) and s['accepted'] for s in samples))
        self.native.move_pointer.assert_called_once_with(*self.cap.normalised_point(
            (1703,359),(-1920,0),(7280,1440)))
        self.native.press_at.assert_not_called()
        self.assertEqual([c.args for c in self.native.send.call_args_list],[(272,True),(272,False)])

    def test_drift_at_down_or_release_does_not_leave_a_button_held(self):
        expected=(self.rect[1]+480,self.rect[2]+155)
        self.desktop.frame=Mock(return_value=self.game)
        for sample in (1,2,3,4):
            self.native.send.reset_mock()
            points=[expected]*5
            points[sample]=(expected[0]+87,expected[1])
            self.native.cursor.side_effect=points
            with patch('card_session.V',lambda sig,values:values),self.assertRaisesRegex(Stop,'pointer moved'):
                self.desktop.click(self.rect,self.game.size,(480,155),lambda:True)
            sent=[c.args for c in self.native.send.call_args_list]
            self.assertEqual(sent,[] if sample==1 else [(272,True),(272,False)])
            self.assertFalse(self.desktop.pressed)

    def test_teams_drift_in_1920_client_always_releases_the_mouse(self):
        from card_session import ReleaseDrift
        self.window.update(X=0,Y=0,Width=1920,Height=1009)
        rect=list(self.desktop.active())
        self.native.cursor.side_effect=[(317,918),(306,918),(306,918),(306,918),(329,920)]
        self.native.left_down.side_effect=[False,True]
        with patch('card_session.V',lambda sig,values:values),self.assertRaises(ReleaseDrift):
            self.desktop.click(rect,(1920,1009),(301,918),lambda:True)
        self.assertEqual([c.args for c in self.native.send.call_args_list],[(272,True),(272,False)])
        self.assertFalse(self.desktop.pressed)

    def test_changed_client_after_hover_cancels_the_press(self):
        pt=(self.rect[1]+480,self.rect[2]+155)
        self.desktop.frame=Mock(return_value=self.game)
        def shifted():
            self.window['X']+=34
            return pt
        self.native.cursor.side_effect=shifted
        with patch('card_session.V',lambda sig,values:values),self.assertRaises(Stop):
            self.desktop.click(self.rect,self.game.size,(480,155),lambda:True)
        self.native.send.assert_not_called()

    def test_windows_never_reads_another_frame_between_motion_and_press(self):
        from card_session import press_advance
        title=('Fight Boss',480,155)
        self.native.cursor.return_value=(self.rect[1]+480,self.rect[2]+155)
        self.desktop.frame=Mock(side_effect=AssertionError('unexpected hover capture'))
        with patch('card_session.V',lambda sig,values:values):
            self.assertTrue(press_advance(self.desktop,self.rect,self.game,title,lambda:True))
        self.native.move_pointer.assert_called_once()
        self.assertEqual([c.args for c in self.native.send.call_args_list],[(272,True),(272,False)])
        self.assertFalse(self.desktop.pressed)

    def test_no_button_press_on_overlay_or_already_held_mouse(self):
        self.native.cursor.return_value=(self.rect[1]+480,self.rect[2]+155)
        self.desktop.frame=Mock(return_value=self.game)
        with patch('card_session.V',lambda sig,values:values):
            for covered in [False,True]:
                self.native.game_under_pointer.return_value=not covered
                self.native.left_down.return_value=not covered
                with self.assertRaises(Stop):
                    self.desktop.click(self.rect,self.game.size,(480,155),lambda:True)
                self.native.press_at.assert_not_called()
                self.native.send.assert_not_called()

    def test_preview_has_no_input(self):
        rows=dict(chosen=1,cards=[dict(name='Second Wind',width=100,x=310,y=268),
                                  dict(name='Quickcast',width=100,x=650,y=272)])
        messages=[]
        probe=self.cap.ScreenProbe('sample','standard',NAMES,lambda **m:messages.append(m))
        probe.stop=self.stop
        probe.acquire_screen=lambda **kwargs:self.desktop
        probe.show=Mock()
        with patch.object(self.cap.ImageGrab,'grab',return_value=self.game), \
             patch('buffs.inspect_cards',return_value=rows),patch('zones.read_hud',return_value=None):
            probe.run()
        self.assertIn('Quickcast',messages[-1]['text'])
        self.assertIn('960 × 540',messages[-1]['detail'])
        self.assertTrue(messages[-1]['preview'])
        self.native.send.assert_not_called()
        self.native.u.SetCursorPos.assert_not_called()

    def test_verified_offer_overrides_stale_hud(self):
        row={'cards':[{'name':'Second Wind'},{'name':'Quickcast'}]}
        p=SimpleNamespace(count=2,index=0,skip_zone=threading.Event(),paused=threading.Event(),
            held=[],delay=0,raid=Mock(),rect=self.rect,order=NAMES,stop=self.stop,release=Mock(),
            screen=SimpleNamespace(frame=Mock(side_effect=[self.game]*2)),checkpoint=Mock(),show=Mock())
        with patch.object(playback,'read_hud',return_value=(3,3,1)), \
             patch.object(playback,'offer_header',return_value=(270,540)), \
             patch.object(playback,'inspect_cards',return_value=row):
            self.assertTrue(playback.Playback.wait_clear(p,'final'))
        self.assertEqual(p.screen.frame.call_count,2)
        self.native.send.assert_not_called()


if __name__=='__main__':unittest.main()
