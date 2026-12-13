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
            cursor=Mock(),send=Mock(),physical_pixels=Mock(return_value=4),restore_pixels=Mock())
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
            with self.assertRaisesRegex(Stop,'negra o uniforme'):
                self.desktop.frame(self.rect)
        self.assertFalse(offer_header(self.uniform))
        self.native.send.assert_not_called()

    def test_foreground_must_still_match(self):
        def changed(**kw):
            self.window['Address']=16
            return self.game
        with patch.object(self.cap.ImageGrab,'grab',side_effect=changed):
            with self.assertRaises(Stop):self.desktop.frame(self.rect)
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
            held=[],delay=0,raid=True,rect=self.rect,order=NAMES,stop=self.stop,release=Mock(),
            screen=SimpleNamespace(frame=Mock(side_effect=[self.game]*2)),checkpoint=Mock(),show=Mock())
        with patch.object(playback,'read_hud',return_value=(3,3,1)), \
             patch.object(playback,'offer_header',return_value=(270,540)), \
             patch.object(playback,'inspect_cards',return_value=row):
            self.assertTrue(playback.Playback.wait_clear(p,'final'))
        self.assertEqual(p.screen.frame.call_count,2)
        self.native.send.assert_not_called()


if __name__=='__main__':unittest.main()
